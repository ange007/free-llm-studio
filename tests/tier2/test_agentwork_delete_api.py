"""The real delete route stops and snapshots under one lease, and keeps rooms when capture fails."""
import contextlib
import importlib
import io
import json
import threading
import types
import urllib.request

import pytest

CID = "12345678-1234-1234-1234-123456789abc"


@pytest.mark.parametrize("action", ["result", "download"])
def test_result_http_route_passes_authenticated_request_to_result_owner(review_server_live, monkeypatch, action):
    base, token, rs, tmp_path = review_server_live
    work = importlib.import_module("rigcore.panel.agentwork")
    calls = []
    monkeypatch.setattr(work, "agentwork_answer", lambda data: (calls.append(data) or {"ok": True, "fixture": action}, 200))
    payload = dict(action=action, cid=CID, offset=0)
    request = urllib.request.Request(base + "/api/dash/agent-work", data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json", "X-Panel-Token": token})
    with urllib.request.urlopen(request, timeout=20) as response:
        assert json.load(response) == {"ok": True, "fixture": action}
    assert calls == [payload]


@pytest.mark.parametrize("capture_fails", [False, True])
def test_delete_keeps_snapshot_and_canvas_removal_in_one_critical_section(review_server_live, monkeypatch, capture_fails):
    base, token, rs, tmp_path = review_server_live
    events = []
    released = threading.Event()
    work = importlib.import_module("rigcore.panel.agentwork")
    @contextlib.contextmanager
    def lease(*args):
        events.append("lock")
        try:
            yield
        finally:
            events.append("unlock")
            released.set()
    def snapshot(*args):
        events.append("snapshot")
        if capture_fails:
            raise OSError("cannot save result")
    monkeypatch.setattr(work, "deletion_guard", lease)
    monkeypatch.setattr(work, "before_delete", snapshot)
    monkeypatch.setattr(rs, "canvas", lambda *a, **kw: dict(id=CID, execution_status="finished", tags={}))
    monkeypatch.setattr(rs, "working_refusal", lambda *a, **kw: None)
    monkeypatch.setattr(rs, "stop_room_before_removal", lambda *a, **kw: events.append("stop"))
    monkeypatch.setattr(rs, "sweep_room_profiles", lambda *a: None)
    monkeypatch.setattr(rs, "room_keys", None)
    canvas = importlib.import_module("rigcore.canvas")             # the one door of a raw canvas call (rigcore.canvas.request)
    original = canvas.request
    def canvas_request(method, endpoint, **kw):
        if method == "delete" and endpoint == "/conversations/" + CID:
            events.append("delete")
            return types.SimpleNamespace(status_code=204)
        return original(method, endpoint, **kw)
    monkeypatch.setattr(canvas, "request", canvas_request)
    request = urllib.request.Request(base + "/api/dash/room", data=json.dumps(dict(action="delete", cid=CID)).encode(),
                                     headers={"Content-Type": "application/json", "X-Panel-Token": token})
    with urllib.request.urlopen(request, timeout=20) as response:
        result = json.load(response)
    # the handler answers from inside the lease (the reply is sent, then the lease's `finally` runs on the server thread): on a busy host the client
    # was ahead of that `finally` and read `events` before "unlock" was in it. Wait for the lease to end, then compare the whole sequence.
    assert released.wait(timeout=20), "the lease was never released"
    assert events == (["lock", "stop", "snapshot", "unlock"] if capture_fails else ["lock", "stop", "snapshot", "delete", "unlock"])
    assert result["ok"] is not capture_fails
