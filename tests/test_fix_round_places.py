"""A lane is kept only for a round that can take a place; a "no place" refusal is no failure; a transient error holds no place long (2026-10-18).

Measured 2026-10-16: the dispatcher refused 139 times "the free lane is kept for the fix round(s) waiting for it" while the bridge skipped
those same rounds 23 times with "no place - limit 3" (`admission.fix_round_startable` ignored the project's places); the endpoint's
"limit 3" refusals each started the dispatcher's 10-minute failure cool-off (69 a day); 22514e8d blocked 14 tasks for 6 h after one gateway
"Connection error".
"""
import time

import conftest  # noqa: F401  (puts the checkout's rigcore first on sys.path)
import rigcore.admission as admission
import rigcore.common.stale as stale
from rigcore.common import places

PROJECT = "demo-proj"
LIMIT3 = {PROJECT: {"parallel_rooms": 3, "parallel_safe": True}}


def _room(cid, task, project=PROJECT, lane=False):
    return {"cid": cid, "task": task, "projects": [project], "reviewer": False, "status": "running", "review_of": "", "holds": True, "lane": lane}


def _round(cid="f1", task="t-round", project=PROJECT):
    return {"cid": cid, "task": task, "projects": [project]}


def test_a_round_whose_project_is_full_is_not_startable(monkeypatch):
    monkeypatch.setattr(admission, "task_done_refusal", lambda *a, **k: "")
    full = [_room("a", "t1"), _room("b", "t2"), _room("c", "t3")]
    ok, why = admission.fix_round_startable(_round(), rooms=full, policy=LIMIT3)
    assert not ok and why.startswith("no place - ") and "3" in why
    assert admission.fix_round_startable(_round(), rooms=full[:2], policy=LIMIT3) == (True, "")


def test_the_round_own_room_is_no_place_taken_against_it(monkeypatch):
    monkeypatch.setattr(admission, "task_done_refusal", lambda *a, **k: "")
    rooms = [_room("f1", "t-round"), _room("b", "t2"), _room("c", "t3")]          # f1 is the round's own, paused room
    assert admission.fix_round_startable(_round(), rooms=rooms, policy=LIMIT3)[0]


def test_without_rooms_the_places_are_not_asked(monkeypatch):
    monkeypatch.setattr(admission, "task_done_refusal", lambda *a, **k: "")
    assert admission.fix_round_startable(_round()) == (True, "")


def test_a_full_project_keeps_no_lane_for_its_round_in_the_dispatcher(autodispatch, monkeypatch):
    monkeypatch.setattr(autodispatch._admission, "task_done_refusal", lambda *a, **k: "")     # the dispatcher's own copy of the module
    monkeypatch.setattr(autodispatch, "round_task_hold", lambda w: "")
    monkeypatch.setattr(autodispatch._settings, "projects", lambda: LIMIT3)
    busy = {PROJECT: [{"cid": c, "task": t, "reviewer": False} for c, t in (("a", "t1"), ("b", "t2"), ("c", "t3"))]}
    waiting = [_round()]
    assert autodispatch.rounds_that_may_start(waiting, {}, busy) == []
    rooms = [_room("x", "other", project="z", lane=True)]
    assert places.admit(rooms, ["y"], "new", {}, 2, waiting=waiting)["code"] == "fix_first"          # before: the lane was kept
    assert places.admit(rooms, ["y"], "new", {}, 2, waiting=autodispatch.rounds_that_may_start(waiting, {}, busy)) is None
    busy[PROJECT].pop()
    assert autodispatch.rounds_that_may_start(waiting, {}, busy) == waiting


def test_a_reviewer_holds_no_place_in_the_dispatcher_rows(autodispatch):
    rows = autodispatch.place_rows({PROJECT: [{"cid": "a", "task": "t", "reviewer": True}, {"cid": "b", "task": "u", "reviewer": False}]})
    assert [r["cid"] for r in rows] == ["b"]


def test_a_refusal_for_no_place_starts_no_failure_cool_off(autodispatch):
    state = {"last_attempt": time.time()}
    kind, _why = autodispatch.apply_dispatch_refusal(state, PROJECT, 409, "room(s) a, b, c already working in demo-proj (limit 3)", code="limit")
    assert kind == "occupied" and "last_attempt" not in state and not state.get("project_backoff")
    state = {"last_attempt": time.time()}
    autodispatch.apply_dispatch_refusal(state, PROJECT, 409, "no open task file")
    assert "last_attempt" in state, "a refusal about the task is still a failed attempt"


def test_a_transient_error_holds_its_project_only_briefly():
    now = 1791138000.0
    last = now - 3600
    transient = {"last_step": last, "fail_retryable": True, "fail_kind": "provider_down"}        # a gateway "Connection error"
    assert stale.error_hold_left_h(transient, now) == 0.0
    assert 0 < stale.error_hold_left_h(dict(transient, last_step=now - 60), now) <= stale.TRANSIENT_HOLD_MIN / 60.0
    assert stale.TRANSIENT_HOLD_MIN <= 30
    other = dict(transient, fail_kind="other")
    assert stale.error_hold_left_h(other, now) > 4, "an unclassified error keeps the long window"
    assert stale.error_hold_left_h(dict(transient, fail_retryable=None), now) > 4
    assert stale.error_hold_left_h(dict(transient, held=True), now) == float("inf"), "the rig's own hold is untouched"


def test_the_dispatcher_does_not_hold_a_project_for_a_transient_room(autodispatch):
    room = {"cid": "22514e8d0000", "status": "error", "project": PROJECT, "task": "t", "last_step": time.time() - 2 * 3600,
            "fail_retryable": True, "fail_kind": "timeout"}
    busy, troubled, _pauses, released = autodispatch.project_locks([room])
    assert not troubled and PROJECT not in busy and released == ["22514e8d on %s" % PROJECT]
