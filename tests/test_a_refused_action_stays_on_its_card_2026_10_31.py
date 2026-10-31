"""A refused or failed owner's action stays on its card, in red, until the card's state moves on (owner report 2026-10-31).

"Even when my commands arrived, the cards came back in the same state a couple of minutes later, with no error visible": the bridge wrote the
refusal to `reviews/<cid>.decision.result` (ced26954: "Злиття НЕ відбулось ... hint: Diverging branches ..."), the page showed it once as a toast
and the inbox showed the same mergeable card again. Now the result carries the card's state it was given in (`common.cardkey`, written by
`records.decision_result`), ONE reader (`panel.decisions.last_refusal` / `refusals_all`) hands it to the inbox and the task page, and the card
says it (`refused`, drawn by cards.js). Also here: files outside the task stop only the AUTOMATIC merge - the owner's press merges them
(decision (b), 2026-10-27; `mergecode.OUTSIDE`). Tier 1 and the tier-2 API.
"""
import json
import os
import time

import conftest
import pytest
import rigcore.common.cardkey as cardkey
import rigcore.common.mergecode as mc
import rigcore.gate.hygiene as hygiene
import rigcore.merge.policy as policy
import rigcore.panel.decisions as decisions
from rigcore.panel import inbox as ib
from rigcore.panel import taskpage

CID = "ced26954-95df-416d-8c36-41a8022b3728"
NOW = 1793474000.0
REFUSAL = ("Злиття НЕ відбулось - гілка `task/x` лишилась як була, запис не позначено злитим; після виправлення натисни «злити» ще раз.\n\n"
           "• components/vue-block-builder: не злилось (hint: Diverging branches can't be fast-forwarded)")
GOAL = {"branch": "task/x", "settled_head": "3f8960b3", "test_head": "3f8960b3", "review_verdict": "ok", "review_ok_head": "3f8960b3",
        "merge_ok": True, "merge_code": "", "auto_fix_rounds": 0}
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + ".675716Z"


def _result(state="refused", key="same", at=NOW - 60):
    body = {"cid": CID, "id": "1793473991811-eae293", "action": "merge", "state": state, "text": REFUSAL, "at": _iso(at), "results": []}
    if key == "same":
        body["card_key"] = cardkey.of(GOAL)
    elif key is not None:
        body["card_key"] = key
    return body


# ------------------------------------------------------------------ the one reader

def test_a_refusal_shows_while_the_card_is_in_the_state_it_was_refused_in():
    got = decisions.card_refusal(_result(), dict(GOAL), now=NOW)
    assert got["action"] == "merge" and got["state"] == "refused" and "Diverging" in got["text"] and "`" not in got["text"]
    assert got["at"].startswith("2026-")


@pytest.mark.parametrize("change", [{"settled_head": "aaaa1111"}, {"review_verdict": "changes"}, {"merge_ok": False, "merge_code": "red"},
                                    {"auto_fix_rounds": 1}, {"merged": True}])
def test_the_card_moving_on_retires_the_refusal(change):
    assert decisions.card_refusal(_result(), dict(GOAL, **change), now=NOW) is None


@pytest.mark.parametrize("state", ["merged", "done", "queued", "parked", "confirmed"])
def test_an_answer_that_is_not_a_refusal_is_never_shown_in_red(state):
    assert decisions.card_refusal(_result(state=state), dict(GOAL), now=NOW) is None


def test_a_result_from_before_the_key_counts_while_it_is_fresh():
    assert decisions.card_refusal(_result(key=None, at=NOW - 3600), dict(GOAL), now=NOW)
    assert decisions.card_refusal(_result(key=None, at=NOW - decisions.FRESH_S - 1), dict(GOAL), now=NOW) is None


def test_the_reader_reads_every_result_file_and_asks_each_rooms_record(tmp_path):
    (tmp_path / (CID + ".decision.result")).write_text(json.dumps(_result()), encoding="utf-8")
    other = "dddddddd-1111-2222-3333-444444444444"
    (tmp_path / (other + ".decision.result")).write_text(json.dumps(dict(_result(), cid=other, state="merged")), encoding="utf-8")
    got = decisions.refusals_all(str(tmp_path), lambda cid: dict(GOAL), now=NOW)
    assert list(got) == [CID]
    assert decisions.last_refusal(str(tmp_path), CID, dict(GOAL, settled_head="b"), now=NOW) is None


def test_the_bridge_writes_the_cards_state_beside_the_result(tmp_path):
    module, _router = conftest.load_bridge(tmp_path)
    module.save_goal(CID, dict(GOAL))
    import rigcore.records as records
    import rigcore.common.config as config
    records.decision_result(CID, {"id": "x1", "action": "merge"}, "refused", "no")
    body = json.load(open(os.path.join(config.REVIEW_DIR, CID + ".decision.result"), encoding="utf-8"))
    assert body["card_key"] == cardkey.of(module.recall_goal(CID))


# ------------------------------------------------------------------ the card, on both pages

def _row():
    return {"id": "vbb-dx-docs", "boxes": 2, "todo": 2, "blocked_on": "", "depends_on": "", "owner_hold": None, "age": 0.5,
            "room": {"room_id": CID, "status": "finished", "merge_ok": True}}


def test_the_inbox_card_carries_the_refusal():
    refused = decisions.card_refusal(_result(), dict(GOAL), now=NOW)
    out = ib.inbox_answer({"components/vue-block-builder": {"open": [_row()]}}, refusals={CID: refused}, now=NOW)
    [card] = out["cards"]
    assert card["kind"] == "merge" and card["refused"]["action"] == "merge" and "Diverging" in card["refused"]["text"]
    plain = ib.inbox_answer({"components/vue-block-builder": {"open": [_row()]}}, now=NOW)
    assert "refused" not in plain["cards"][0]


def test_the_task_page_card_carries_the_same_refusal():
    refused = decisions.card_refusal(_result(), dict(GOAL), now=NOW)
    page = taskpage.task_page("components/vue-block-builder", "vbb-dx-docs", _row(), [], {CID: dict(GOAL)}, {}, current=CID,
                              refusals={CID: refused})
    assert page["next"]["refused"]["text"] == refused["text"]


def test_the_card_draws_the_refusal_in_red_in_both_languages():
    page = open(os.path.join(REPO, "devtools-stacks", "review-panel", "cards.js"), encoding="utf-8").read()
    assert page.count("i_lastRefused:") == 2, "uk and en"
    assert "refusedHtml(c.refused)" in page and "class='ferr t-bad' data-refused" in page


# ------------------------------------------------------------------ files outside the task: the owner's press merges them

def test_files_outside_the_task_are_named_and_the_owners_press_accepts_them_for_that_head(monkeypatch):
    findings = [{"project": "components/pie-js", "path": "examples", "kind": "mass_delete", "what": "x"}]
    rec = {CID: {"hygiene_head": "abc", "hygiene_findings": findings, "branch": "task/x"}}
    ok, why = hygiene.hygiene_gate(CID, dict(rec[CID]))
    assert not ok and "components/pie-js/examples" in why and why.startswith(policy.JUNK_REFUSAL)

    def update(cid, fn, light=False):
        fn(rec[cid])
        return rec[cid]

    def gate(cid):
        hyg_ok, hyg_why = hygiene.hygiene_gate(cid, dict(rec[cid]))
        return (True, "green") if hyg_ok else (False, mc.GateWhy(hyg_why, mc.OUTSIDE))

    monkeypatch.setattr(policy._records, "recall_goal", lambda cid: dict(rec.get(cid) or {}))
    monkeypatch.setattr(policy._records, "update_goal", update)
    monkeypatch.setattr(policy, "publish_merge_gate", lambda cid: None)
    monkeypatch.setattr(policy, "merge_allowed", gate)
    assert policy.owner_merge_allowed(CID, "auto")[0] is False, "the automatic merge never accepts them"
    assert policy.owner_merge_allowed(CID, "panel") == (True, "green")
    assert rec[CID]["hygiene_accepted_head"] == "abc" and rec[CID]["hygiene_accepted_by"] == "panel"
    rec[CID]["hygiene_head"] = "def"                     # a new head is measured afresh: the acceptance was for the files of that head
    assert policy.merge_allowed(CID)[0] is False


def test_a_hygiene_refusal_is_the_owners_to_decide():
    assert mc.OUTSIDE in mc.OWNER_DECIDES and mc.OUTSIDE in mc.GATE_CODES
    source = open(os.path.join(REPO, "devtools-stacks", "rig-core", "rigcore", "merge", "policy.py"), encoding="utf-8").read()
    assert "_shut_with(_code.OTHER, hyg_why)" not in source and source.count("_shut_with(_code.OUTSIDE, hyg_why)") == 3
