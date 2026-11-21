"""2026-11-22, measured on 192.168.1.232 over 14 days: 151 MCP calls in 50 of 196 rooms ended with "MCP tool '<name>' timed out after 300 seconds"
(run_unit_spec 74, run_e2e 25, run_npm_script 23, run_suite 10, install_deps 8), some of them called with `timeout: 900`. SDK 1.49.3 cuts every MCP
call at 300 s and so does the transport's httpx read; serverkit runs one for up to 960 s by default (1800 asked), a test seat included. The room got a
generic timeout, called again, and the first run kept its seat. `canvas_ui_tool._apply_mcp_run_wait` makes a tool that takes a `timeout` argument wait
the budget serverkit itself applies plus a margin, per call, and leaves every other MCP tool on the SDK's cut. The SDK is not importable here, so
`openhands.sdk.mcp.tool` and `mcp.shared._httpx_utils` are stand-ins with the SDK's shape (checked live against 1.49.3 the same day); the patch is the
real source text.
"""
import copy
import logging
import os
import re
import sys
import types

import conftest

TOOL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "canvas-workspace", "rig-tools", "canvas_ui_tool.py")
SERVERKIT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "serverkit-mcp", "server.py")
NAMES = ["MCP_RUN_DEFAULT_S", "MCP_RUN_FLOOR_S", "MCP_RUN_MAX_S", "MCP_RUN_MARGIN_S", "_mcp_run_wait", "_apply_mcp_run_wait"]
SDK_CUT = 300


class Executor:
    """`MCPToolExecutor`: a plain class whose `__call__` waits `self.timeout` for the call (here it answers what it would wait)."""

    def __init__(self, tool_name, client, timeout=SDK_CUT):
        self.tool_name, self.client, self.timeout = tool_name, client, timeout

    def __call__(self, action, conversation=None):
        return self.timeout


class Definition:
    """`MCPToolDefinition`: `create(mcp_tool, mcp_client)` is a classmethod returning one definition holding a fresh executor."""

    def __init__(self, mcp_tool, executor):
        self.mcp_tool, self.executor = mcp_tool, executor

    @classmethod
    def create(cls, mcp_tool, mcp_client):
        return [cls(mcp_tool, Executor(mcp_tool.name, mcp_client))]


def _tool(monkeypatch):
    sdk = types.ModuleType("openhands.sdk.mcp.tool")
    sdk.MCPToolExecutor, sdk.MCPToolDefinition = type("MCPToolExecutor", (Executor,), {}), type("MCPToolDefinition", (Definition,), {})
    sdk.MCPToolDefinition.create = classmethod(lambda cls, mcp_tool, mcp_client: [cls(mcp_tool, sdk.MCPToolExecutor(mcp_tool.name, mcp_client))])
    httpx_utils = types.ModuleType("mcp.shared._httpx_utils")
    httpx_utils.MCP_DEFAULT_SSE_READ_TIMEOUT = 300.0
    chain = {"openhands": None, "openhands.sdk": None, "openhands.sdk.mcp": None, "openhands.sdk.mcp.tool": sdk,
             "mcp": None, "mcp.shared": None, "mcp.shared._httpx_utils": httpx_utils}
    for name, module in chain.items():
        chain[name] = module or types.ModuleType(name)
        monkeypatch.setitem(sys.modules, name, chain[name])
    for name, module in chain.items():
        if "." in name:
            parent, leaf = name.rsplit(".", 1)
            setattr(chain[parent], leaf, module)
    ns = conftest.load_symbols_from_script(TOOL, NAMES, extra_globals={"_logger": logging.getLogger("rig-test"), "copy": copy})
    return ns, sdk, httpx_utils


def _spec(name, *props):
    return types.SimpleNamespace(name=name, inputSchema={"type": "object", "properties": {p: {"type": "string"} for p in props}})


def _action(**data):
    return types.SimpleNamespace(data=data)


def test_a_runner_waits_the_budget_serverkit_gives_the_call_and_no_less_than_the_sdk(monkeypatch):
    ns, sdk, _ = _tool(monkeypatch)
    assert ns["_apply_mcp_run_wait"]().startswith("patched")
    # the SDK's own call (openhands/sdk/mcp/utils.py, 1.49.3): keyword arguments only
    runner = sdk.MCPToolDefinition.create(mcp_tool=_spec("run_unit_spec", "app", "spec", "worktree", "timeout"), mcp_client=None)[0].executor
    assert runner(_action(app="a", spec="s")) == 960 + 60                  # no timeout: serverkit's default 960
    assert runner(_action(app="a", timeout=900)) == 900 + 60
    assert runner(_action(timeout="1200")) == 1200 + 60
    assert runner(_action(timeout=9999)) == 1800 + 60                     # held to serverkit's 1800
    assert runner(_action(timeout=5)) == SDK_CUT                          # 60 + 60 is under the SDK's own cut: that stays
    assert runner(_action(timeout="0")) == SDK_CUT                        # a non-empty value is int() held to the floor, as serverkit reads it
    assert runner(_action(timeout=-5)) == SDK_CUT
    assert runner(_action(timeout="soon")) == 960 + 60                    # int() refuses it (serverkit errors at once): the default is only an upper bound
    assert runner.timeout == SDK_CUT                                      # each call waits on a copy: the shared executor is unchanged
    positional = sdk.MCPToolDefinition.create(_spec("run_e2e", "timeout"), None)[0].executor
    assert positional(_action(timeout=600)) == 600 + 60


def test_a_tool_without_a_timeout_argument_keeps_the_sdk_cut(monkeypatch):
    ns, sdk, _ = _tool(monkeypatch)
    ns["_apply_mcp_run_wait"]()
    search = sdk.MCPToolDefinition.create(mcp_tool=_spec("web_search", "query"), mcp_client=None)[0].executor
    assert search(_action(query="q", timeout=900)) == SDK_CUT             # an argument its schema does not declare changes nothing
    assert search(action=_action(query="q")) == SDK_CUT


def test_the_transport_read_never_ends_a_call_before_its_wait_and_a_second_apply_changes_nothing(monkeypatch):
    ns, sdk, httpx_utils = _tool(monkeypatch)
    ns["_apply_mcp_run_wait"]()
    assert httpx_utils.MCP_DEFAULT_SSE_READ_TIMEOUT == 1800 + 60
    call = sdk.MCPToolExecutor.__call__
    assert ns["_apply_mcp_run_wait"]() == "already applied"
    assert sdk.MCPToolExecutor.__call__ is call


def test_a_changed_sdk_is_reported_failed_not_patched(monkeypatch):
    ns, sdk, _ = _tool(monkeypatch)
    del sdk.MCPToolDefinition
    verdict = ns["_apply_mcp_run_wait"]()
    assert "missing" in verdict and "left unpatched" in verdict


def test_the_wait_follows_serverkits_own_budget_rule():
    """The two numbers live in two containers; this keeps them one rule. serverkit: `budget = 960 if not timeout else min(max(int(timeout), floor), 1800)`
    with `floor: int = 60` on `_remote`."""
    with open(SERVERKIT, encoding="utf-8") as handle:
        source = handle.read()
    rule = re.search(r"budget = (\d+) if not timeout else min\(max\(int\(timeout\), floor\), (\d+)\)", source)
    floor = re.search(r"def _remote\([^)]*floor: int = (\d+)", source, re.S)
    assert rule and floor, "serverkit's run budget rule moved: follow it in canvas_ui_tool's MCP_RUN_* numbers"
    with open(TOOL, encoding="utf-8") as handle:
        tool = handle.read()
    mine = {name: int(re.search(r"^%s = (\d+)" % name, tool, re.M).group(1)) for name in ("MCP_RUN_DEFAULT_S", "MCP_RUN_FLOOR_S", "MCP_RUN_MAX_S")}
    assert mine == {"MCP_RUN_DEFAULT_S": int(rule.group(1)), "MCP_RUN_FLOOR_S": int(floor.group(1)), "MCP_RUN_MAX_S": int(rule.group(2))}
