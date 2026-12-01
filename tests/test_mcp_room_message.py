"""A room correction reaches the existing Canvas room and never claims agent execution."""
import importlib.util
import sys
import types

import pytest

import conftest


CID = "12345678-1234-1234-1234-123456789abc"


@pytest.fixture
def ops(monkeypatch):
    class FastMCP:
        def __init__(self, *a, **k):
            pass

        def tool(self, *a, **k):
            return lambda fn: fn

    fake = types.ModuleType("mcp.server.fastmcp")
    fake.FastMCP = FastMCP
    for name in ("mcp", "mcp.server", "mcp.server.auth"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    _stub = type("_Stub", (), {"__init__": lambda self, *a, **k: None})
    provider = types.ModuleType("mcp.server.auth.provider")
    provider.TokenVerifier, provider.AccessToken = _stub, _stub
    monkeypatch.setitem(sys.modules, "mcp.server.auth.provider", provider)
    settings = types.ModuleType("mcp.server.auth.settings")
    settings.AuthSettings = _stub
    monkeypatch.setitem(sys.modules, "mcp.server.auth.settings", settings)
    monkeypatch.setitem(sys.modules, "mcp.server.fastmcp", fake)
    spec = importlib.util.spec_from_file_location("rig_ops_message_test", conftest.REPO_ROOT + "/rig/mcp/rig_ops.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "_panel_get", lambda path: {"rows": [{"cid": CID}]})
    monkeypatch.setattr(module, "run_remote_json", lambda *a, **k: pytest.fail("message must pass through panel admission"))
    calls = []

    def post(path, body, timeout=30):
        calls.append((path, body))
        return {"ok": True, "accepted": True, "execution_requested": True, "execution_confirmed": False}

    monkeypatch.setattr(module, "_panel_post", post)
    module.calls = calls
    return module


@pytest.mark.parametrize("cid", [CID, "12345678"])
def test_correction_uses_panel_admission_without_new_room(ops, cid):
    message = '  Correct the quoted "title".\nThen verify it.  '
    result = ops.room_message(cid, message)
    assert result["ok"] is True and result["accepted"] is True
    assert result["execution_requested"] is True and result["execution_confirmed"] is False
    assert ops.calls == [("/api/dash/room", {"action": "message", "cid": CID, "message": message.strip()})]


@pytest.mark.parametrize("message", ["", " \n\t", "x" * 16001, None])
def test_empty_or_oversized_message_never_reads_or_posts(ops, monkeypatch, message):
    monkeypatch.setattr(ops, "_panel_get", lambda *a: pytest.fail("invalid message should fail before any remote access"))
    assert ops.room_message(CID, message)["ok"] is False
    assert ops.calls == []


def test_message_at_limit_is_accepted(ops):
    assert ops.room_message(CID, "x" * 16000)["accepted"] is True


@pytest.mark.parametrize("rows, prefix, reason", [
    ([], "12345678", "no room matching"),
    ([{"cid": CID}, {"cid": CID[:-1] + "d"}], "12345678", "matches 2 rooms"),
    ([{"cid": "invalid"}], "invalid", "invalid cid"),
])
def test_unresolved_or_invalid_id_never_posts(ops, monkeypatch, rows, prefix, reason):
    monkeypatch.setattr(ops, "_panel_get", lambda *a: {"rows": rows})
    result = ops.room_message(prefix, "correction")
    assert result["ok"] is False and reason in result["_error"]
    assert ops.calls == []


def test_panel_gate_refusal_is_preserved_without_claiming_acceptance(ops, monkeypatch):
    refusal = {"ok": False, "accepted": False, "error": "project is held", "gate": "hold"}
    monkeypatch.setattr(ops, "_panel_post", lambda *a, **k: refusal)
    assert ops.room_message(CID, "correction") == {"cid": CID, **refusal}


def test_accepted_correction_does_not_claim_resume_when_panel_did_not_request_it(ops, monkeypatch):
    answer = {"ok": True, "accepted": True, "execution_requested": False, "execution_confirmed": False}
    monkeypatch.setattr(ops, "_panel_post", lambda *a, **k: answer)
    result = ops.room_message(CID, "correction")
    assert result["accepted"] is True and result["execution_requested"] is False


def test_panel_timeout_is_not_retried_or_reported_as_delivery(ops, monkeypatch):
    calls = []

    def timeout(*a, **k):
        calls.append(a)
        return {"_error": "panel request failed", "stderr": "timed out"}

    monkeypatch.setattr(ops, "_panel_post", timeout)
    result = ops.room_message(CID, "correction")
    assert result["_error"] == "panel request failed"
    assert "accepted" not in result and len(calls) == 1


def test_ssh_failure_keeps_transport_evidence(ops, monkeypatch):
    monkeypatch.setattr(ops, "_panel_post", lambda *a, **k: {
        "_error": "no parseable JSON from host", "exit_code": 255, "stderr": "connection refused"})
    result = ops.room_message(CID, "correction")
    assert result["exit_code"] == 255 and result["stderr"] == "connection refused"
    assert "accepted" not in result
