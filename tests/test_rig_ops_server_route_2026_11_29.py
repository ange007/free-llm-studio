# -*- coding: utf-8 -*-
"""The server's own launch route (2026-11-29): the operator's door without WSL, over streamable-http.

The rig-ops MCP server has two transports and they are both the operator's: stdio, the process on the
owner's Windows PC (`bash run-rig-ops.sh`, .mcp.json), and `--http`, the route the rig's own host
publishes for a container (`rig-ops-mcp.service`, no WSL on that host). The second one is what this
guards: a machine that holds no ssh key to the panel still debugs the rig when it runs the server, and
the panel tools of that route must reach the panel through the local branch, with the token read off
the panel host's disk.

Found on the box that runs the panel, before the fix: a route server that reached the panel over ssh
would not start at all on a machine with no key there, and the bearer of the published route was a
second opinion rather than the one secret the route is asked for.
"""
import importlib.machinery
import importlib.util
import os
import sys
import types

import pytest

import conftest

RIG_OPS = os.path.join(conftest.REPO_ROOT, "rig", "mcp", "rig_ops.py")
LAUNCHER = os.path.join(conftest.REPO_ROOT, "rig", "mcp", "run-rig-ops.sh")
TOKEN = "tok-server-route-0123456789abcdef"


class FastMCP:
    instances = []

    def __init__(self, *a, **k):
        self.kwargs = k
        FastMCP.instances.append(self)

    def tool(self, *a, **k):
        return lambda fn: fn


class TokenVerifier:
    pass


class AccessToken:
    def __init__(self, **fields):
        self.fields = fields


class AuthSettings:
    def __init__(self, **fields):
        self.fields = fields


@pytest.fixture
def ops(monkeypatch):
    FastMCP.instances = []
    for name in ("mcp", "mcp.server", "mcp.server.auth"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    fake = types.ModuleType("mcp.server.fastmcp")
    fake.FastMCP = FastMCP
    monkeypatch.setitem(sys.modules, "mcp.server.fastmcp", fake)
    auth = types.ModuleType("mcp.server.auth.provider")
    auth.TokenVerifier, auth.AccessToken = TokenVerifier, AccessToken
    monkeypatch.setitem(sys.modules, "mcp.server.auth.provider", auth)
    settings = types.ModuleType("mcp.server.auth.settings")
    settings.AuthSettings = AuthSettings
    monkeypatch.setitem(sys.modules, "mcp.server.auth.settings", settings)
    monkeypatch.delenv("RIG_OPS_TOKEN", raising=False)
    # A host that mints the bearer somewhere else says so (RIG_OPS_TOKEN_FILE), but a route that was
    # never told keeps the [serve] token_file: the ambient variable must not decide which file the
    # route under test opens, or a test on a host that runs `rig-ops-mcp` proves the wrong fact.
    monkeypatch.delenv("RIG_OPS_TOKEN_FILE", raising=False)
    loader = importlib.machinery.SourceFileLoader("rig_ops_server_route_test", RIG_OPS)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("rig_ops_server_route_test", loader))
    loader.exec_module(module)
    return module


def test_the_launcher_is_the_one_that_carries_the_http_flag():
    text = open(LAUNCHER, encoding="utf-8").read()
    assert "--http" in text, "the server route is a launcher flag, not a hand-written second runner"
    assert "$mode --script \"$here/rig_ops.py\" \"$@\"" in text, "the flag reaches the script with no re-quoting of the rest"


def test_the_http_dispatch_refuses_to_serve_without_a_token_or_with_a_verifier_it_cannot_check():
    text = open(RIG_OPS, encoding="utf-8").read()
    main = text[text.index('if __name__ == "__main__":'):]
    assert 'if "--http" in sys.argv[1:]:' in main
    assert "no token for the http route" in main, "a route without its one bearer is not a route"
    assert "cannot check a bearer token" in main
    assert 'mcp.run(transport="streamable-http")' in main, "the route is streamable-http, the same server"


def test_the_route_server_is_built_on_its_own_address_port_and_path_with_the_one_bearer(ops):
    assert ops.SERVE_ADDR == "0.0.0.0" and ops.SERVE_PORT == 8941 and ops.SERVE_PATH == "/mcp"
    assert ops.SERVE_TOKEN_FILE == "/etc/rig-ops/token.env"
    assert len(FastMCP.instances) == 1
    server = FastMCP.instances[0]
    assert server.kwargs["host"] == ops.SERVE_ADDR
    assert server.kwargs["port"] == ops.SERVE_PORT
    assert server.kwargs["streamable_http_path"] == ops.SERVE_PATH
    # the SDK refuses a token_verifier without auth settings, so the route carries both (measured on
    # the host that runs the route: `Cannot specify auth_server_provider or token_verifier without auth settings`)
    assert server.kwargs["auth"] is ops.SERVE_AUTH
    assert server.kwargs["token_verifier"] is ops._SERVE_VERIFIER
    assert ops.SERVE_AUTH.fields["validate_token_resource"] is False, "RS-only: the verifier alone answers"
    assert ops.SERVE_AUTH.fields["resource_server_url"].endswith(ops.SERVE_PATH)


def test_a_token_in_the_serve_file_is_the_one_the_route_demands_and_the_environment_outranks_it(ops, monkeypatch, tmp_path):
    # a bare checkout means the host's own serve file is not there: point the door at a path that is not, and drop the
    # environment. Reading the live /etc/rig-ops/token.env here would put a real bearer in a test's output.
    monkeypatch.delenv("RIG_OPS_TOKEN", raising=False)
    monkeypatch.setattr(ops, "SERVE_TOKEN_FILE", str(tmp_path / "absent.env"))
    assert ops._serve_token() == "", "in a bare checkout no token file and no env mean no bearer"

    token_file = tmp_path / "token.env"
    token_file.write_text("RIG_OPS_TOKEN=" + TOKEN + "\n", encoding="utf-8")
    monkeypatch.setattr(ops, "SERVE_TOKEN_FILE", str(token_file))
    assert ops._serve_token() == TOKEN, "the [serve] token_file: one line, read here, never printed"

    monkeypatch.setenv("RIG_OPS_TOKEN", "tok-from-env-0123456789abcdef")
    assert ops._serve_token() == "tok-from-env-0123456789abcdef", "a hand-run server sets the bearer itself"
    monkeypatch.delenv("RIG_OPS_TOKEN")

    verifier = ops._bearer_verifier(TOKEN)
    assert isinstance(verifier, TokenVerifier), "the SDK's own auth hook, accepting one bearer"


def test_the_verifier_answers_only_for_the_one_bearer_it_was_given(ops):
    import asyncio

    verifier = ops._bearer_verifier(TOKEN)
    good = asyncio.run(verifier.verify_token(TOKEN))
    assert isinstance(good, AccessToken) and good.fields["token"] == TOKEN
    assert asyncio.run(verifier.verify_token("some other bearer")) is None, "a wrong token is no identity"
    assert asyncio.run(verifier.verify_token("")) is None, "no Authorization header is no identity"


def test_the_panel_mode_of_the_publishing_host_reads_the_token_off_its_own_disk(ops, monkeypatch, tmp_path):
    token_file = tmp_path / "panel.env"
    token_file.write_text("PANEL-TOKEN-VALUE-abcdef0123\n", encoding="utf-8")
    monkeypatch.setattr(ops, "PANEL_CFG", {"host": "devtools", "port": 8099, "token_file": str(token_file)})
    monkeypatch.setattr(ops, "PANEL_MODE", "local")

    assert ops._panel_token() == "PANEL-TOKEN-VALUE-abcdef0123", "local: this process reads the file the panel host holds"
    assert ops.panel_local() is True

    monkeypatch.setattr(ops, "PANEL_MODE", "ssh")
    assert ops._panel_token() == "", "the ssh route reads the token inside the script piped over ssh"
    assert ops.panel_local() is False


def test_the_local_mode_picks_the_host_that_names_this_machine(ops, monkeypatch):
    monkeypatch.setattr(ops, "PANEL_MODE", "auto")
    monkeypatch.setattr(ops, "PANEL_CFG", {"host": "devtools", "port": 8099, "token_file": "/var/lib/review-server/panel-token"})
    monkeypatch.setattr(ops, "HOSTS", {"devtools": {"address": "192.0.2.10"}})
    monkeypatch.setattr(ops, "_panel_address", lambda: "192.0.2.10")
    monkeypatch.setattr(ops, "_local_addresses", lambda: {"127.0.0.1", "192.0.2.10", "localhost"})
    assert ops.panel_local() is True, "the panel host of a host that names itself is this machine"
    monkeypatch.setattr(ops, "_local_addresses", lambda: {"127.0.0.1", "localhost"})
    assert ops.panel_local() is False, "an address this machine does not answer to is still a fact about another host"


def test_the_local_addresses_collect_the_interface_the_box_answers_on(ops, monkeypatch):
    """The measured failure of the `auto` pick (on the box that runs the panel, before the fix): the
    panel host names itself, the box's own hostname resolves to its loopback alias (127.0.1.1) and the
    box answered on its LAN interface - so a hostname-derived local list did not name the machine, the
    publishing host took the panel over ssh, and the local branch never ran there."""
    import socket as socket_module

    panel_address = "192.0.2.10"
    monkeypatch.setattr(socket_module, "gethostname", lambda: "devtools")
    monkeypatch.setattr(socket_module, "gethostbyname", lambda name: "127.0.1.1")

    class _FakeUDP:
        def __init__(self, *a, **k):
            pass

        def connect(self, destination):
            self.destination = destination

        def getsockname(self):
            return (panel_address, 43590)

        def close(self):
            pass

    monkeypatch.setattr(socket_module, "socket", lambda *a, **k: _FakeUDP())

    assert panel_address in ops._local_addresses(), "the box's own answer, even when its name resolved to a loopback alias"
    monkeypatch.setattr(ops, "_panel_address", lambda: panel_address)
    monkeypatch.setattr(ops, "PANEL_MODE", "auto")
    assert ops.panel_local() is True, "the host that publishes the route takes the local panel route"