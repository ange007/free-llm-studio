"""rig-host-2026-10-11-an-interrupted-room-with-no-error-event-is-never-resumed.

Measured 2026-10-10: room daa18ab8 (vicus-settings-59) went `error` at 22:53 UTC with an InterruptEvent as its last
meaningful event (then state updates) and no ConversationErrorEvent, six minutes after a gateway restart at
22:46:51. `infra_fault()` found no error event and said "not a fault", so canvas-lane-follow never resumed it.
The restart is now on record (`gateway-restarts.json`, written by `litellm-reload --publish`).
"""
import calendar
import importlib.util
import json
import time
import types

import conftest

RESTART = calendar.timegm((2026, 10, 10, 22, 46, 51))


def _load():
    spec = importlib.util.spec_from_file_location("infra_fault_under_test", conftest.INFRA_FAULT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tail(interrupt_at="2026-10-10T22:53:21.335555", after=()):
    """daa18ab8's event tail, newest first: state updates over an InterruptEvent over an observation."""
    state = {"kind": "ConversationStateUpdateEvent", "timestamp": "2026-10-10T22:53:21.9"}
    return [state, state] + list(after) + [
        {"kind": "InterruptEvent", "timestamp": interrupt_at, "source": "user"},
        {"kind": "ObservationEvent", "timestamp": "2026-10-10T22:40:19.0"}]


def test_daa18ab8_tail_inside_the_restart_window_is_infra():
    module = _load()
    assert module.interrupted_by_restart(_tail(), [RESTART])


def test_no_recorded_restart_is_not_a_fault():
    module = _load()
    assert not module.interrupted_by_restart(_tail(), [])
    assert not module.interrupted_by_restart(_tail(), [RESTART - 86400])


def test_an_interrupt_long_after_the_restart_is_not_a_fault():
    module = _load()
    assert not module.interrupted_by_restart(_tail("2026-10-11T02:00:00"), [RESTART])


def test_a_room_that_moved_on_after_the_interrupt_is_not_a_fault():
    module = _load()
    action = {"kind": "ActionEvent", "timestamp": "2026-10-10T22:54:00"}
    assert not module.interrupted_by_restart(_tail(after=[action]), [RESTART])


def test_infra_fault_reads_the_tail_and_the_record(tmp_path, monkeypatch):
    module = _load()
    record = tmp_path / "gateway-restarts.json"
    record.write_text(json.dumps({"at": [RESTART]}))
    monkeypatch.setattr(module, "RESTARTS_FILE", str(record))
    monkeypatch.setattr(module, "recent_events", lambda cid, **kw: _tail())
    assert module.infra_fault("daa18ab8a63d432fb104744237d16db9") == (True, "interrupted-by-restart")
    record.write_text("not json")
    assert module.infra_fault("daa18ab8a63d432fb104744237d16db9") == (False, "")


def test_an_error_event_still_wins(monkeypatch):
    module = _load()
    error = {"kind": "ConversationErrorEvent", "code": "LLMServiceUnavailableError", "detail": "x",
             "timestamp": "2026-10-10T22:53:00"}
    monkeypatch.setattr(module, "recent_events", lambda cid, **kw: [error])
    assert module.infra_fault("c", restarts=[]) == (True, "LLMServiceUnavailableError")


def test_note_restart_keeps_the_last_twenty(tmp_path, monkeypatch):
    path = tmp_path / "gateway-restarts.json"
    monkeypatch.setenv("GATEWAY_RESTARTS_FILE", str(path))
    spec = importlib.util.spec_from_file_location(
        "gateway_store_under_test", conftest.REPO_ROOT + "/core/litellm/gateway_store.py")
    store = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(store)
    for _ in range(25):
        store.note_restart()
    got = json.loads(path.read_text())["at"]
    assert len(got) == 20 and abs(got[-1] - time.time()) < 60


def test_lane_follow_resumes_it_under_the_same_limit(canvas_lane_follow):
    module = canvas_lane_follow
    cid = "daa18ab8a63d432fb104744237d16db9"
    module.req = lambda path, method="GET", body=None: {"items": [
        {"id": cid, "execution_status": "error", "tags": {"task": "vicus-settings-59"},
         "updated_at": "2026-10-10T22:53:21Z"}]}
    module.infra_fault = types.SimpleNamespace(infra_fault=lambda c: (True, "interrupted-by-restart"))
    module._person_stopped_around = lambda *a, **k: False
    runs = []
    module._run_room = lambda c: runs.append(c) or {"ok": True}
    module.tell = lambda text, **kw: None
    guard = {"usable_lanes": ["code"], "recommended_unfit": False, "paused_until": 0}
    assert module.resume_infra_error_rooms(guard, {}) == [(cid[:8], "vicus-settings-59", "interrupted-by-restart")]
    # a person's own stop leaves it alone
    module._person_stopped_around = lambda *a, **k: True
    assert module.resume_infra_error_rooms(guard, {}) == []
    # and the per-room limit applies
    now = time.time()
    assert module.resume_infra_error_rooms(guard, {"infra_resumes": {cid: [now - 1, now - 2, now - 3]}}) == []


def test_the_gateway_restart_error_shapes_are_infra_faults():
    """2026-10-15..17: `Connection error`, `APIConnectionError` and `MidStreamFallbackError` ends are the gateway's, never the project's."""
    module = _load()
    for code, detail in (("LLMServiceUnavailableError", "litellm.InternalServerError: Litellm_proxyException - Connection error."),
                         ("SomeOtherCode", "litellm.MidStreamFallbackError: litellm.APIConnectionError: OpenAIException - closed"),
                         ("SomeOtherCode", "litellm.APIConnectionError: OpenAIException - Timeout on reading data from socket")):
        assert module.classify({"code": code, "detail": detail})[0] is True, (code, detail)
    assert module.classify({"code": "SomeOtherCode", "detail": "the tests failed"})[0] is False
