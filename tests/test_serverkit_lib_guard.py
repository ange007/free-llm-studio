"""rig-dispatch-2026-10-14-a-library-task-asks-for-app-e2e-its-room-cannot-run, step 3 (docs/research/2026-10-14-library-changes-proven-on-consumers.md 2(c)).

A profile hides a tool from a room's listing; it does not stop a call by name. A library room's serverkit entry carries `?profile=lib`,
and the MCP answers its calls: no e2e, and no call on a project that is not the room's own. sk-run says the same for a tree key.
The helpers are sliced out of the real files (no `mcp` package, no host).
"""
import io
import json
import os
import re

import conftest

ROOT = conftest.REPO_ROOT
SERVER = os.path.join(ROOT, "devtools-stacks", "serverkit-mcp", "server.py")
SK_RUN = os.path.join(ROOT, "devtools-stacks", "app-host-scripts", "sk-run")
WRITER = os.path.join(ROOT, "devtools-stacks", "host-scripts", "canvas-worker-profiles")
PROFILES = json.load(io.open(os.path.join(ROOT, "devtools-stacks", "etc-openhands", "worker-tool-profiles.json"), encoding="utf-8"))


def _server():
    return conftest.load_symbols_from_script(SERVER, ["LIB_PROFILE", "LIB_ANSWER", "_query_value", "lib_refusal"])


def test_a_library_room_gets_the_answer_for_e2e_and_for_a_project_that_is_not_its_own():
    ns = _server()
    answer, refuse = ns["LIB_ANSWER"], ns["lib_refusal"]
    assert "does not run the suites of the projects that import it" in answer
    assert refuse("lib", "validate_code", "libs/x", {"x"}) is None      # a full path to its own project is its own
    assert refuse("lib", "run_e2e", "@foundation", None) == answer              # own unknown: e2e cannot be told to be the room's own
    assert refuse("lib", "run_e2e", "kontrl", {"@foundation"}) == answer       # e2e on a project that is not the room's own
    assert refuse("lib", "run_tests", "kontrl", {"@foundation"}) == answer
    assert refuse("lib", "run_unit_spec", "@foundation", {"@foundation"}) is None
    assert refuse("lib", "run_unit_spec", "@foundation", None) is None           # the tree is not known: the host decides
    assert refuse("lib", "run_tests", "", {"@foundation"}) is None                # a call with no app names no project
    assert refuse("lib", "run_tests", "kontrl", {"@foundation", "kontrl"}) is None  # a room that holds both is in both


def test_a_mixed_tree_runs_e2e_on_its_own_app_and_nowhere_else():
    ns = _server()
    refuse, answer = ns["lib_refusal"], ns["LIB_ANSWER"]
    own = {"@foundation", "kontrl"}
    assert refuse("lib", "run_e2e", "kontrl", own) is None
    assert refuse("lib", "run_e2e", "pie-js", {"pie-js"}) is None             # a library's own Playwright run is its room's to make
    assert refuse("lib", "run_e2e", "other", own) == answer
    assert refuse("lib", "run_e2e", "", own) == answer


def test_the_host_question_has_a_short_timeout_and_a_failure_is_cached_as_unknown_for_a_minute():
    calls, now = [], [1000.0]

    def remote(verb, app, arg="", worktree="", timeout=0, extra="", lifetime=0, floor=60):
        calls.append((verb, app, timeout, floor))
        return {"exit_code": None, "error": "timed out after 15s", "output": ""}

    class Clock:
        time = staticmethod(lambda: now[0])

    ns = conftest.load_symbols_from_script(SERVER, ["_LEAVES_TTL_S", "_LEAVES_TIMEOUT_S", "_leaves", "_room_projects"],
                                           extra_globals={"_remote": remote, "time": Clock})
    assert ns["_LEAVES_TIMEOUT_S"] == 15
    assert ns["_room_projects"]("7bdf6009-aa") is None and calls == [("room-projects", "7bdf6009-aa", 15, 15)]
    assert ns["_room_projects"]("7bdf6009-aa") is None and len(calls) == 1          # cached as unknown: the host is not asked again
    now[0] += 61
    assert ns["_room_projects"]("7bdf6009-aa") is None and len(calls) == 2          # and asked again after a minute


def test_remote_lets_a_caller_use_a_budget_below_a_minute():
    server = io.open(SERVER, encoding="utf-8").read()
    assert "floor: int = 60" in server and "min(max(int(timeout), floor), 1800)" in server


def test_the_guard_cannot_turn_into_a_protocol_error():
    server = io.open(SERVER, encoding="utf-8").read()
    body = server.split("async def _handle_call_tool(self, ctx, params)", 1)[1].split("async def _handle_list_tools", 1)[0]
    assert body.index("try:") < body.index("lib_refusal") < body.index("except Exception") < body.index("super()._handle_call_tool")
    assert 'tool != "run_e2e"' not in body                                          # the own projects are asked for e2e too


def test_the_serverkit_image_pins_mcp():
    docker = io.open(os.path.join(ROOT, "devtools-stacks", "serverkit-mcp", "Dockerfile"), encoding="utf-8").read()
    assert "mcp==2.3.0" in docker


def test_an_application_room_still_runs_e2e_and_any_app():
    refuse = _server()["lib_refusal"]
    assert refuse("app", "run_e2e", "kontrl", {"kontrl"}) is None
    assert refuse("", "run_e2e", "kontrl", None) is None
    assert refuse("role:reviewer", "run_tests", "kontrl", {"x"}) is None


def test_the_profile_is_read_from_the_url_query_and_names_the_table_key():
    ns = _server()
    assert ns["_query_value"]("tools=run_tests&profile=lib", "profile") == "lib" == ns["LIB_PROFILE"]
    assert ns["_query_value"]("tools=run_tests", "profile") == "" and ns["_query_value"]("", "profile") == ""
    assert ns["LIB_PROFILE"] in PROFILES["profiles"] and "run_e2e" in PROFILES["profiles"]["lib"]["serverkit"]
    writer = io.open(WRITER, encoding="utf-8").read()
    assert '"profile": row.get("guard") or key' in writer              # the table key, or the `guard` a variant of it names (lib-site)


def test_the_call_path_asks_the_host_for_the_rooms_projects_and_sk_run_answers():
    server = io.open(SERVER, encoding="utf-8").read()
    assert "async def _handle_call_tool(self, ctx, params)" in server and '_remote("room-projects", worktree, ' in server
    sk = io.open(SK_RUN, encoding="utf-8").read()
    assert "  room-projects)" in sk and "room-projects " in sk.split("deny \"unknown verb", 1)[1].split(")", 1)[0]
    # the same sentence in both places, and the guard comes before the "room retired" refusal it would otherwise become
    assert re.search(r'^LIB_ANSWER="(.*)"$', sk, re.M).group(1) == _server()["LIB_ANSWER"]
    assert sk.index('deny "$LIB_ANSWER"') < sk.index('deny "room retired: worktree $WT_DIR does not exist')


def test_the_worker_brief_of_a_library_room_says_the_gate_runs_the_consumers(tmp_path):
    import test_worker_brief_and_profiles as wb
    ns = wb._load(tmp_path)
    path, workdir = wb._task(tmp_path, "libs/@foundation", "foundation-i18n-15", {"acceptance": "both apps' full e2e green"})
    rule = ns["worker_brief"].__globals__["_prompts"].consumers_rule()
    assert rule in ns["worker_brief"]("foundation-i18n-15", "libs/@foundation", workdir, "b", path, "worker-lib", "")
    app_path, app_dir = wb._task(tmp_path, "kontrl", "kontrl-01", {"acceptance": "the page shows the price"})
    assert rule not in ns["worker_brief"]("kontrl-01", "kontrl", app_dir, "b", app_path, "worker-app", "")
    assert rule not in ns["worker_brief"]("kontrl-01", "kontrl", app_dir, "b", app_path, "", "")


def test_room_leaves_names_the_projects_a_rooms_tree_holds(tmp_path):
    import subprocess
    import sys
    import pytest
    if sys.platform.startswith("win"):
        pytest.skip("runs the sk-run shell functions under bash on Linux")
    sk = io.open(SK_RUN, encoding="utf-8").read()
    funcs = sk[sk.index("is_application() {"):sk.index("\nMAX_SECONDS=1800")]
    for d in ("projects/kontrl", "projects/libs/@foundation", "stacks/kontrl", "projects/.worktrees/7bdf6009-aa/@foundation",
              "projects/.worktrees/7bdf6009-aa/node_modules", "projects/.worktrees/11111111-bb/kontrl",
              "projects/.worktrees/11111111-bb/@foundation"):
        (tmp_path / d).mkdir(parents=True)
    script = 'set -u\nPROJECTS=%s/projects STACKS=%s/stacks ALLOWED_APPS=""\n%s\nroom_leaves "$WT_ROOT/$1"\n' % (tmp_path, tmp_path, funcs)
    run = lambda key: subprocess.run(["bash", "-c", script, "x", key], capture_output=True, text=True).stdout.split()    # noqa: E731
    assert run("7bdf6009-aa") == ["@foundation"]                       # a library room: its library, not node_modules
    assert sorted(run("11111111-bb")) == ["@foundation", "kontrl"]      # a room that holds both is in both
    assert run("no-such-tree") == []
