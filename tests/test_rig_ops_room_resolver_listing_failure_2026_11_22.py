"""rig-ops resolves a room id against the panel's listing; a listing that failed is not an empty one (2026-11-22).

When `GET /api/dash/rooms` timed out, `_panel_get` returned `{"_error": ...}` and `_room_row` read that dict as the rows: iterating it gave
its keys, none a room, so `room`, `room_action`, `room_message`, `room_result` and `room_wait` answered "no room matching '<id>'" for rooms
that existed (on 2026-11-22 that sent the operator to report 9 rooms deleted that were still there). The resolver now says the listing
failed, with the panel's reason, and posts nothing. Tier 1: the MCP library is stubbed, the panel's calls are recorded.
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
FAILED = {"_error": "panel request failed", "host": "devtools", "stdout": "", "stderr": "\n[rig-ops: timed out after 20s]", "exit_code": None}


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
    loader = importlib.machinery.SourceFileLoader("rig_ops_room_resolver_test", RIG_OPS)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("rig_ops_room_resolver_test", loader))
    loader.exec_module(module)
    module.posted = []
    module.listing = FAILED
    monkeypatch.setattr(module, "_panel_get", lambda path, timeout=20: module.listing)
    monkeypatch.setattr(module, "_panel_post", lambda path, body, timeout=30: module.posted.append((path, body)) or {"ok": True})
    return module


def test_a_failed_listing_is_reported_as_such_not_as_no_matching_room(ops):
    row, refused = ops._room_row("4c1b8ccb")
    assert row is None
    assert "no room matching" not in refused["_error"]
    assert "could not list the rooms" in refused["_error"] and "panel request failed" in refused["_error"]


@pytest.mark.parametrize("call", [
    lambda ops: ops.room("4c1b8ccb"),
    lambda ops: ops.room_action("4c1b8ccb", "continue"),
    lambda ops: ops.room_action("4c1b8ccb", "delete", confirm=True),
])
def test_the_tools_that_resolve_an_id_pass_the_failure_on_and_post_nothing(ops, call):
    answer = call(ops)
    assert "could not list the rooms" in answer["_error"]
    assert ops.posted == []


def test_a_listing_that_answers_still_resolves_and_refuses_an_unknown_id(ops):
    ops.listing = {"rows": [{"cid": A}]}
    assert ops._room_row("4c1b8ccb")[0]["cid"] == A
    assert ops._room_row("ffffffff")[1]["_error"] == "no room matching 'ffffffff'"
