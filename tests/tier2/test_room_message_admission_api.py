"""The real message HTTP route respects resume admission and permits steering a running room."""
import importlib
import json
import urllib.error
import urllib.request

import pytest

CID = "12345678-1234-1234-1234-123456789abc"


def post(base, token):
    request = urllib.request.Request(base + "/api/dash/room", method="POST",
                                     data=json.dumps({"action": "message", "cid": CID, "message": "  Please correct the title.  "}).encode(),
                                     headers={"Content-Type": "application/json", "X-Panel-Token": token})
    try:
        response = urllib.request.urlopen(request, timeout=15)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response)


def prepare(monkeypatch, rs, tmp_path, status):
    monkeypatch.setattr(rs, "canvas", lambda *a, **kw: {"id": CID, "execution_status": status,
                                                       "tags": {"project": "fixture", "task": "fixture-task"}})
    monkeypatch.setattr(rs, "_stopped_refusal", lambda *a: None)
    monkeypatch.setattr(rs, "governor_refusal", lambda *a: None)
    monkeypatch.setattr(rs, "rekey_before_resume", lambda *a: None)
    monkeypatch.setattr(importlib.import_module("rigcore.common.agentwork"), "store_dir", lambda: str(tmp_path / "agent-work"))


def test_paused_room_message_is_refused_by_ordinary_resume_admission(review_server_live, monkeypatch):
    base, token, rs, tmp_path = review_server_live
    prepare(monkeypatch, rs, tmp_path, "paused")
    calls = []
    monkeypatch.setattr(rs, "admit_existing_room", lambda *a: calls.append(a) or {"error": "fixture capacity full", "code": "room"})
    monkeypatch.setattr(importlib.import_module("rigcore.canvas"), "send_message", lambda *a: pytest.fail("admission refusal must not send message"))
    status, body = post(base, token)
    assert status == 409 and body == {"ok": False, "error": "fixture capacity full", "code": "room"}
    assert len(calls) == 1


def test_running_room_accepts_queued_correction_without_claiming_execution(review_server_live, monkeypatch):
    base, token, rs, tmp_path = review_server_live
    prepare(monkeypatch, rs, tmp_path, "running")
    monkeypatch.setattr(rs, "admit_existing_room", lambda *a: pytest.fail("already running room needs no new admission"))
    calls = []
    monkeypatch.setattr(importlib.import_module("rigcore.canvas"), "send_message", lambda *a: calls.append(a) or {"queued": True})
    status, body = post(base, token)
    assert status == 200 and body["accepted"] is True and body["execution_requested"] is True
    assert body["execution_confirmed"] is False and body["response"] == {"queued": True}
    assert calls == [(CID, "Please correct the title.")]
