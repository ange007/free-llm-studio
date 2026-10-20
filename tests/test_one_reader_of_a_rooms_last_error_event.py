"""rig-records-2026-10-13-room-outcome-audit-reads-only-the-newest-event: the canvas writes a `goal` state update right after a
room's error event. `room-outcome-audit`, `infra_fault` and review-server's `room_fail` all read the room's last meaningful
event through ONE function, `rigcore.common.lastevent`."""
import importlib.util

import conftest
from rigcore.common import lastevent

ERROR = {"kind": "ConversationErrorEvent", "code": "LLMTimeoutError", "detail": "timed out", "timestamp": "2026-10-13T06:20:35.589"}
GOAL = {"kind": "ConversationStateUpdateEvent", "key": "goal", "value": "x", "timestamp": "2026-10-13T06:20:35.653"}
RUNNING = {"kind": "ConversationStateUpdateEvent", "key": "execution_status", "value": "running"}
HOOK = {"kind": "HookExecutionEvent"}
ACTION = {"kind": "ActionEvent"}


def test_an_error_followed_by_a_goal_update_is_the_last_error():
    assert lastevent.last_error_event([GOAL, HOOK, ERROR, ACTION]) is ERROR


def test_a_room_that_moved_past_the_error_has_none():
    assert lastevent.last_error_event([ACTION, GOAL, ERROR]) is None
    assert lastevent.last_error_event([RUNNING, ERROR]) is None
    assert lastevent.last_error_event([]) is None and lastevent.last_error_event(None) is None


def test_room_outcome_audit_reports_the_error_behind_a_goal_update(tmp_path, monkeypatch):
    audit = conftest.load_room_outcome_audit(tmp_path)
    monkeypatch.setattr(audit, "call", lambda url, timeout=0: {"items": [GOAL, ERROR, ACTION]})
    assert audit.room_error_event("abcdef012345") is ERROR


def test_infra_fault_reads_the_same_way(monkeypatch):
    spec = importlib.util.spec_from_file_location("infra_fault_one_reader", conftest.INFRA_FAULT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "recent_events", lambda cid, canvas=None, timeout=0: [GOAL, ERROR])
    assert module.last_error_event("c") is ERROR
    assert module.NOISE_KINDS == lastevent.NOISE_KINDS
