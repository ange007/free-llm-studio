"""The rig side of a standalone project (toolchain packs design 2026-10-25, step s5): its kind as the app host says it, a check written
in its pack's own words (`flutter test test/x_test.dart`), the gate of its packs' gate suites through run_suite, the e2e declarations read
from the merge target's head, and the room tools run_suite / list_suites with the library guard and the trimmed verbs.
"""
import json
import os
import re

import conftest
import pytest
import rigcore.actions.result as result
import rigcore.common.checkplan as checkplan
import rigcore.common.config as config
import rigcore.common.measure as measure
import rigcore.common.packspec as packspec
import rigcore.common.projectkind as projectkind
import rigcore.gate.e2e as e2e
import rigcore.gate.packs as packs
import rigcore.onbase as onbase

SERVER = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "serverkit-mcp", "server.py")


@pytest.fixture
def shapes(tmp_path, monkeypatch):
    path = tmp_path / "project-shapes.json"
    path.write_text(json.dumps({".serverkit": {"apps": {"kontrl": {"kind": "application"}, "kontrl-mobile": {"kind": "standalone"},
                                                        "pie-js": {"kind": "component"}}}}))
    monkeypatch.setattr(config, "SHAPES_FILE", str(path))
    return path


def test_the_kind_is_the_app_hosts_and_a_library_is_known_by_its_path(shapes):
    assert projectkind.kind_of_project("kontrl-mobile") == "standalone" and projectkind.is_standalone("kontrl-mobile")
    assert projectkind.kind_of_project("components/pie-js") == "component" and projectkind.kind_of_project("kontrl") == "application"
    assert projectkind.kind_of_project("never-heard-of") == "" and measure.kind_of("never-heard-of") == "application"
    assert measure.kind_of("kontrl-mobile") == "standalone" and onbase._suite_steps("kontrl-mobile")[0]["tool"] == "run_suite"


def test_a_check_in_the_packs_own_words_is_its_run_suite_step():
    steps, why = checkplan.plan_check("flutter test test/core/api_test.dart && flutter analyze")
    assert why == "" and [(s["tool"], s["args"]) for s in steps] == [
        ("run_suite", {"suite": "flutter344:unit", "arg": "test/core/api_test.dart"}), ("run_suite", {"suite": "flutter344:analyze"})]
    assert checkplan.plan_check("flutter test")[0][0]["args"] == {"suite": "flutter344:unit"}
    assert checkplan.plan_check("proj-test kontrl-mobile flutter344:build")[0][0]["args"] == {"suite": "flutter344:build"}
    for bad in ("flutter test ../x_test.dart", "flutter test test/a_test.dart test/b_test.dart", "flutter test lib/main.dart",
                "flutter analyze lib", "proj-test kontrl-mobile flutter344:deploy"):
        assert checkplan.plan_check(bad)[0] == [], bad
    assert checkplan.plan_check("npx vitest run src/a.test.ts")[0][0]["tool"] == "run_unit_spec", "node's forms are untouched"


def test_a_standalone_project_measures_only_its_packs_suites(shapes):
    assert measure.unmeasurable("npm test", "kontrl-mobile")[0] == "verb_refused"
    assert measure.unmeasurable("flutter test test/a_test.dart", "kontrl-mobile", facts={"packs": ["flutter344"], "package": False,
                                "scripts": set(), "vitest": False, "playwright": False, "artisan": False, "phpunit": False}) is None
    lacks = measure.unmeasurable("flutter analyze", "kontrl-mobile", facts={"packs": [], "package": False, "scripts": set()})
    assert lacks[0] == "runner_absent" and "flutter344" in lacks[1]
    assert measure.base_class("flutter test test/a_test.dart", [], lambda p: False) == measure.CLASS_CREATES
    assert measure.base_class("flutter analyze", [], lambda p: True) == measure.CLASS_REGRESSION
    assert measure.specs_of("flutter test test/a_test.dart", []) == ["test/a_test.dart"]


def test_the_sk_run_verbs_of_a_standalone_project_are_pinned():
    sk = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "sk-run"), encoding="utf-8").read()
    found = re.search(r"if \[ \"\$APP_KIND\" = standalone \]; then\n  case \"\$verb\" in\n    ([a-z|-]+)\) : ;;", sk)
    assert found and set(found.group(1).split("|")) == set(measure.KIND_VERBS["standalone"])


def _header(pack="flutter344", suite="unit", parser="flutter-test", md5=None):
    md5 = md5 or packspec.pack_named(pack)["md5"]
    return "---SUITE pack=%s@%s suite=%s parser=%s tree=9373e28---\n" % (pack, md5, suite, parser)


LIST = ("flutter344 analyze arg=- gate=true advisory=no parser=dart-analyze\nflutter344 build arg=- gate=fallback advisory=no parser=build\n"
        "flutter344 deps arg=- gate=false advisory=no parser=-\nflutter344 lint arg=- gate=false advisory=yes parser=dart-format\n"
        "flutter344 unit arg=spec gate=true advisory=no parser=flutter-test\n")


def _host(monkeypatch, answers, asked):
    def run_in_tree(tool, args, timeout=0):
        asked.append((tool, args.get("suite", "")))
        text, code = answers[(tool, args.get("suite", ""))]
        return {"output": text, "exit_code": code}
    monkeypatch.setattr(packs._landing, "run_in_tree", run_in_tree)


def test_the_gate_of_a_standalone_project_runs_its_gate_suites_and_reads_each_with_its_parser(monkeypatch):
    asked = []
    _host(monkeypatch, {("list_suites", ""): (LIST, 0),
                        ("run_suite", "flutter344:analyze"): (_header(suite="analyze", parser="dart-analyze") + "No issues found! (ran in 3s)\n", 0),
                        ("run_suite", "flutter344:unit"): (_header() + "00:01 +3 -1: test/a_test.dart: x [E]\n00:02 +3 -1: Some tests failed.\n", 1)},
          asked)
    report = {}
    ok, line, excerpt, scope = packs.pack_gate_run("kontrl-mobile", "abc12345", report)
    assert ok is False and asked == [("list_suites", ""), ("run_suite", "flutter344:analyze"), ("run_suite", "flutter344:unit")]
    assert "flutter344 analyze: Analyze: no issues" in line and "flutter344 unit: Tests: 3 passed, 1 failed" in line and "[E]" in excerpt
    assert packs.pack_gate_run("kontrl-mobile", "", report)[0] is None, "never the canonical directory"


def test_a_project_without_a_unit_suite_is_gated_by_the_fallback_and_another_copy_of_the_pack_is_unmeasured(monkeypatch):
    asked = []
    _host(monkeypatch, {("list_suites", ""): (LIST, 0),
                        ("run_suite", "flutter344:analyze"): (_header(suite="analyze", parser="dart-analyze") + "No issues found!\n", 0),
                        ("run_suite", "flutter344:unit"): (_header() + 'Test directory "test" not found.\n', 1),
                        ("run_suite", "flutter344:build"): (_header(suite="build", parser="build", md5="00000000") + "Compiling...\n", 0)},
          asked)
    ok, line, _excerpt, _scope = packs.pack_gate_run("kontrl-mobile", "abc12345")
    assert ("run_suite", "flutter344:build") in asked and ok is None
    assert "flutter344 build: " in line and "00000000" in line and packspec.pack_named("flutter344")["md5"] in line


def test_the_e2e_declarations_are_read_from_the_merge_targets_head(monkeypatch):
    read = []
    monkeypatch.setattr(e2e, "read_branch_file", lambda project, ref, path: read.append((ref, path)) or "")
    monkeypatch.setattr(e2e, "run_planned", lambda project, key, wanted, known: (True, "ok", ""))
    runners = {"e2e": True}
    e2e.component_e2e_part("components/pie-js", "k", "merge-sha", ["src/a.ts"], runners, decl="target-sha")
    assert {ref for ref, _p in read} == {"target-sha"}
    read.clear()
    e2e.component_e2e_part("components/pie-js", "k", "merge-sha", ["src/a.ts"], runners)
    assert {ref for ref, _p in read} == {"merge-sha"}, "without a target, as before"


def test_the_room_tools_the_guard_and_the_trimmed_verbs():
    src = open(SERVER, encoding="utf-8").read()
    assert '"rollback-test", "suite"))' in src
    assert 'def run_suite(app: str, suite: str, arg: str = "", worktree: str = "", timeout: int = 0) -> dict:' in src
    assert 'return _remote("suite", app, suite, worktree, timeout, extra=arg)' in src and 'return _remote("suites", app, "", worktree)' in src
    namespace = {}
    block = src[src.index("def lib_refusal"):src.index("def _room_projects")]
    exec(compile("LIB_PROFILE = 'lib'\nLIB_ANSWER = 'no'\n" + block, "lib_refusal", "exec"), namespace)
    refusal = namespace["lib_refusal"]
    assert refusal("lib", "run_suite", "pie-js", None, "node22:e2e-desktop") == "no" and refusal("lib", "run_suite", "pie-js", None, "unit") is None
    assert refusal("lib", "run_suite", "kontrl", {"pie-js"}, "unit") == "no" and refusal("app", "run_suite", "x", None, "e2e") is None
    profiles = json.load(open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "etc-openhands", "worker-tool-profiles.json"), encoding="utf-8"))
    for name, profile in profiles["profiles"].items():
        assert {"run_suite", "list_suites"} <= set(profile["serverkit"]), name
