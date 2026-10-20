"""A settings-built room is shown only the tools the rig measured it to use (rig-canvas-2026-10-06-tools-on-demand, first slice).

Measured on 109 over 86 retained canvas conversations (58,050 events, 2026-09-24 .. 2026-10-18): a `full` room carried 68-69 tool
schemas (about 79k characters) and called 7 of the 36 ServerKit tools, `workflow` 0 times, websearch and context7 0 times. The trims
are data (`rooms` in worker-tool-profiles.json) read by `rigcore.dispatch.room_profile`; no entry means the unmodified profile.
"""
import json
import os
import re

import conftest

PROFILES = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "etc-openhands", "worker-tool-profiles.json")
SERVER = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "serverkit-mcp", "server.py")


def _table():
    with open(PROFILES, encoding="utf-8") as handle:
        return json.load(handle)


def _dispatch(tmp_path, monkeypatch, table, mcp=None):
    conftest.load_bridge(tmp_path)
    import rigcore.dispatch as D

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {"agent_settings": {"condenser": {}, "agent_context": {}, "schema_version": 2, "mcp_config": mcp or {}}}

    monkeypatch.setattr(D.requests, "get", lambda *a, **kw: Reply())
    monkeypatch.setattr(D, "starting_instruction", lambda: "")
    monkeypatch.setattr(D._canvas, "oh_headers", lambda: {})
    monkeypatch.setattr(D._canvas, "mcp_alive", lambda spec: True)
    monkeypatch.setattr(D, "worker_table", lambda: table)
    monkeypatch.setattr(D, "serverkit_proxy_listed", lambda url, names: False)          # a test that wants the proxy says so (test_tools_on_demand_data)
    return D


MCP = {"serverkit": {"url": "http://sk:8933/mcp", "transport": "http"}, "websearch": {"url": "http://ws/mcp"},
       "context7": {"url": "http://c7/mcp"}, "conversation": {"url": "http://cv/mcp"}}


def test_no_entry_leaves_the_profile_as_it_is(tmp_path, monkeypatch):
    D = _dispatch(tmp_path, monkeypatch, {})
    assert D.room_profile("full") is D.TOOL_PROFILES["full"]
    s = D.canvas_agent_settings("full", [])
    assert [t["name"] for t in s["tools"]] == D.TOOL_PROFILES["full"]["tools"]


def test_an_entry_drops_tool_sets_and_servers_and_narrows_serverkit(tmp_path, monkeypatch):
    table = {"rooms": {"full": {"drop_tools": ["workflow_tool_set", "terminal"], "drop_mcp": ["websearch", "context7"],
                                "serverkit": ["run_tests", "validate_code"]}}}
    D = _dispatch(tmp_path, monkeypatch, table, MCP)
    s = D.canvas_agent_settings("full", [])
    names = [t["name"] for t in s["tools"]]
    assert "workflow_tool_set" not in names and "browser_tool_set" in names
    assert "terminal" in names, "a trim never takes terminal or file_editor"
    assert set(s["mcp_config"]) == {"serverkit", "conversation"}
    assert s["mcp_config"]["serverkit"]["url"] == "http://sk:8933/mcp?tools=run_tests,validate_code"
    assert MCP["serverkit"]["url"] == "http://sk:8933/mcp"           # the settings' own entry is not edited
    assert D.TOOL_PROFILES["full"]["mcp"] == ["serverkit", "context7", "websearch", "conversation"]


def test_other_profiles_and_unknown_names_are_not_touched_by_an_entry(tmp_path, monkeypatch):
    D = _dispatch(tmp_path, monkeypatch, {"rooms": {"full": {"drop_mcp": ["websearch"]}}}, MCP)
    assert D.room_profile("research") is D.TOOL_PROFILES["research"]
    assert "websearch" not in D.room_profile("no-such-profile")["mcp"]       # an unknown name is `full`, trimmed as `full` is


def test_the_serverkit_url_keeps_its_other_query_and_replaces_an_old_tools_list(tmp_path):
    conftest.load_bridge(tmp_path)
    import rigcore.dispatch as D
    got = D.narrow_serverkit_url("http://sk/mcp?profile=app&tools=a,b", ["run_tests", "lint_code"])
    assert got == "http://sk/mcp?profile=app&tools=run_tests,lint_code"
    assert D.narrow_serverkit_url("http://sk/mcp", ["x"]) == "http://sk/mcp?tools=x"


def test_the_shipped_trims_name_real_profiles_and_real_serverkit_tools():
    table = _table()
    with open(SERVER, encoding="utf-8") as handle:
        real = set(re.findall(r"@mcp\.tool\(\)\s+(?:async\s+)?def (\w+)", handle.read()))
    assert real, "no tools found in serverkit-mcp/server.py"
    for name, trim in table["rooms"].items():
        assert set(trim) <= {"drop_tools", "drop_mcp", "serverkit", "proxy_serverkit"}, name
        assert not set(trim.get("serverkit") or ()) - real, (name, set(trim.get("serverkit") or ()) - real)
        assert not set(trim.get("proxy_serverkit") or ()) - real, name
        assert not {"terminal", "file_editor"} & set(trim.get("drop_tools") or ()), name


def test_the_shipped_entries_are_for_profiles_the_rig_has(tmp_path):
    conftest.load_bridge(tmp_path)
    import rigcore.dispatch as D
    assert set(_table()["rooms"]) <= set(D.TOOL_PROFILES)
    assert "review" not in _table()["rooms"]                        # the reviewer's own tools are its role's, untouched here


def test_the_shipped_full_room_loses_what_it_never_called(tmp_path, monkeypatch):
    D = _dispatch(tmp_path, monkeypatch, _table(), MCP)
    s = D.canvas_agent_settings("full", [])
    assert "workflow_tool_set" not in [t["name"] for t in s["tools"]]
    assert set(s["mcp_config"]) == {"serverkit", "conversation"}      # conversation stays: skills 00-defaults and model-tiering name it
    assert "app_logs" not in s["mcp_config"]["serverkit"]["url"] and "run_tests" in s["mcp_config"]["serverkit"]["url"]


def test_the_app_worker_profile_no_longer_lists_app_logs():
    table = _table()
    assert "app_logs" not in table["profiles"]["app"]["serverkit"]
    assert "migrate_test" in table["profiles"]["app"]["serverkit"]
