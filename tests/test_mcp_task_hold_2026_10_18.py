"""rig-ops' `task_hold`, `task_release` and `task_holds` (2026-10-18): the tools post to the panel's `/api/dash/task` (`hold`, `release`) and read
`/api/dash/task-holds`, the way `room_action` posts to `/api/dash/room` through `_panel_post`. Tier 1: the MCP library is stubbed (this checkout needs
no `mcp` package to test a request shape) and the two panel calls are recorded, never made.
"""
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
    loader = importlib.machinery.SourceFileLoader("rig_ops_hold_test", RIG_OPS)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("rig_ops_hold_test", loader))
    loader.exec_module(module)
    calls = {"post": [], "get": []}
    monkeypatch.setattr(module, "_panel_post", lambda path, body, timeout=30: calls["post"].append((path, body)) or {"ok": True})
    monkeypatch.setattr(module, "_panel_get", lambda path, timeout=20: calls["get"].append(path) or {"holds": []})
    module.calls = calls
    return module


def test_task_hold_posts_the_hold_action_with_who_hours_and_why(ops):
    assert ops.task_hold("pie-js", "pie-js-32-filter", "claude", hours=6, why="rewriting the filter") == {"ok": True}
    assert ops.calls["post"] == [("/api/dash/task", {"action": "hold", "project": "pie-js", "task": "pie-js-32-filter", "who": "claude",
                                                     "hours": 6, "why": "rewriting the filter"})]


def test_task_hold_defaults_to_four_hours_and_no_reason(ops):
    ops.task_hold("pie-js", "pie-js-32-filter", "codex")
    assert ops.calls["post"][0][1] == {"action": "hold", "project": "pie-js", "task": "pie-js-32-filter", "who": "codex", "hours": 4, "why": ""}


def test_task_release_posts_the_release_action(ops):
    ops.task_release("pie-js", "pie-js-32-filter")
    assert ops.calls["post"] == [("/api/dash/task", {"action": "release", "project": "pie-js", "task": "pie-js-32-filter"})]


def test_task_holds_reads_the_listing(ops):
    assert ops.task_holds() == {"holds": []}
    assert ops.calls["get"] == ["/api/dash/task-holds"] and ops.calls["post"] == []


def test_a_call_without_a_holder_or_a_task_posts_nothing(ops):
    assert "_error" in ops.task_hold("pie-js", "pie-js-32-filter", "")
    assert "_error" in ops.task_hold("", "pie-js-32-filter", "claude")
    assert "_error" in ops.task_release("pie-js", "")
    assert ops.calls["post"] == []


def test_the_panels_own_error_comes_back_unchanged_and_redacted(ops, monkeypatch):
    monkeypatch.setattr(ops, "_panel_post", lambda path, body, timeout=30: {"ok": False, "error": "pie-js/x is held by claude: key sk-abcdefghijklmnopqrstuvwxyz123456"})
    got = ops.task_hold("pie-js", "x", "codex")
    assert got["ok"] is False and "held by claude" in got["error"] and "abcdefghijklmnopqrstuvwxyz123456" not in got["error"]
