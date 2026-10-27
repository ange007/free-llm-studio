"""Tier 2: the task page shows the fix-round counters apart (rig-review-2026-10-04-hygiene-and-review-share-one-fix-budget)
and a switch that did not take as a failed one (rig-review-2026-10-04-a-failed-lane-switch-cancels-the-fix-round).

The real review-server, a stub canvas and goal records on disk, as in `test_task_page_api.py`. A record written before the
split is READ, never rewritten: no review fix round on record means 0 review rounds, whatever the old shared counter said
(0877cd56: hygiene had spent it). A record in the new shape shows each kind on its own.
"""
import json
import time

from conftest import get_json

import test_task_page_api as base


def _goal(tmp_path, **extra):
    base._project(tmp_path)
    base._room(tmp_path)
    path = tmp_path / "run-snapshots" / (base.CID + ".goal.json")
    goal = json.loads(path.read_text(encoding="utf-8"))
    goal.update(extra)
    path.write_text(json.dumps(goal), encoding="utf-8")


def _attempt(base_url):
    status, page = get_json(base_url, "/api/dash/task-page?cid=" + base.CID[:8])
    assert status == 200, page
    return page["attempts"][0]


def test_a_pre_split_record_whose_counter_was_hygiene_shows_no_review_fix_round(review_server_live):
    base_url, _token, _rs, tmp_path = review_server_live
    _goal(tmp_path, auto_fix_rounds=2)                           # no fix_rounds_history: no review fix round was sent
    attempt = _attempt(base_url)
    assert attempt["fix_rounds"] == 0
    assert attempt["side_rounds"]["hygiene"] == 0


def test_a_pre_split_record_counts_the_rounds_that_left_a_history_entry(review_server_live):
    base_url, _token, _rs, tmp_path = review_server_live
    _goal(tmp_path, auto_fix_rounds=2, fix_rounds_history=[{"round": 2, "lane": None, "model": "m"}])
    assert _attempt(base_url)["fix_rounds"] == 1


def test_a_split_record_shows_every_counter_on_its_own(review_server_live):
    base_url, _token, _rs, tmp_path = review_server_live
    _goal(tmp_path, rounds_split=1, auto_fix_rounds=1, hygiene_rounds=2, regression_rounds=1, build_fix_rounds=1,
          prereview_rounds=0, done_refused_rounds=1)
    attempt = _attempt(base_url)
    assert attempt["fix_rounds"] == 1
    assert attempt["side_rounds"] == {"hygiene": 2, "regression": 1, "prereview": 0, "check": 0, "done_refused": 1, "build": 1, "patch": 0}


def test_a_switch_that_did_not_take_is_shown_as_failed(review_server_live):
    base_url, _token, _rs, tmp_path = review_server_live
    now = time.time()
    _goal(tmp_path, model_switches=[{"at": now, "from": "code", "to": "strong", "why": "2 failed rounds",
                                     "failed_rounds": 2, "failed": True, "model_after": ""}])
    switches = _attempt(base_url)["switches"]
    assert [(s["to"], s["failed"]) for s in switches] == [("strong", True)]
