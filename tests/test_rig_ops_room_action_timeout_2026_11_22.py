"""rig-ops `room_action` waits long enough for a destructive action to finish (2026-11-22).

The panel's `delete` and `abandon` stop the room and each of its child rooms first (status read, interrupt, up to 10 s waiting for it to
stop) and only then delete the conversation (`rigcore.panel.roomstops`), all against the canvas: measured 62-93 s a room on 2026-11-22.
`room_action` posted them with `_panel_post`'s 30 s default, so the call answered "timed out after 30s" while the panel was still working,
and most of those deletions never finished (9 rooms asked, 1 gone). The destructive actions now get `DESTRUCTIVE_TIMEOUT` (240 s, the same
order as `room_result`'s 180 s); every other action keeps the default. Tier 1: the MCP library is stubbed, the panel's calls are recorded.
"""
import importlib.machinery
import importlib.util
import os
import sys
import types

import pytest

import conftest

RIG_OPS = os.path.join(conftest.REPO_ROOT, "rig", "mcp", "rig_ops.py")
A = "4c1b8ccb-1111-4222-8333-444455556666"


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
    loader = importlib.machinery.SourceFileLoader("rig_ops_room_action_timeout_test", RIG_OPS)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("rig_ops_room_action_timeout_test", loader))
    loader.exec_module(module)
    module.posted = []
    monkeypatch.setattr(module, "_panel_get", lambda path, timeout=20: {"rows": [{"cid": A}]})
    monkeypatch.setattr(module, "_panel_post", lambda path, body, timeout=30: module.posted.append((path, body, timeout)) or {"ok": True})
    return module


@pytest.mark.parametrize("action", ["delete", "abandon"])
def test_a_destructive_action_waits_for_the_panel_to_finish(ops, action):
    assert ops.room_action(A, action, confirm=True) == {"ok": True}
    [(path, body, timeout)] = ops.posted
    assert (path, body) == ("/api/dash/room", {"action": action, "cid": A})
    assert timeout >= 180, "a delete takes 60-90 s on the panel; 30 s cut it off mid-way"


@pytest.mark.parametrize("action", ["continue", "requeue", "run", "stop", "review"])
def test_every_other_room_action_keeps_the_default_wait(ops, action):
    ops.room_action(A, action)
    [(_, _, timeout)] = ops.posted
    assert timeout == 30
