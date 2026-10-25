"""rig-canvas-2026-10-06-tools-on-demand: what the shipped worker-tool-profiles.json says about the proxy and about need_tools, and what
rig-core does with it when the serverkit-mcp it meets is older than the data.

The rule behind the trims (tests/test_room_profile_trims.py): a tool a task `check:` maps to is never hidden, not even behind the proxy.
"""
import json
import re
import urllib.parse

import conftest
from test_room_profile_trims import MCP, SERVER, _dispatch, _table

SK = {"serverkit": {"url": "http://sk:8933/mcp", "transport": "http"}}
SHORT = "tools=run_npm_script,run_unit_spec,run_suite,run_tests,run_e2e,validate_code,lint_code,install_deps,run_phpunit&proxy=1"


def test_every_runner_plan_check_can_name_stays_listed_in_every_list_of_every_trimmed_room(tmp_path):
    conftest.load_bridge(tmp_path)
    import rigcore.common.checkplan as checkplan
    checks = ["npx vitest run a.test.ts", "npm test", "npm run build", "php artisan test tests/Feature/A.php", "vendor/bin/phpunit --filter=A",
              "npx playwright test e2e/a.spec.ts", "sk-run tests app", "sk-run e2e app", "proj-test kontrl unit", "proj-test kontrl e2e-desktop"]
    mapped = {step["tool"] for cmd in checks for step in checkplan.plan_check(cmd)[0]}
    assert {"run_unit_spec", "run_npm_script", "run_tests", "run_phpunit", "run_e2e"} <= mapped
    for name, trim in _table()["rooms"].items():
        for key in ("serverkit", "proxy_serverkit"):
            if trim.get(key):
                assert mapped <= set(trim[key]), (name, key, mapped - set(trim[key]))


def test_the_long_list_is_the_safe_default_and_the_short_one_is_a_subset_of_it():
    """An old rig-core reads only `serverkit`: it must be the list that loses nothing. The migration and app tools sit in it."""
    for name, trim in _table()["rooms"].items():
        if trim.get("proxy_serverkit"):
            assert set(trim["proxy_serverkit"]) < set(trim["serverkit"]), name
            assert {"list_apps", "compose_up", "start_app", "stop_app", "run_php", "migrate_test", "migration_status"} <= set(trim["serverkit"]), name


def test_the_short_list_with_the_proxy_is_used_only_when_the_live_listing_has_find_tool(tmp_path, monkeypatch):
    D = _dispatch(tmp_path, monkeypatch, _table(), SK)
    monkeypatch.setattr(D, "serverkit_proxy_listed", lambda url, names: True)
    url = D.canvas_agent_settings("full", [])["mcp_config"]["serverkit"]["url"]
    assert url == "http://sk:8933/mcp?" + SHORT
    monkeypatch.setattr(D, "serverkit_proxy_listed", lambda url, names: False)         # an older image, or one that did not answer
    url = D.canvas_agent_settings("full", [])["mcp_config"]["serverkit"]["url"]
    assert "proxy" not in url and "list_apps" in url and "migration_status" in url and "run_php" in url, url


def test_an_entry_with_a_short_list_and_no_long_one_lists_everything_when_the_proxy_is_missing(tmp_path, monkeypatch):
    D = _dispatch(tmp_path, monkeypatch, {"rooms": {"full": {"proxy_serverkit": ["run_tests"]}}}, SK)
    assert D.canvas_agent_settings("full", [])["mcp_config"]["serverkit"]["url"] == "http://sk:8933/mcp"
    monkeypatch.setattr(D, "serverkit_proxy_listed", lambda url, names: True)
    assert D.canvas_agent_settings("full", [])["mcp_config"]["serverkit"]["url"] == "http://sk:8933/mcp?tools=run_tests&proxy=1"


class _Reply:
    def __init__(self, text):
        self.text = text


def _probe(tmp_path, monkeypatch, answer, asked):
    conftest.load_bridge(tmp_path)
    import rigcore.dispatch as D
    D._common.cache_drop("")

    def post(url, data=None, timeout=None, headers=None):
        asked.append((url, timeout))
        if isinstance(answer, Exception):
            raise answer
        return _Reply(answer)
    monkeypatch.setattr(D.requests, "post", post)
    return D


def _sse(*names):
    tools = [{"name": n} for n in names]
    return "event: message\ndata: " + json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"tools": tools}}) + "\n\n"


def test_the_listing_is_asked_with_the_proxy_url_a_short_timeout_and_cached(tmp_path, monkeypatch):
    asked = []
    D = _probe(tmp_path, monkeypatch, _sse("run_tests", "find_tool", "call_tool"), asked)
    names = ["run_tests", "validate_code"]
    assert D.serverkit_proxy_listed("http://sk:8933/mcp", names) is True
    assert asked == [("http://sk:8933/mcp?tools=run_tests,validate_code&proxy=1", D.PROXY_PROBE_TIMEOUT)] and D.PROXY_PROBE_TIMEOUT <= 5
    assert D.serverkit_proxy_listed("http://sk:8933/mcp", names) is True and len(asked) == 1, "cached: every room start must not ask"


def test_an_old_server_a_dead_server_and_nonsense_all_mean_no_proxy(tmp_path, monkeypatch):
    for answer in (_sse("run_tests", "validate_code"), OSError("refused"), "<html>502</html>", "", '{"result": {}}'):
        asked = []
        D = _probe(tmp_path, monkeypatch, answer, asked)
        assert D.serverkit_proxy_listed("http://sk:8933/mcp", ["run_tests"]) is False, answer
    asked = []
    D = _probe(tmp_path, monkeypatch, '{"jsonrpc": "2.0", "id": 1, "result": {"tools": [{"name": "find_tool"}]}}', asked)       # a plain JSON body, not SSE
    assert D.serverkit_proxy_listed("http://sk:8933/mcp", ["run_tests"]) is True


def test_the_shipped_hidden_tools_are_real_tools_and_none_of_them_is_a_runner():
    with open(SERVER, encoding="utf-8") as handle:
        real = set(re.findall(r"@mcp\.tool\(\)\s+(?:async\s+)?def (\w+)", handle.read()))
    hidden = real - set(_table()["rooms"]["full"]["proxy_serverkit"])
    assert {"list_apps", "compose_up", "start_app", "stop_app", "run_php", "migrate_test", "migration_status"} <= hidden
    assert not hidden & {"run_tests", "run_unit_spec", "run_npm_script", "run_e2e", "run_phpunit", "validate_code"}


def test_need_tools_targets_are_profiles_the_rig_writes_and_a_library_room_only_gets_guarded_ones():
    table = _table()
    written = {row["canvas_profile"] for row in table["profiles"].values()} | {"default"}
    sets = table["need_tools"]["sets"]
    assert {"browser", "all"} <= set(sets), "the static schema of need_tools_v1 names these two"
    for name, per in sets.items():
        assert set(per) <= written and set(per.values()) <= written, name
    lib_guarded = {row["canvas_profile"] for key, row in table["profiles"].items() if (row.get("guard") or key) == "lib"}
    assert lib_guarded == {"worker-lib", "worker-lib-site"}
    for name, per in sets.items():
        assert per["worker-lib"] in lib_guarded, "%s: a library room's upgrade must keep the lib guard" % name
    assert "browser_tool_set" in table["profiles"]["lib-site"]["tools"] and "run_e2e" in table["profiles"]["lib-site"]["serverkit"]
    assert sets["browser"]["worker-app"] == table["profiles"]["site"]["canvas_profile"]


def test_the_lib_guard_reaches_the_url_of_the_upgraded_library_profile():
    """canvas-worker-profiles writes `profile=` from the row's `guard`: lib-site is answered as `lib`, a profile with no guard as its own key."""
    writer = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/canvas-worker-profiles"
    ns = conftest.load_symbols_from_script(writer, ["mcp_url"], extra_globals={"urllib": urllib})
    table = _table()["profiles"]
    got = urllib.parse.urlsplit(ns["mcp_url"]("http://sk:8933/mcp", "lib-site", table["lib-site"]))
    assert urllib.parse.parse_qs(got.query)["profile"] == ["lib"]
    assert urllib.parse.parse_qs(urllib.parse.urlsplit(ns["mcp_url"]("http://sk/mcp", "site", table["site"])).query)["profile"] == ["site"]
    assert urllib.parse.parse_qs(urllib.parse.urlsplit(ns["mcp_url"]("http://sk/mcp", "lib", table["lib"])).query)["profile"] == ["lib"]
