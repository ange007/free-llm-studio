"""Tier 2: the machine callers of the panel still get through when the panel has a password.

A password on the panel must not stop the rig's own tools. They reach the panel one of three ways, and each way is proved here with the REAL
caller code against the REAL server (a password set, the loopback exemption switched the way each case needs):
  - a script on this host (rig-autodispatch's panelio, rig-health-daily, rig-overseer, rig-ship, panel-smoke, pt.py, the test slots): no
    credential, from a loopback address - let through by the host exemption;
  - a caller that holds the panel token (the bridge's sweeps and nudges in the studio-bridge container, conversation-mcp, the audit helpers):
    the token in X-Panel-Token is a credential for reads as well as writes;
  - nobody else: a caller with no token and no cookie that is not on this host is turned away (401), whatever it asks for.
The callers that only ever write already sent the token (a write needs it with or without a password), so they are unchanged.
"""
import importlib.machinery
import importlib.util
import os
import sys
import types

import pytest

import rigcore.panel.auth as auth

PASSWORD = "a long enough one"
HERE = os.path.dirname(os.path.abspath(__file__))
CONVERSATION_MCP = os.path.join(os.path.dirname(os.path.dirname(HERE)), "devtools-stacks", "conversation-mcp", "server.py")


@pytest.fixture
def closed(review_server_live):
    base, token, rs, tmp_path = review_server_live
    auth.set_password(rs.STATE_DIR, PASSWORD)
    token_file = tmp_path / "panel-token-for-callers"
    token_file.write_text(token + "\n", encoding="utf-8")
    return base, token, rs, str(token_file)


def test_a_script_on_this_host_reads_with_no_credential(closed):
    """rig-autodispatch (panelio.panel_get), rig-health-daily, rig-overseer, rig-ship's /api/now, the backup health check: plain urllib or curl to
    127.0.0.1 with no header."""
    base, token, rs, _file = closed
    rs.AUTH_LOOPBACK_EXEMPT = True
    import rigcore.dispatcher.panelio as panelio
    panelio._knobs.PANEL = base
    assert panelio.panel_get("/api/tasks") == []
    assert panelio.panel_get("/api/dash/rooms")["rows"] == []
    assert panelio.panel_get("/api/now") is not None


def test_the_same_script_is_turned_away_from_anywhere_else(closed):
    """The exemption is the host, not the request: with it off (what a remote address looks like to the gate) the same read is a 401."""
    base, token, rs, _file = closed
    rs.AUTH_LOOPBACK_EXEMPT = False
    import urllib.error
    import rigcore.dispatcher.panelio as panelio
    panelio._knobs.PANEL = base
    with pytest.raises(urllib.error.HTTPError) as refused:
        panelio.panel_get("/api/tasks")
    assert refused.value.code == 401


def test_the_bridge_sweep_reads_with_the_panel_token(closed, monkeypatch):
    """rigcore.review.sweeps.recommended_attempt_cids: a GET /api/tasks from the studio-bridge container (not loopback), which holds the token
    at /panel-token."""
    base, token, rs, token_file = closed
    rs.AUTH_LOOPBACK_EXEMPT = False
    import rigcore.common.config as config
    import rigcore.review.sweeps as sweeps
    said = []
    monkeypatch.setattr(sweeps._common, "log", lambda *words: said.append(" ".join(words)))
    monkeypatch.setattr(config, "PANEL_BASE_URL", base)
    monkeypatch.setattr(config, "PANEL_TOKEN_FILE", token_file)
    assert sweeps.recommended_attempt_cids() == {} and said == [], "the panel answered with its list of cards"
    monkeypatch.setattr(config, "PANEL_TOKEN_FILE", token_file + ".missing")
    assert sweeps.recommended_attempt_cids() == {}
    assert len(said) == 1 and "did not answer with cards" in said[0], "without the token the panel answers {ok: false}, which is said and not read as cards"


def test_the_audit_helpers_and_the_nudge_carry_the_token_for_reads_and_writes(closed, monkeypatch):
    base, token, rs, token_file = closed
    rs.AUTH_LOOPBACK_EXEMPT = False
    import json
    import urllib.request
    import rigcore.audit.canvasapi as canvasapi
    monkeypatch.setattr(canvasapi._config, "PANEL_TOKEN_FILE", token_file)       # the audit tools' own config (goal-watch, room-outcome-audit)
    headers = canvasapi.panel_headers()
    assert headers["X-Panel-Token"] == token
    with urllib.request.urlopen(urllib.request.Request(base + "/api/dash/rooms", headers=headers), timeout=30) as answer:
        assert json.loads(answer.read())["rows"] == []
    nudge = urllib.request.Request(base + "/api/dash/dispatch-nudge", data=json.dumps({"reason": "a room ended"}).encode("utf-8"), method="POST",
                                   headers={"Content-Type": "application/json", "X-Panel-Token": token})     # what dispatchnudge._post sends
    with urllib.request.urlopen(nudge, timeout=30) as answer:
        assert answer.status == 200, "a write: the token passes the gate and the write check"
    import urllib.error
    with pytest.raises(urllib.error.HTTPError) as refused:
        urllib.request.urlopen(urllib.request.Request(base + "/api/dash/rooms"), timeout=30)
    assert refused.value.code == 401


def test_conversation_mcp_lists_its_lanes_with_the_panel_token(closed, monkeypatch):
    """conversation-mcp's `_panel` (GET /api/dash/lanes, POST /api/dash/room-switch; any path will do here) from its own container: `_panel` sends the token on every call now."""
    base, token, rs, token_file = closed
    rs.AUTH_LOOPBACK_EXEMPT = False
    fake = types.ModuleType("mcp.server.mcpserver")

    class MCPServer:                                                   # the decorator the real one gives is not what is under test
        def __init__(self, *args, **kwargs):
            pass

        def tool(self, *args, **kwargs):
            return lambda function: function

        def run(self, *args, **kwargs):
            pass
    fake.MCPServer = MCPServer
    for name, module in (("mcp", types.ModuleType("mcp")), ("mcp.server", types.ModuleType("mcp.server")), ("mcp.server.mcpserver", fake)):
        monkeypatch.setitem(sys.modules, name, module)
    loader = importlib.machinery.SourceFileLoader("conversation_mcp_under_test", CONVERSATION_MCP)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    server = importlib.util.module_from_spec(spec)
    loader.exec_module(server)
    server.PANEL_URL, server.PANEL_TOKEN_FILE = base, token_file
    answer, error = server._panel("/api/tasks")
    assert error == "" and answer == [], (answer, error)
    server.PANEL_TOKEN_FILE = token_file + ".missing"
    answer, error = server._panel("/api/tasks")
    assert "sign in" in error or answer.get("code") == "login", "no token, no password, not this host: the panel turns it away"


def test_a_curl_with_the_token_header_passes_and_the_header_is_checked_for_exactness(closed):
    """rig-ship's `curl -H X-Panel-Token` on /api/now, rig/mcp's panel_get, rig-stale-holds' _panel_get: a header, nothing else."""
    base, token, rs, _file = closed
    rs.AUTH_LOOPBACK_EXEMPT = False
    import urllib.error
    import urllib.request
    with urllib.request.urlopen(urllib.request.Request(base + "/api/now", headers={"X-Panel-Token": token}), timeout=30) as answer:
        assert answer.status == 200
    for wrong in (token[:-1], token + "x", ""):
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(urllib.request.Request(base + "/api/now", headers={"X-Panel-Token": wrong}), timeout=30)
        assert refused.value.code == 401


def test_the_pages_panel_smoke_walks_are_open_from_this_host(closed):
    """rig/panel-smoke and rig/slot-test --panel-smoke: a headless browser on 109 at https://127.0.0.1:8100 walks these pages with no cookie."""
    base, token, rs, _file = closed
    rs.AUTH_LOOPBACK_EXEMPT = True
    import http.client
    host = base.split("//", 1)[1]
    for path in ("/", "/dash", "/tasks", "/providers", "/settings", "/inbox", "/projects"):
        connection = http.client.HTTPConnection(host, timeout=30)
        connection.request("GET", path)
        response = connection.getresponse()
        response.read()
        assert response.status in (200, 302) and "/login" not in (response.getheader("Location") or ""), path
