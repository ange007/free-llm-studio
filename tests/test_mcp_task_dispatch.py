"""The MCP task_dispatch tool starts only through the panel's ordinary dispatch door."""
import importlib.machinery
import importlib.util
import os
import sys
import types

import pytest

import conftest

RIG_OPS = os.path.join(conftest.REPO_ROOT, "rig", "mcp", "rig_ops.py")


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
    loader = importlib.machinery.SourceFileLoader("rig_ops_dispatch_test", RIG_OPS)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("rig_ops_dispatch_test", loader))
    loader.exec_module(module)
    calls = []
    monkeypatch.setattr(module, "_panel_post", lambda path, body, timeout=30: calls.append((path, body, timeout)) or {"ok": True, "cid": "12345678-1234-1234-1234-123456789abc"})
    module.calls = calls
    return module


def test_dispatch_uses_the_panel_door_without_overrides(ops):
    result = ops.task_dispatch("components/pie-js", "pie-js-54-asset-library")
    assert result["ok"] is True
    assert ops.calls == [("/api/dash/task", {"action": "dispatch", "project": "components/pie-js", "task": "pie-js-54-asset-library", "agent_result": True}, 60)]


def test_queue_moves_proposal_through_readiness_without_anyway_override(ops):
    assert ops.task_queue("pie-js", "pie-js-54-asset-library")["ok"] is True
    assert ops.calls == [("/api/dash/task-edit", {"action": "apply", "project": "pie-js", "task": "pie-js-54-asset-library", "to": "queue"}, 60)]


def test_queue_returns_all_readiness_refusals(ops, monkeypatch):
    findings = [{"code": "no_check", "message": "add a check"}]
    monkeypatch.setattr(ops, "_panel_post", lambda *a, **k: {"ok": False, "ready": False, "findings": findings})
    result = ops.task_queue("pie-js", "pie-js-54-asset-library")
    assert result["ok"] is False and result["findings"] == findings


def test_invalid_task_reference_does_not_post(ops):
    result = ops.task_dispatch("../outside", "not a task")
    assert result["ok"] is False
    assert ops.calls == []


def test_panel_gate_refusal_is_returned(ops, monkeypatch):
    monkeypatch.setattr(ops, "_panel_post", lambda *a, **k: {"ok": False, "gate": "room", "error": "no free room slots"})
    result = ops.task_dispatch("pie-js", "pie-js-32-filter")
    assert result == {"ok": False, "gate": "room", "error": "no free room slots"}


def test_room_wait_returns_on_finished_room(ops, monkeypatch):
    monkeypatch.setattr(ops, "_room_row", lambda _cid: ({"cid": "123", "status": "finished", "verdict": "merged"}, None))
    result = ops.room_wait("123")
    assert result["done"] is True and result["room"]["verdict"] == "merged"


def test_room_wait_reports_owner_attention(ops, monkeypatch):
    monkeypatch.setattr(ops, "_room_row", lambda _cid: ({"cid": "123", "status": "paused", "next_actor": "owner"}, None))
    result = ops.room_wait("123")
    assert result["done"] is False and result["needs_attention"] is True


def test_room_wait_bounds_inputs_without_polling(ops, monkeypatch):
    monkeypatch.setattr(ops, "_room_row", lambda _cid: pytest.fail("invalid wait must not query the panel"))
    assert ops.room_wait("123", timeout_seconds=241)["ok"] is False
    assert ops.room_wait("123", poll_seconds=1)["ok"] is False


def test_temporary_project_uses_preview_digest_then_create(ops, monkeypatch):
    monkeypatch.setattr(ops.secrets, "token_hex", lambda _n: "12345678")
    responses = [
        {"ok": True, "plan": {"digest": "digest-from-panel"}},
        {"ok": True, "name": "agent-import-tool-12345678", "path": "/projects/agent-import-tool-12345678", "branch": "main"},
    ]
    calls = []
    monkeypatch.setattr(ops, "_panel_post", lambda path, body, timeout=30: calls.append((path, body, timeout)) or responses.pop(0))
    result = ops.temporary_project_create("Import Tool!")
    assert result["ok"] is True and result["temporary"] is True and result["artifacts_retained"] is True
    assert result["cleanup_minutes"] == 45
    assert calls[0][0] == "/api/dash/new-project"
    assert calls[0][1]["action"] == "preview" and calls[0][1]["name"] == result["name"]
    assert result["name"].startswith("agent-import-tool-")
    assert calls[1] == ("/api/dash/new-project", {"action": "create", "name": result["name"], "confirm": "digest-from-panel", "temporary": True}, 90)


def test_temporary_project_refusal_stops_before_create(ops, monkeypatch):
    calls = []
    monkeypatch.setattr(ops, "_panel_post", lambda path, body, timeout=30: calls.append((path, body)) or {"ok": False, "error": "project name refused"})
    result = ops.temporary_project_create("work")
    assert result["ok"] is False and len(calls) == 1 and calls[0][1]["action"] == "preview"
