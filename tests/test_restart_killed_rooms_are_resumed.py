"""A room an outage stopped (canvas restart, agent-server crash, gateway outage) is resumed by the transient-error priority; a room
the rig or the owner stopped on purpose is not.

Measured 2026-10-13 on CT 109: the canvas wrote a `goal` state update after a room's error event (995bacdd: LLMTimeoutError
06:20:35.589, goal update .653), so the panel's read of "the newest event" never saw the error and `fail_*` was empty; and the
canvas's own classification kind (`transient`, `internal`) is not a `scrub.fail_kind` code, so `TRANSIENT_KINDS` never matched.
A restart mid-tool leaves `AgentErrorEvent` "A restart occurred while this tool was in progress", classification internal,
retryable false.
"""
import importlib.util

import conftest
from rigcore.common import places, stale
from rigcore.common import scrub

NOW = 1_800_000_000
RESTART_TEXT = ("A restart occurred while this tool was in progress. This may indicate a fatal memory error or system crash. "
                "The tool execution was interrupted and did not complete.")


def _state(**kw):
    return dict({"kind": "ConversationStateUpdateEvent", "timestamp": "2026-10-13T06:20:35.6"}, **kw)


def test_the_restart_error_is_its_own_kind():
    assert scrub.fail_kind(RESTART_TEXT) == "restart"
    assert scrub.fail_kind("Request timed out") == "timeout"


def _row(**extra):
    return dict({"cid": "a", "status": "error", "project": "p", "task": "t", "fail_retryable": True, "fail_kind": "restart",
                 "last_step": NOW - 300}, **extra)


def test_a_restart_killed_room_is_waited_for_error_or_stuck():
    rows = [_row(), _row(cid="b", status="stuck")]
    assert [w["cid"] for w in stale.transient_waiting(rows, now=NOW)] == ["a", "b"]


def test_a_room_the_rig_stopped_is_never_waited_for():
    assert stale.transient_waiting([_row(rig_stopped=True), _row(cid="h", held=True)], now=NOW) == []


def test_the_rig_stop_marks():
    for mark in ("handed_over", "task_parked", "stall_gave_up", "ceiling_cut"):
        assert places.rig_stopped({mark: True}), mark
    assert not places.rig_stopped({}) and not places.rig_stopped(None)


def _fail(module, events):
    module.canvas = lambda path, timeout=25: {"items": events}
    module._CACHE.clear()
    return module.room_fail("cid1")


def test_room_fail_sees_an_error_under_the_state_updates_written_after_it(review_server):
    error = {"kind": "ConversationErrorEvent", "code": "LLMTimeoutError", "detail": "Request timed out",
             "classification": {"kind": "transient", "retryable": True, "user_action": "retry"}}
    got = _fail(review_server, [_state(key="goal"), error, _state(key="execution_status", value="error")])
    assert got["code"] == "LLMTimeoutError" and got["retryable"] is True


def test_room_fail_reads_the_restart_error_as_retryable(review_server):
    event = {"kind": "AgentErrorEvent", "error": RESTART_TEXT,
             "classification": {"kind": "internal", "retryable": False, "user_action": "none"}}
    got = _fail(review_server, [_state(key="goal"), event])
    assert got["retryable"] is True and scrub.fail_kind(got["code"] + " " + got["detail"]) == "restart"


def test_a_room_that_moved_on_or_was_stopped_after_the_error_is_not_a_fault(review_server):
    event = {"kind": "AgentErrorEvent", "error": RESTART_TEXT}
    assert _fail(review_server, [_state(key="execution_status", value="running"), event]) == {}
    assert _fail(review_server, [{"kind": "PauseEvent"}, event]) == {}, "a pause after the error is somebody's stop"


def test_infra_fault_reads_the_error_under_trailing_state_updates():
    spec = importlib.util.spec_from_file_location("infra_fault_t", conftest.INFRA_FAULT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    error = {"kind": "ConversationErrorEvent", "code": "LLMTimeoutError", "detail": "Request timed out"}
    module.recent_events = lambda cid, **kw: [_state(key="goal"), error]
    assert module.infra_fault("x", restarts=[]) == (True, "LLMTimeoutError")


def test_the_paused_restart_resume_leaves_a_room_the_rig_stopped(canvas_lane_follow, tmp_path, monkeypatch):
    module = canvas_lane_follow
    snap = tmp_path / "snap"
    snap.mkdir()
    (snap / "cid1.goal.json").write_text('{"stall_gave_up": true}', encoding="utf-8")
    (snap / "cid2.goal.json").write_text('{}', encoding="utf-8")
    monkeypatch.setenv("RIG_GOAL_DIR", str(snap))                  # the one name; `_rig_stopped` asks `rigcore.common.config.goal_dir()`
    assert module._rig_stopped("cid1") is True
    assert module._rig_stopped("cid2") is False
