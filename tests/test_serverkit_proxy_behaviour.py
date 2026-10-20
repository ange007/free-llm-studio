"""rig-canvas-2026-10-06-tools-on-demand: what the real `_ProfiledServer` does with a proxied call.

The class is sliced out of serverkit-mcp/server.py and run over a fake MCPServer base (the `mcp` package is not in the test environment), so what
is pinned is behaviour, not where lines stand: a proxied call must meet the library guard under the REAL tool's name, with `args` as a dict, and
the tool must not run when the guard or the schema says no. (The same class ran against the real mcp 2.3.0 in a throwaway container on CT 109.)
"""
import asyncio
import difflib
import json
import os
import re
import sys
import types

import conftest

SERVER = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "serverkit-mcp", "server.py")
NAMES = ["_PREFIX", "_query_value", "_tools_wanted", "PROXY_FIND", "PROXY_CALL", "PROXY_NAMES", "_FIND_LIMIT", "_JSON_TYPES", "proxy_wanted", "_bare",
         "hidden_tools", "proxy_specs", "_plain", "find_hidden", "_describe", "_value_ok", "check_args", "proxy_target", "proxy_args",
         "LIB_PROFILE", "LIB_ANSWER", "lib_refusal", "_query_of", "_as_tools", "_said", "_ProfiledServer"]
APP = {"type": "object", "properties": {"app": {"type": "string"}, "filter": {"type": "string"}, "worktree": {"type": "string"}}, "required": ["app"]}
SCHEMAS = {"run_e2e": APP, "run_tests": APP, "validate_code": {"type": "object", "properties": {"project": {"type": "string"}}},
           "host_memory": {"type": "object", "properties": {}}}
LIB = "tools=run_tests,validate_code&proxy=1&profile=lib"


class M:
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def model_copy(self, update=None):
        return M(**dict(self.__dict__, **(update or {})))


def _server(calls, own=None):
    tools = [M(name=n, description="does %s" % n, input_schema=s) for n, s in SCHEMAS.items()]

    class Base:
        def __init__(self, name):
            self.name = name

        async def _handle_call_tool(self, ctx, params):
            calls.append((params.name, params.arguments))
            return M(content=[M(type="text", text="ran " + params.name)], is_error=False)

        async def _handle_list_tools(self, ctx, params):
            return M(tools=list(tools))

    class Tool:
        @staticmethod
        def model_validate(spec):
            return M(name=spec["name"], description=spec["description"], input_schema=spec["inputSchema"])

    ns = conftest.load_symbols_from_script(SERVER, NAMES, extra_globals={
        "re": re, "json": json, "difflib": difflib, "asyncio": asyncio, "sys": sys, "MCPServer": Base, "Tool": Tool,
        "CallToolResult": lambda content, is_error=False: M(content=content, is_error=is_error),
        "TextContent": lambda type, text: M(type=type, text=text), "_room_projects": lambda tree: own})
    return ns["_ProfiledServer"]("serverkit")


def _call(server, query, name, arguments):
    ctx = types.SimpleNamespace(request=types.SimpleNamespace(url=types.SimpleNamespace(query=query)))
    return asyncio.run(server._handle_call_tool(ctx, M(name=name, arguments=arguments)))


def _text(result):
    return " ".join(c.text for c in result.content)


def test_run_e2e_through_call_tool_is_refused_for_a_library_room_and_never_reaches_the_tool():
    calls = []
    server = _server(calls)                       # the room's own projects are not known: e2e cannot be told to be its own
    got = _call(server, LIB, "call_tool", {"name": "run_e2e", "args": {"app": "kontrl"}})
    assert got.is_error and "does not run the suites of the projects that import it" in _text(got)
    assert calls == []
    got = _call(server, LIB, "serverkit_call_tool", {"name": "serverkit_run_e2e", "args": {"app": "kontrl", "worktree": "abc12345"}})
    assert got.is_error and calls == [], "the prefixed spelling meets the same guard"


def test_a_room_that_is_not_a_library_room_reaches_run_e2e_through_the_proxy_and_the_tool_gets_the_real_name():
    calls = []
    got = _call(_server(calls), "tools=run_tests&proxy=1&profile=app", "call_tool", {"name": "run_e2e", "args": {"app": "kontrl"}})
    assert not got.is_error and calls == [("run_e2e", {"app": "kontrl"})]


def test_json_text_args_reach_the_guard_as_a_dict_and_the_tool_as_a_dict():
    calls = []
    server = _server(calls, own={"mine"})
    got = _call(server, LIB, "call_tool", {"name": "run_tests", "args": '{"app": "kontrl", "worktree": "abc12345"}'})
    assert got.is_error and "does not run the suites" in _text(got) and calls == [], "the guard read `app` from a dict: not one of the room's own"
    got = _call(server, LIB, "call_tool", {"name": "run_tests", "args": '{"app": "mine", "worktree": "abc12345"}'})
    assert not got.is_error
    (name, args), = calls
    assert name == "run_tests" and isinstance(args, dict) and args == {"app": "mine", "worktree": "abc12345"}


def test_a_mistake_in_args_is_a_sentence_with_the_schema_and_the_tool_is_not_called():
    calls = []
    got = _call(_server(calls), "tools=validate_code&proxy=1", "call_tool", {"name": "run_tests", "args": {"filter": 3}})
    assert got.is_error and calls == []
    text = _text(got)
    assert "missing required argument `app`" in text and "argument `filter` must be string, got int" in text and '"required":["app"]' in text


def test_the_pair_is_refused_to_a_room_whose_entry_did_not_ask_for_it():
    calls = []
    for query in ("tools=run_tests", "proxy=1", "tools=run_tests&proxy=0", ""):
        got = _call(_server(calls), query, "find_tool", {})
        assert got.is_error and "not offered" in _text(got), query
    assert calls == []


def test_find_tool_answers_from_the_real_listing_with_the_schema():
    calls = []
    got = _call(_server(calls), "tools=run_tests&proxy=1", "find_tool", {"query": "memory"})
    data = json.loads(_text(got))
    assert [m["name"] for m in data["matches"]] == ["host_memory"] and data["matches"][0]["parameters"] == {"type": "object", "properties": {}}
    assert "run_tests" not in json.dumps(data["matches"]) and calls == []
