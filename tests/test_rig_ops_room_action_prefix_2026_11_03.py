"""rig-ops `room_action` takes the 8-character room id every view prints, resolved the way `room` resolves it (2026-11-03).

`room_action(cid='4c1b8ccb', ...)` posted the prefix as it was and the panel answered 422; the full cid answered 200. One resolver (`_room_row`) now
serves `room` and `room_action`: a prefix becomes the one full cid before the post, an unknown or ambiguous one is refused with that reason, a full
cid goes unchanged, and the panel's own answer (a refusal's body included) comes back as it gave it. Tier 1: the MCP library is stubbed, the panel's
calls are recorded.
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
B = "8dc8e373-1111-4222-8333-444455556666"
C = "8dc8e374-1111-4222-8333-444455556666"
ROWS = {"rows": [{"cid": A}, {"cid": B}, {"cid": C}]}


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
    loader = importlib.machinery.SourceFileLoader("rig_ops_room_action_test", RIG_OPS)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("rig_ops_room_action_test", loader))
    loader.exec_module(module)
    module.posted, module.asked = [], []
    monkeypatch.setattr(module, "_panel_get", lambda path, timeout=20: module.asked.append(path) or ROWS)
    monkeypatch.setattr(module, "_panel_post", lambda path, body, timeout=30: module.posted.append((path, body)) or {"ok": True})
    return module


def test_an_eight_character_prefix_is_resolved_to_the_full_cid_before_the_post(ops):
    assert ops.room_action("4c1b8ccb", "continue") == {"ok": True}
    assert ops.posted == [("/api/dash/room", {"action": "continue", "cid": A})]


def test_a_full_cid_goes_unchanged_and_needs_no_listing(ops):
    ops.room_action(B, "requeue")
    assert ops.posted == [("/api/dash/room", {"action": "requeue", "cid": B})] and ops.asked == []


def test_an_unknown_or_an_ambiguous_prefix_is_refused_with_its_reason_and_posts_nothing(ops):
    unknown = ops.room_action("ffffffff", "continue")
    assert "no room matching 'ffffffff'" in unknown["_error"]
    ambiguous = ops.room_action("8dc8e37", "continue")
    assert "matches 2 rooms" in ambiguous["_error"] and B[:12] in ambiguous["_error"] and C[:12] in ambiguous["_error"]
    assert ops.posted == []


def test_the_destructive_confirmation_is_asked_before_anything_is_resolved(ops):
    assert "confirm=True" in ops.room_action("4c1b8ccb", "delete")["_error"]
    assert ops.asked == [] and ops.posted == []


def test_a_decide_action_polls_the_resolved_cid(ops, monkeypatch):
    seen = []
    results = iter([{"id": 1}, {"id": 2, "result": "merged"}])
    monkeypatch.setattr(ops, "_panel_get", lambda path, timeout=20: seen.append(path) or (ROWS if path.endswith("/rooms") else next(results)))
    monkeypatch.setattr(ops.time, "sleep", lambda s: None)
    assert ops.room_action("4c1b8ccb", "merge") == {"result": "merged"}
    assert ops.posted == [("/api/decide", {"cid": A, "action": "merge"})] or ops.posted == [("/api/decide", {"action": "merge", "cid": A})]
    assert "/api/decide/result?cid=" + A in seen


def test_the_panels_refusal_comes_back_as_it_gave_it(ops, monkeypatch):
    refusal = {"ok": False, "error": "HTTP Error 422: Unprocessable Content", "detail": "cid is not a room of this rig"}
    monkeypatch.setattr(ops, "_panel_post", lambda path, body, timeout=30: refusal)
    assert ops.room_action("4c1b8ccb", "continue") == refusal


def test_room_and_room_action_share_one_resolver(ops):
    row, refused = ops._room_row("4c1b8ccb")
    assert row["cid"] == A and refused is None
    assert ops._room_row("8dc8e37")[1]["_error"].startswith("'8dc8e37' matches 2 rooms")
    assert ops._room_row(B)[0]["cid"] == B, "an exact cid wins over longer ones that share it"
