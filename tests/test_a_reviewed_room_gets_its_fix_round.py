"""Findings reach a fix round (measured 2026-10-10 on LXC 109: 13 of 28 "рев'ю просило правки" stops were rounds never sent).

1. The panel never recommends a dead attempt (`error`/`stuck`, no review) over one carrying a review with open findings - the
   stale-`changes` sweep only sends a round to the recommended attempt (60c7b25c lost to 4eafa5e6: `error`, 0 calls).
2. A review that asked for changes keeps its project for the round (`parked.awaiting_fix_round`), for a bounded time.
3. A branch that cannot merge into its base gets the conflict named in its round, not an hourly skip.
"""
import importlib.util
import os
from importlib.machinery import SourceFileLoader

import conftest  # noqa: F401 - puts rigcore on the path
import rigcore.common.attemptrank as _rank
from rigcore.common import parked
from rigcore.review import fixround

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_loader = SourceFileLoader("review_server_fix_rounds", os.path.join(ROOT, "devtools-stacks", "host-scripts", "review-server"))
_spec = importlib.util.spec_from_loader(_loader.name, _loader)
server = importlib.util.module_from_spec(_spec)
_loader.exec_module(server)

NOW = 1_000_000.0


def _card(cid, status="", verdict="", **extra):
    return dict({"cid": cid, "execution_status": status, "review_verdict": verdict, "updated": 1}, **extra)


def test_a_dead_newer_attempt_does_not_outrank_the_reviewed_one_with_a_blocker():
    reviewed = _card("60c7b25c", "idle", "changes", updated=1)
    dead = _card("4eafa5e6", "error", updated=9)
    assert _rank.pick_recommended_attempt([dead, reviewed]) is reviewed
    stuck = _card("461f2e75", "stuck", updated=9)
    assert _rank.pick_recommended_attempt([stuck, reviewed]) is reviewed


def test_open_findings_beat_a_newer_attempt_that_is_merely_alive():
    reviewed = _card("a", "idle", "changes", updated=1)
    fresh = _card("b", "running", updated=9)
    assert _rank.pick_recommended_attempt([fresh, reviewed]) is reviewed


def test_a_dead_attempt_is_still_recommended_when_it_is_the_only_one():
    only = _card("a", "error")
    assert _rank.pick_recommended_attempt([only]) is only


def _waiting(**extra):
    row = {"_cid": "880cacb2", "project": "libs/x", "branch": "task/t", "review_verdict": "changes",
           "review_findings": [{"what": "x"}], "review_rounds_history": [{"at": NOW - 600}]}
    row.update(extra)
    return row


def test_a_verdict_waiting_for_its_first_round_holds_its_project_for_a_while():
    assert parked.awaiting_fix_round([_waiting()], "libs/x", now=NOW)
    assert not parked.awaiting_fix_round([_waiting()], "other", now=NOW)
    assert not parked.awaiting_fix_round([_waiting(review_rounds_history=[{"at": NOW - parked.FIX_HOLD_S - 1}])], "libs/x", now=NOW)


def test_a_room_whose_round_went_out_or_that_nobody_continues_holds_nothing():
    for extra in ({"auto_fix_rounds": 1, "rounds_split": 1}, {"parked": True}, {"superseded_by": "z"}, {"merged": True},
                  {"task_parked": "same_red"}, {"review_verdict": "ok"}, {"review_findings": []}, {"review_of": "a"}):
        assert not parked.awaiting_fix_round([_waiting(**extra)], "libs/x", now=NOW), extra


def test_the_round_of_a_conflicting_branch_names_the_conflict():
    row = {"review_findings": [{"severity": "blocker", "where": "a.ts", "what": "fs is not imported"}]}
    assert "merges into the base" not in fixround.review_fix_note(row)
    note = fixround.review_fix_note(row, conflict="libs/x: злиття в базу дасть конфлікт")
    assert "fs is not imported" in note and "no longer merges into the base cleanly" in note
