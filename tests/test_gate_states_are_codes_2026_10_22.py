"""F10 step 1 of docs/research/2026-10-22-decisions-without-one-owner-audit.md: a gate state is a code, never a word of its sentence.

The merge gate (`merge.policy.merge_gate`) refuses with a sentence in one language. Three readers found a word in it:
`decide.card_merge` and the Telegram merge button looked for "рев'ю" to start a reviewer (an English rig never matched, and the weak-approval
text, which holds the word, opened an extra reviewer on a Ukrainian one), and `panel.js` looked for "червоний" (the stage check's sentence
says "червона", so a red check read as waiting for a review). The refusal now carries its code (`common.mergecode.GateWhy`, produced
only by `merge_gate`), `publish_merge_gate` publishes it as `merge_code` beside `merge_why`, and the readers read the code.
"""
import json

import conftest  # noqa: F401
import pytest
import rigcore.common.mergecode as mc
import rigcore.merge.policy as policy
from rigcore import decide, records
import rigcore.telegram.callbacks as callbacks

REVIEW_WORDS = ("рев'ю не проходило - без нього злиття немає", "the review has not run - no merge without it", "anything at all")


# ---- the code travels with the sentence
def test_a_refusal_is_its_sentence_and_carries_its_code():
    why = mc.GateWhy("останній прогін червоний: 3 failed", mc.RED)
    assert why == "останній прогін червоний: 3 failed" and isinstance(why, str)
    assert json.dumps({"merge_why": why}) == json.dumps({"merge_why": "останній прогін червоний: 3 failed"})
    assert mc.gate_code(False, why) == mc.RED
    assert mc.gate_code(True, "green") == mc.GATE_OK
    assert mc.gate_code(False, "a plain sentence from a stub or an old record") == mc.OTHER, "no code: nothing is read from the words"
    assert mc.GateWhy("x").code == mc.OTHER and mc.GateWhy() == ""


# ---- merge_gate says which gate refused
def _gate(monkeypatch, row, **stubs):
    """`merge_gate` over `row`, every outside reader stubbed to "all clear" unless a test names it."""
    monkeypatch.setattr(policy._records, "recall_goal", lambda cid: row)
    monkeypatch.setattr(policy._records, "row_projects", lambda r: [])
    clear = {"_heirok.approval_refusal": lambda cid, r: "", "_strength.weak_refusal": lambda r: "",
             "_validate.validate_gate": lambda cid, r: (True, ""), "_hygiene.hygiene_gate": lambda cid, r: (True, ""),
             "_tests.run_still_valid": lambda cid, r: (True, "")}
    clear.update(stubs)
    for dotted, fn in clear.items():
        owner, name = dotted.split(".")
        monkeypatch.setattr(getattr(policy, owner), name, fn)
    monkeypatch.setattr(policy, "owner_merge_overlap", lambda projects, branch: (True, ""))
    monkeypatch.setattr(policy, "branch_without_source_change", lambda cid, projects, branch: (None, ""))
    monkeypatch.setattr(policy, "diff_is_docs_only", lambda projects, branch: None)
    allowed, why = policy.merge_gate("cid-gate")
    return allowed, why, mc.gate_code(allowed, why)


def test_a_review_that_is_missing_or_asked_for_changes_or_stale_needs_a_review(monkeypatch):
    assert _gate(monkeypatch, {})[2] == mc.NEEDS_REVIEW
    assert _gate(monkeypatch, {"review_rounds": 2, "review_verdict": "changes"})[2] == mc.NEEDS_REVIEW
    assert _gate(monkeypatch, {"review_ok": True}, **{"_heirok.approval_refusal": lambda cid, r: "an heir's approval"})[2] == mc.NEEDS_REVIEW
    monkeypatch.setattr(policy, "review_approval_stale", lambda cid, r: "the approval is for an older head")
    assert _gate(monkeypatch, {"review_ok": True})[2] == mc.NEEDS_REVIEW


def test_a_weak_approval_is_its_own_code_so_the_button_starts_no_extra_reviewer(monkeypatch):
    got = _gate(monkeypatch, {"review_ok": True}, **{"_strength.weak_refusal": lambda r: "Не злито: єдине схвалення дав рев'ювер, яким ..."})
    assert got[0] is False and got[2] == mc.WEAK_APPROVAL, "the sentence holds the word, the code says it is not a missing review"


def test_a_red_run_and_a_red_check_are_red_however_the_sentence_is_worded(monkeypatch):
    assert _gate(monkeypatch, {"review_ok": True, "test_green": False, "test_line": "3 failed"})[2] == mc.RED
    red_check = {"review_ok": True, "check_cmd": "pytest t.py", "check_green": False, "check_state": "measured", "check_line": "2 failed"}
    allowed, why, code = _gate(monkeypatch, red_check)
    assert allowed is False and code == mc.RED and "червона" in why, "the stage check says `червона`: the old word match missed exactly this"


def test_a_run_that_is_missing_stale_partial_or_unmeasured_is_no_run(monkeypatch):
    assert _gate(monkeypatch, {"review_ok": True})[2] == mc.NO_RUN
    assert _gate(monkeypatch, {"review_ok": True, "check_cmd": "pytest t.py", "check_state": "unmeasured", "check_line": "no tree"})[2] == mc.NO_RUN
    assert _gate(monkeypatch, {"review_ok": True, "check_cmd": "pytest t.py"})[2] == mc.NO_RUN, "a check that has not run yet"
    assert _gate(monkeypatch, {"review_ok": True, "test_green": True}, **{"_tests.run_still_valid": lambda cid, r: (False, "a run of an older head")})[2] == mc.NO_RUN
    assert _gate(monkeypatch, {"review_ok": True, "test_green": True, "test_scope": "частковий"})[2] == mc.NO_RUN


def test_the_other_refusals_and_the_open_gate(monkeypatch):
    assert _gate(monkeypatch, {"outcome": "partial"})[2] == mc.BLOCKED
    assert _gate(monkeypatch, {"review_ok": True, "test_green": True}, **{"_hygiene.hygiene_gate": lambda cid, r: (False, "junk")})[2] == mc.OUTSIDE      # files outside the task: the owner decides (2026-10-27)
    # 2026-11-04 (merge gate step 4): errors validate found in the branch's files are red; validate that saw no file of the branch is unmeasured
    assert _gate(monkeypatch, {"review_ok": True, "test_green": True, "validate_ok": False}, **{"_validate.validate_gate": lambda cid, r: (False, "1 FAIL")})[2] == mc.RED
    assert _gate(monkeypatch, {"review_ok": True, "test_green": True}, **{"_validate.validate_gate": lambda cid, r: (False, "no file seen")})[2] == mc.UNMEASURED
    # a `done` is never `blocked`: over a red run it is red, with no green run of this head behind it it is no_run (the rig measures)
    assert _gate(monkeypatch, {"outcome": "done", "test_green": False, "test_line": "3 failed"})[2] == mc.RED
    assert _gate(monkeypatch, {"outcome": "done", "outcome_quote_problem": "the quote is in no output", "test_green": True})[2] == mc.NO_RUN
    allowed, why, code = _gate(monkeypatch, {"review_ok": True, "test_green": True, "test_line": "301 passed"})
    assert allowed is True and code == mc.GATE_OK


def test_the_gate_publishes_its_code_beside_its_sentence(monkeypatch):
    saved = {}
    monkeypatch.setattr(policy, "merge_verdict", lambda cid: (False, mc.GateWhy("останній прогін червоний: 3 failed", mc.RED), False))
    monkeypatch.setattr(policy._records, "recall_goal", lambda cid: dict(saved) if saved else {})
    monkeypatch.setattr(policy._records, "save_goal", lambda cid, row: saved.update(row))
    assert policy.publish_merge_gate("cid-pub") is False
    assert saved["merge_code"] == mc.RED and saved["merge_why"] == "останній прогін червоний: 3 failed" and type(saved["merge_why"]) is str
    assert ("merge_code", "mergecode") in records.TAG_FIELDS, "mirrored to the tags the panel reads"


# ---- the readers read the code: the same behaviour in any language, and no behaviour from a word
@pytest.fixture
def card(monkeypatch):
    started = []
    monkeypatch.setattr(decide._revstart, "start_reviewer", lambda cid, projects, branch, title: started.append(cid) or "rev-room")
    monkeypatch.setattr(decide._records, "recall_goal", lambda cid: {})
    monkeypatch.setattr(decide._records, "save_goal", lambda cid, row: None)
    # a gate that is shut for another reason goes on to `git_finish_branch`, which asks the gate again and answers `no_green`
    monkeypatch.setattr(decide._finish, "git_finish_branch", lambda *a, **kw: [("p", mc.NO_GREEN, "the gate is shut")])
    return started


@pytest.mark.parametrize("sentence", REVIEW_WORDS)
def test_the_merge_button_starts_a_reviewer_on_the_code_whatever_the_language(monkeypatch, card, sentence):
    monkeypatch.setattr(decide._policy, "merge_allowed", lambda cid: (False, mc.GateWhy(sentence, mc.NEEDS_REVIEW)))
    state, text = decide.card_merge("cid-card", {}, ["p"], "task/x", "t")
    assert state == "refused" and card == ["cid-card"], "the code, not the sentence, asks for a reviewer"


@pytest.mark.parametrize("sentence", REVIEW_WORDS)
def test_a_sentence_with_the_old_word_but_another_code_starts_no_reviewer(monkeypatch, card, sentence):
    for code in (mc.WEAK_APPROVAL, mc.RED, mc.NO_RUN, mc.OTHER):
        monkeypatch.setattr(decide._policy, "merge_allowed", lambda cid, code=code: (False, mc.GateWhy("рев'ю " + sentence, code)))
        assert decide.card_merge("cid-card", {}, ["p"], "task/x", "t")[0] == "refused"
    monkeypatch.setattr(decide._policy, "merge_allowed", lambda cid: (False, "рев'ю не проходило - a plain sentence with no code"))
    assert decide.card_merge("cid-card", {}, ["p"], "task/x", "t")[0] == "refused"
    assert card == [], "no reviewer was started by a word"


def test_the_telegram_button_reads_the_same_code(monkeypatch):
    """The Telegram card's merge is `cb_card` -> `decide.card_act` -> `card_merge`: the code the panel's button reads, no copy of its own
    (2026-10-26: `cb_mrg_nomrg`, unreachable behind `cb_card`, is deleted)."""
    d = callbacks._decide
    row = {"branch": "task/x", "projects": ["p"], "title": "t"}
    started, attempted, outcomes = [], [], []
    monkeypatch.setattr(callbacks._records, "goal_row_by_short", lambda short: ("cid-tg", dict(row)))
    monkeypatch.setattr(d._records, "recall_goal", lambda cid: dict(row))
    monkeypatch.setattr(d._records, "save_goal", lambda cid, r: None)
    monkeypatch.setattr(d._records, "card_record_outcome", lambda cid, action, state, text, source, payload=None: outcomes.append((action, state, source)))
    monkeypatch.setattr(d._cards, "card_resolved", lambda *a, **kw: None)
    monkeypatch.setattr(d._notify, "card_note", lambda *a, **kw: True)
    monkeypatch.setattr(d._revstart, "start_reviewer", lambda cid, projects, branch, title: started.append(cid) or "rev-room")
    # a gate that is shut for another reason goes on to `git_finish_branch`, which asks the gate again and answers `no_green`
    monkeypatch.setattr(d._finish, "git_finish_branch", lambda *a, **kw: attempted.append(a) or [("p", mc.NO_GREEN, "the gate is shut")])

    class Tap:
        data, prefix, msg, chat_id, thread = "mrg:abcd1234", "mrg", {}, "1", None

        def toast(self, *a, **kw):
            pass

    for sentence in REVIEW_WORDS:
        monkeypatch.setattr(d._policy, "merge_allowed", lambda cid, s=sentence: (False, mc.GateWhy(s, mc.NEEDS_REVIEW)))
        callbacks.cb_card(Tap())
    assert started == ["cid-tg"] * len(REVIEW_WORDS) and attempted == [], "the code, not the sentence, asks for a reviewer; nothing is merged"
    assert outcomes == [("merge", "refused", "telegram")] * len(REVIEW_WORDS)
    started.clear()
    monkeypatch.setattr(d._policy, "merge_allowed", lambda cid: (False, mc.GateWhy("рев'ю ok, але немає прогону", mc.NO_RUN)))
    callbacks.cb_card(Tap())
    assert started == [], "a missing run is not a missing review"
    assert outcomes[-1] == ("merge", "refused", "telegram")
