"""rig-canvas-2026-10-06-tools-on-demand, item 2: the tools a room's ServerKit entry does not list stay reachable through find_tool/call_tool.

The pure helpers are sliced out of the real serverkit-mcp/server.py (no `mcp` package, no host): the listing the pair adds, the search, the
argument check that turns a mistake into a sentence, and the name resolution. The wiring (the pair is answered ahead of the tool manager,
a proxied call goes back through the same guard as a direct one) is pinned from the source text; the real MCP API was exercised in a
throwaway container at the pinned version (see the task file).
"""
import difflib
import io
import json
import os
import re

import pytest

import conftest

SERVER = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "serverkit-mcp", "server.py")
NAMES = ["_PREFIX", "_query_value", "PROXY_FIND", "PROXY_CALL", "PROXY_NAMES", "_FIND_LIMIT", "_JSON_TYPES", "proxy_wanted", "_bare",
         "hidden_tools", "proxy_specs", "_plain", "find_hidden", "_describe", "_value_ok", "check_args", "proxy_target", "proxy_args"]


@pytest.fixture(scope="module")
def S():
    return conftest.load_symbols_from_script(SERVER, NAMES, extra_globals={"re": re, "json": json, "difflib": difflib})


def _tool(name, description, props=None, required=()):
    schema = {"type": "object", "title": name + "Arguments", "properties": props or {}}
    if required:
        schema["required"] = list(required)
    return {"name": name, "description": description, "parameters": schema}


S_STR = {"type": "string", "title": "S"}
TOOLS = [
    _tool("run_tests", "Run the application's test suite.", {"app": S_STR, "filter": {"type": "string", "default": ""}}, ["app"]),
    _tool("list_apps", "List all applications managed by ServerKit, with id, name, status, type, and domains."),
    _tool("start_app", "Start an application: the panel's API call, then compose on the host.", {"app_id": {"type": "integer", "title": "App Id"}}, ["app_id"]),
    _tool("migrate_test", "Run the migrations on the test database.", {"app": S_STR, "path": S_STR, "worktree": S_STR}, ["app"]),
    _tool("migration_status", "Which migrations have run on the test database.", {"app": S_STR}, ["app"]),
    _tool("compose_up", "Bring the application's compose stack up.", {"app": S_STR}, ["app"]),
    _tool("lint_code", "Lint the paths.", {"project": S_STR, "paths": {"type": "array", "items": {"type": "string"}}}, ["project", "paths"]),
]
LISTED = {"run_tests", "lint_code"}


def test_the_pair_is_listed_only_when_the_entry_asks_for_it(S):
    assert S["proxy_wanted"]("tools=a,b&proxy=1") and S["proxy_wanted"]("proxy=true")
    assert not S["proxy_wanted"]("tools=a,b") and not S["proxy_wanted"]("") and not S["proxy_wanted"]("proxy=0")


def test_hidden_tools_are_the_ones_the_listing_leaves_out_and_never_the_pair_itself(S):
    names = [t["name"] for t in S["hidden_tools"](TOOLS + [_tool("find_tool", "x")], LISTED)]
    assert names == ["compose_up", "list_apps", "migrate_test", "migration_status", "start_app"]
    assert [t["name"] for t in S["hidden_tools"](TOOLS, {"serverkit_run_tests"})][0:1] == ["compose_up"]        # a prefixed name in `?tools=` counts


def test_the_two_definitions_count_the_hidden_tools_and_stay_small(S):
    specs = S["proxy_specs"](["start_app", "list_apps"])
    assert [s["name"] for s in specs] == ["find_tool", "call_tool"]
    assert specs[0]["description"].startswith("2 more ServerKit tools are not in your list")
    assert specs[1]["inputSchema"]["required"] == ["name"] and specs[1]["inputSchema"]["properties"]["args"]["type"] == "object"
    many = S["proxy_specs"](["tool_%d" % i for i in range(28)])
    assert len(json.dumps(many)) < 800, "the pair must cost far less than the 28 tools it hides (about 20k characters)"


def test_find_with_no_words_lists_every_hidden_tool_in_one_line_each(S):
    got = S["find_hidden"](TOOLS, LISTED, "")
    assert [row["name"] for row in got["hidden"]] == ["compose_up", "list_apps", "migrate_test", "migration_status", "start_app"]
    assert all(len(row["what"]) <= 90 for row in got["hidden"]) and "parameters" not in got["hidden"][0]


def test_find_returns_the_best_matches_with_their_schema_without_the_title_noise(S):
    got = S["find_hidden"](TOOLS, LISTED, "migrate migrations")
    assert [m["name"] for m in got["matches"]][:2] == ["migrate_test", "migration_status"]
    params = got["matches"][0]["parameters"]
    assert params["required"] == ["app"] and "title" not in params and "title" not in params["properties"]["app"]
    assert "run_tests" not in json.dumps(got), "a listed tool is not found: it is already in the room's list"
    assert set(got["other_hidden"]) == {"compose_up", "list_apps", "start_app"}


def test_a_property_named_title_keeps_its_schema(S):
    assert S["_plain"]({"properties": {"title": {"type": "string", "title": "T"}}, "title": "X"}) == {"properties": {"title": {"type": "string"}}}


def test_find_says_so_when_nothing_matches(S):
    got = S["find_hidden"](TOOLS, LISTED, "kubernetes")
    assert got["matches"] == [] and "nothing matched" in got["note"]


def test_find_limits_the_schemas_it_returns(S):
    many = [_tool("tool_%d" % i, "does a thing with widgets") for i in range(9)]
    got = S["find_hidden"](many, set(), "widgets")
    assert len(got["matches"]) == S["_FIND_LIMIT"] and len(got["other_hidden"]) == 9 - S["_FIND_LIMIT"]


@pytest.mark.parametrize("args,expected", [
    ({"app": "kontrl"}, []),
    ({}, ["missing required argument `app`"]),
    ({"app": "kontrl", "wat": 1}, ["unknown argument `wat` (this tool takes: app, path, worktree)"]),
    ({"app": 5}, ["argument `app` must be string, got int"]),
])
def test_check_args_names_the_argument_and_what_the_schema_wants(S, args, expected):
    schema = TOOLS[3]["parameters"]
    assert S["check_args"](schema, args) == expected


def test_check_args_types_arrays_enums_unions_and_booleans(S):
    check = S["check_args"]
    schema = {"properties": {"paths": {"type": "array", "items": {"type": "string"}}, "n": {"type": "integer"},
                             "level": {"enum": ["light", "deep"]}, "ref": {"anyOf": [{"type": "string"}, {"type": "null"}]}}, "required": ["paths"]}
    assert check(schema, {"paths": ["a"], "n": 3, "level": "light", "ref": None}) == []
    assert check(schema, {"paths": "a"}) == ["argument `paths` must be array, got str"]
    assert check(schema, {"paths": [1]}) == ["argument `paths` must be array, got list"]
    assert check(schema, {"paths": [], "n": True}) == ["argument `n` must be integer, got bool"]
    assert check(schema, {"paths": [], "level": "hard"}) == ["argument `level` must be one of 'light', 'deep', got str"]
    assert check(schema, {"paths": [], "ref": 7}) == ["argument `ref` must be string or null, got int"]
    assert check({"properties": {}}, {"x": 1}) == ["unknown argument `x` (this tool takes: no arguments)"]
    assert check({"properties": {}, "additionalProperties": True}, {"x": 1}) == []
    assert check(schema, "paths") == ["args must be an object of {argument name: value}, not str"]


def test_a_name_resolves_bare_or_prefixed_and_a_miss_says_what_was_meant(S):
    tool, why = S["proxy_target"](TOOLS, "serverkit_migrate_test")
    assert tool["name"] == "migrate_test" and why == ""
    tool, why = S["proxy_target"](TOOLS, "migrate_tests")
    assert tool is None and "did you mean migrate_test" in why
    tool, why = S["proxy_target"](TOOLS, "frobnicate")
    assert tool is None and "call find_tool" in why
    tool, why = S["proxy_target"](TOOLS, "call_tool")
    assert tool is None and "the proxy itself" in why


def test_args_may_arrive_as_a_json_text_and_none_means_no_arguments(S):
    assert S["proxy_args"]('{"app": "x"}') == {"app": "x"} and S["proxy_args"](None) == {} and S["proxy_args"]("") == {}
    assert S["proxy_args"]("not json") == "not json"            # handed to check_args, which refuses it in a sentence
    assert S["proxy_args"]({"a": 1}) == {"a": 1}


def _source():
    return io.open(SERVER, encoding="utf-8").read()


def test_the_pair_is_answered_ahead_of_the_tool_manager_and_a_proxied_call_goes_back_through_the_guard():
    src = _source()
    call = src.split("async def _handle_call_tool(self, ctx, params)", 1)[1].split("async def _proxy", 1)[0]
    assert call.index("in PROXY_NAMES") < call.index("lib_refusal") < call.index("super()._handle_call_tool")
    proxy = src.split("async def _proxy", 1)[1].split("async def _handle_list_tools", 1)[0]
    assert "wanted and proxy_wanted(query)" in proxy, "not offered: refused for a room whose entry did not ask"
    assert proxy.index("check_args") < proxy.index("self._handle_call_tool(ctx, params.model_copy"), "args are checked before the real call"
    assert '"name": target["name"]' in proxy, "the real tool's name goes back in, so the library guard sees `run_e2e`, not `call_tool`"


def test_the_listing_adds_the_pair_only_for_a_narrowed_entry_that_asked():
    src = _source()
    lst = src.split("async def _handle_list_tools(self, ctx, params)", 1)[1].split("mcp = _ProfiledServer", 1)[0]
    assert lst.index("if not wanted:") < lst.index("proxy_wanted(query)") < lst.index("proxy_specs(")
    assert "Tool.model_validate" in lst and "from mcp.types import CallToolResult, TextContent, Tool" in src


def test_the_worker_profile_writer_passes_the_flag_on():
    writer = io.open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "canvas-worker-profiles"), encoding="utf-8").read()
    assert 'row.get("proxy")' in writer and 'query["proxy"] = "1"' in writer


def test_the_skill_that_fires_on_migration_tools_also_fires_when_they_are_called_through_the_proxy():
    hook = io.open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "canvas-workspace", "skill-on-tool.py"), encoding="utf-8").read()
    assert 'r"call_tool$"' in hook and "migration_status" in hook.split('r"call_tool$"', 1)[1].split("\n", 1)[0]
