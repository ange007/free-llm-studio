"""2026-10-26: the owner's "merge" on a weak-approval card did nothing, and a merge card did not say why the rig would not merge by itself.

5f91db9d and 1e09d3a4: the only approval came from a weaker reader (`merge_code: weak_approval`, second review `done`), so the gate refused and the
refusal said "the decision is yours". The owner pressed "merge" on the inbox card; the panel answered "Done." at once (the hand-over, not the outcome),
the bridge refused the merge 20 s and 96 s later with the SAME weak clause (`<cid>.decision.result` state `refused`), the card stayed, and the task page's
merge stayed disabled because the gate was shut. Now a PERSON'S merge press on a refusal that is the owner's to decide (`mergecode.OWNER_DECIDES`) is that
decision (`policy.owner_merge_allowed` -> `reviewstrength.owner_accepts`), on every door (card, task page, Telegram card, `/merge`), never for auto-merge;
the task page keeps that merge live; the card watches the bridge's outcome and says it.

c843943a: green, approved, mergeable, carded, never auto-merged - its project's level is `auto-review`, so the auto-merge pass never looked at it. The
merge card now says so (`decide.automerge_why_not`, the same two readers the pass uses).
Tier 1, no network."""
import json
import os
import re

import conftest  # noqa: F401
import pytest
import rigcore.common.mergecode as mc
import rigcore.common.refusal as refusal
import rigcore.common.reviewstrength as stg
import rigcore.merge.policy as policy
from rigcore import decide
import rigcore.panel.taskpage as taskpage
import rigcore.telegram.callbacks  # noqa: F401 - the telegram package is imported through its front door, as the bridge does
import rigcore.telegram.commands_room as commands_room

HEAD = "294697120d930d36aaaf4229bf4b36c4c4348daf"
CID = "1e09d3a4-e67b-4ca5-90ac-cc31a9724c14"
INFO = {"strength": "weak", "model": "x/small-reader", "rating": 61.1, "floor": 57.5, "author_rating": 77.0, "author_tolerance": 5.0, "clause": "below_author"}
WEAK = {"review_ok": True, "review_verdict": "ok", "review_ok_head": HEAD, "review_strength": "weak", "review_second": "done",
        "review_second_head": HEAD, "review_second_since": 1.0, "review_second_tried_at": 1.0, "branch": "task/x", "projects": ["p"], "title": "t"}
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _weak():
    return dict(WEAK, review_strength_info=dict(INFO))


@pytest.fixture
def store(monkeypatch):
    """One goal record in memory and a gate whose only refusal is the real weak clause read from that record."""
    rec = {CID: _weak()}
    published = []

    def update(cid, fn, light=False):
        row = rec.setdefault(cid, {})
        out = fn(row)
        rec[cid] = out if isinstance(out, dict) else row
        return rec[cid]

    def gate(cid):
        why = stg.weak_refusal(rec.get(cid) or {})
        return (False, mc.GateWhy(why, mc.WEAK_APPROVAL)) if why else (True, "green")

    monkeypatch.setattr(policy._records, "recall_goal", lambda cid: dict(rec.get(cid) or {}))
    monkeypatch.setattr(policy._records, "update_goal", update)
    monkeypatch.setattr(policy._records, "save_goal", lambda cid, row: rec.__setitem__(cid, dict(row)))
    monkeypatch.setattr(policy, "publish_merge_gate", lambda cid: published.append(cid))
    monkeypatch.setattr(policy, "merge_allowed", gate)
    return rec, published


# ---- the one rule: a person's merge press on a weak approval is the owner's word on that head
@pytest.mark.parametrize("source", policy.OWNER_SOURCES)
def test_a_persons_merge_on_a_weak_approval_records_the_owners_word_and_opens_the_gate(store, source):
    rec, published = store
    assert policy.merge_allowed(CID)[0] is False, "the weak clause refuses before the press"
    allowed, why = policy.owner_merge_allowed(CID, source)
    assert allowed is True, why
    row = rec[CID]
    assert row["review_strength"] == stg.STRONG and row["review_strength_info"]["clause"] == stg.OWNER
    assert row["review_strength_info"]["accepted_by"] == source and row["review_strength_info"]["accepted_at"]
    assert row["review_strength_info"]["model"] == "x/small-reader", "whose approval it was stays on the record"
    assert not any(k in row for k in ("review_second", "review_second_head", "review_second_since")), "the second review belonged to the refusal"
    assert published == [CID], "the gate is published again, so every page reads the open gate"


@pytest.mark.parametrize("source", ("auto", "", "watchdog"))
def test_auto_merge_and_any_other_caller_never_speak_for_the_owner(store, source):
    rec, published = store
    allowed, why = policy.owner_merge_allowed(CID, source)
    assert allowed is False and mc.gate_code(allowed, why) == mc.WEAK_APPROVAL
    assert rec[CID]["review_strength"] == stg.WEAK and published == []


def test_any_other_refusal_is_not_lifted_by_the_press(store, monkeypatch):
    rec, published = store
    monkeypatch.setattr(policy, "merge_allowed", lambda cid: (False, mc.GateWhy("останній прогін червоний", mc.RED)))
    allowed, why = policy.owner_merge_allowed(CID, "panel")
    assert allowed is False and mc.gate_code(allowed, why) == mc.RED
    assert rec[CID]["review_strength"] == stg.WEAK and published == []


def test_the_word_is_bound_to_the_approved_head_and_touches_only_a_weak_approval():
    row = _weak()
    assert stg.owner_accepts(row, "another-head", "panel", 5.0)["review_strength"] == stg.WEAK
    strong = dict(_weak(), review_strength=stg.STRONG)
    assert stg.owner_accepts(strong, HEAD, "panel", 5.0)["review_strength_info"].get("clause") == "below_author", "a strong record is left alone"


def test_after_the_owners_word_no_reader_holds_the_merge():
    row = stg.owner_accepts(_weak(), HEAD, "panel", 5.0)
    assert stg.weak_refusal(row) == "" and stg.waiting_for_second(row) is False
    pending = stg.owner_accepts(dict(_weak(), review_second="pending"), HEAD, "panel", 5.0)
    assert stg.waiting_for_second(pending) is False and refusal.refusal_gate(dict(pending, merge_why="")) != "second_review"


# ---- the doors: the card / task page / Telegram card (card_merge) and `/merge`
@pytest.fixture
def merges(store, monkeypatch):
    landed = []

    def finish(cid, projects, branch, title, source=""):
        ok = policy.merge_allowed(cid)[0]                       # git_finish_branch asks the gate itself
        landed.append((source, ok))
        return [("p", mc.MERGED, "abc1234")] if ok else [("p", mc.NO_GREEN, "shut")]

    monkeypatch.setattr(decide._finish, "git_finish_branch", finish)
    monkeypatch.setattr(decide._cards, "card_resolved", lambda *a, **kw: None)
    monkeypatch.setattr(decide._records, "card_update", lambda *a, **kw: None)
    monkeypatch.setattr(decide._git, "merge_target", lambda projects: "master")
    return landed


def test_the_cards_merge_merges_a_weak_approval_and_auto_merge_still_does_not(store, merges):
    rec, _published = store
    state, text = decide.card_merge(CID, {}, ["p"], "task/x", "t", source="auto")
    assert state == "refused" and merges == [("auto", False)] and rec[CID]["review_strength"] == stg.WEAK
    state, text = decide.card_merge(CID, {}, ["p"], "task/x", "t", source="panel")
    assert state == "merged", text
    assert merges[-1] == ("panel", True) and rec[CID].get("merged") is True


def test_the_merge_command_is_the_same_owners_word(store, merges, monkeypatch):
    rec, _published = store
    said = []
    monkeypatch.setattr(commands_room._records, "goal_row_by_short", lambda short: (CID, dict(rec[CID])))
    monkeypatch.setattr(commands_room._notify, "say2", lambda chat, thread, text, *a, **kw: said.append(text))
    monkeypatch.setattr(commands_room._finish, "git_finish_branch", lambda *a, **kw: [("p", mc.MERGED, "abc1234")] if policy.merge_allowed(CID)[0]
                        else pytest.fail("a refused merge must not be attempted"))
    commands_room.cmd_merge_park_fix("1", "/merge 1e09d3a4", None, "/merge", "1e09d3a4")
    assert rec[CID]["review_strength_info"]["accepted_by"] == "telegram-command" and rec[CID].get("merged") is True, said


# ---- the task page draws the merge the press can do
def test_the_task_page_keeps_the_merge_live_on_a_weak_approval_and_off_on_any_other_shut_gate():
    weak = {"open": False, "why": "weak", "code": mc.WEAK_APPROVAL}
    got = taskpage.decide_of(True, weak)
    assert got["merge"] == {"on": True, "off": None} and got["overrule"]["on"] is True
    for code in (mc.RED, mc.NO_RUN, mc.NEEDS_REVIEW, mc.OTHER, ""):
        assert taskpage.decide_of(True, {"open": False, "why": "x", "code": code})["merge"] == {"on": False, "off": "gate"}
    assert taskpage.decide_of(True, weak, deciding={"id": "x"})["merge"]["on"] is False, "a decision in progress still holds every button"


def test_the_checklist_carries_the_gates_code():
    room = {"merge_ok": False, "merge_code": mc.WEAK_APPROVAL, "merge_why": "Не злито: ..."}
    assert taskpage.checklist(room, {}, {}, False, True)["gate"]["code"] == mc.WEAK_APPROVAL
    assert "code" not in taskpage.checklist(dict(room, merge_ok=True, merge_code="ok"), {}, {}, False, True)["gate"], "an open gate names no refusal"


def test_the_refusal_tells_the_owner_that_merge_is_the_decision_in_both_languages():
    for lang, gone in (("uk", "перекрий"), ("en", "overrule")):
        with open(os.path.join(REPO, "devtools-stacks", "rig-core", "rigcore", "i18n", lang + ".json"), encoding="utf-8") as fh:
            text = json.load(fh)["merge.weak_approval"]
        assert gone not in text and ("«злити»" in text if lang == "uk" else '"merge"' in text), text


# ---- c843943a: a merge card on a project that does not merge by itself says why
def test_a_merge_card_says_why_the_rig_does_not_merge_by_itself(monkeypatch):
    monkeypatch.setattr(decide._records, "project_policy", lambda projects: "auto-review")
    said = decide.automerge_why_not(["components/vue-edit-form-inputs"], "efi-x")
    assert "components/vue-edit-form-inputs" in said and "auto-review" in said
    monkeypatch.setattr(decide._records, "project_policy", lambda projects: "auto-merge")
    monkeypatch.setattr(decide._projectmode, "merge_hold", lambda folder, projects, task=None, now=None: None)
    assert decide.automerge_why_not(["components/pie-js"], "pie-x") == "", "a project that merges by itself is not the owner's"
    monkeypatch.setattr(decide._projectmode, "merge_hold", lambda folder, projects, task=None, now=None: {"task": "*", "who": "owner"})
    monkeypatch.setattr(decide._holds, "sentence", lambda entry, now=None: "project held by owner")
    assert "project held by owner" in decide.automerge_why_not(["components/pie-js"], "pie-x")


# ---- the card says what the bridge did, not "Done." at the hand-over
def test_the_card_says_a_decision_was_handed_over_and_then_its_outcome():
    with open(os.path.join(REPO, "devtools-stacks", "review-panel", "cards.js"), encoding="utf-8") as fh:
        js = fh.read()
    run = js[js.index("async function run("):js.index("async function act(")]
    assert run.index('t("i_handed")') < run.index('toast(t("i_done"));\n    host.reload();'), "a pending decision is handed over, not done"
    assert "watchDecision(c, reply.pending, host)" in run
    watch = js[js.index("async function watchDecision("):js.index("// The split runs")]
    assert "/api/decide/result" in watch and "i_decRefused" in watch and "i_decDone" in watch
    for key in ("i_handed", "i_decDone", "i_decRefused", "i_decSlow"):
        assert len(re.findall(r"\b%s:" % key, js)) == 2, key + " in both languages"
