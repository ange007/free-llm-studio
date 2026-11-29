"""The `winssh` route's client is config, never a path the code guesses (2026-11-29).

The only host this rig reaches through the Windows side's OpenSSH binary is the hypervisor: its
authorized_keys trust the operator's Windows-side key, not the one WSL's own `ssh` presents. That
client's path is therefore a fact of this rig's workstation, and it lives in rig/mcp/hosts.toml
(`winssh_bin`). rig_ops.py used to carry a default of its own (the WSL mount path), so a rig whose
config left the key unset would reach for a path its machine may not have; now such a winssh host
is refused by name before anything runs, and a host whose route is the plain `ssh` is untouched by
the winssh setting either way.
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

    class _Stub:
        def __init__(self, *a, **k):
            pass
    fake = types.ModuleType("mcp.server.fastmcp")
    fake.FastMCP = FastMCP
    for name in ("mcp", "mcp.server", "mcp.server.auth"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    provider = types.ModuleType("mcp.server.auth.provider")
    provider.TokenVerifier, provider.AccessToken = type("TokenVerifier", (), {}), type("AccessToken", (), {})
    monkeypatch.setitem(sys.modules, "mcp.server.auth.provider", provider)
    settings = types.ModuleType("mcp.server.auth.settings")
    settings.AuthSettings = _Stub
    monkeypatch.setitem(sys.modules, "mcp.server.auth.settings", settings)
    monkeypatch.setitem(sys.modules, "mcp.server.fastmcp", fake)
    monkeypatch.delenv("RIG_OPS_TOKEN", raising=False)
    loader = importlib.machinery.SourceFileLoader("rig_ops_winssh_bin_test", RIG_OPS)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("rig_ops_winssh_bin_test", loader))
    loader.exec_module(module)
    return module


def _fake_run(cmd, **kwargs):
    _fake_run.cmd = cmd
    return types.SimpleNamespace(stdout="ok\n", stderr="", returncode=0)


@pytest.fixture(autouse=True)
def _no_fake_run_state():
    """Each test starts without a remembered command, so a test can prove nothing ran."""
    if hasattr(_fake_run, "cmd"):
        del _fake_run.cmd
    yield
    if hasattr(_fake_run, "cmd"):
        del _fake_run.cmd


def test_the_config_named_client_is_the_one_a_winssh_host_uses(ops, monkeypatch):
    monkeypatch.setattr(ops.subprocess, "run", _fake_run)
    result = ops.run_remote("hypervisor", "echo hi")
    assert result["exit_code"] == 0
    assert _fake_run.cmd[0] == ops.WINSSH_BIN == ops.ROUTES_CFG["winssh_bin"], "hosts.toml names the client"
    assert _fake_run.cmd[1:4] == ["-o", "BatchMode=yes", "-o"], "and the rest of the command is what the route gives"


def test_a_winssh_host_without_a_named_client_is_refused_before_anything_runs(ops, monkeypatch):
    monkeypatch.setattr(ops, "WINSSH_BIN", None)
    monkeypatch.setattr(ops.subprocess, "run", _fake_run)
    with pytest.raises(ValueError, match="winssh_bin"):
        ops.run_remote("hypervisor", "echo hi")
    assert not hasattr(_fake_run, "cmd"), "the refusal happens before the command is built"


def test_the_plain_ssh_route_needs_no_winssh_client_at_all(ops, monkeypatch):
    monkeypatch.setattr(ops, "WINSSH_BIN", None)
    monkeypatch.setattr(ops.subprocess, "run", _fake_run)
    result = ops.run_remote("devtools", "echo hi")
    assert result["exit_code"] == 0 and _fake_run.cmd[0] == ops.SSH_BIN == "ssh"


def test_no_wsl_mount_path_is_carried_in_the_code(ops):
    text = open(RIG_OPS, encoding="utf-8").read()
    assert "/mnt/c" not in text, "the client's path is rig/mcp/hosts.toml's, not the code's"
