"""rig-gate-2026-10-04-a-check-is-measurable-before-dispatch-and-fail-to-pass-after, rules 1 and 2 (before dispatch).

`rigcore.common.measure` is the one answer to "can this check be measured" (kind, the sk-run verb, the runner in the
checkout) and "what must it do on the base" (existing / creates / regression); `rigcore.onbase` is what the dispatch
guard asks (rig-autodispatch, review-server). Component- and application-shaped fixtures throughout: a component is a
package with no compose stack (sk-run takes only npm/unit/... for it), an application is a Laravel stack.
The scratch-repo tests of the base RUN and of fail-to-pass are `tests/tier2/test_check_on_base_scratch_repo.py`.
"""
import importlib
import json
import os
import re
import subprocess

import pytest

import conftest

COMPONENT, APPLICATION = "components/pie-js", "kontrl"
VITEST_CHECK = "npx vitest run packages/core/src/__tests__/assets.test.ts && npm run typecheck"
PHP_CHECK = "php artisan test tests/Feature/Panel/TariffCheckoutContractTest.php"


def _mods():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    return (importlib.import_module("rigcore.common.measure"), importlib.import_module("rigcore.onbase"),
            importlib.import_module("rigcore.common.checkplan"))


def _src(*parts):
    return conftest.read_source(os.path.join(conftest.REPO_ROOT, *parts))


def _write(root, rel, text=""):
    path = os.path.join(str(root), *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _component(root, vitest=True, scripts=("test", "typecheck")):
    pkg = {"scripts": {name: "x" for name in scripts}, "devDependencies": {"vitest": "1"} if vitest else {}}
    _write(root, "package.json", json.dumps(pkg))


def _application(root):
    _write(root, "artisan", "#!/usr/bin/env php\n")
    _write(root, "composer.json", json.dumps({"require": {"laravel/framework": "11"},
                                              "require-dev": {"phpunit/phpunit": "11"}}))


# ---------------------------------------------------------------------------------------------- the contract is pinned

def test_the_verb_tables_are_the_ones_serverkit_and_sk_run_have():
    measure, _onbase, _plan = _mods()
    sent = {}
    for block in _src("devtools-stacks", "serverkit-mcp", "server.py").split("@mcp.tool()")[1:]:
        name, verb = re.match(r"\s*def (\w+)", block), re.search(r'_remote\("([\w-]+)"', block)
        if name and verb:
            sent[name.group(1)] = verb.group(1)
    assert {t: sent[t] for t in measure.TOOL_VERB} == measure.TOOL_VERB
    found = re.search(r"  case \"\$verb\" in\n    ([a-z0-9|-]+)\) : ;;\n    \*\) deny \"'\$app' is a component",
                      _src("devtools-stacks", "app-host-scripts", "sk-run"))
    assert found and set(found.group(1).split("|")) == set(measure.KIND_VERBS["component"])


# ---------------------------------------------------------------------------------------------- rule 1: measurable

@pytest.mark.parametrize("project,cmd,want", [
    (COMPONENT, VITEST_CHECK, None),
    (COMPONENT, "npm test", None),
    (APPLICATION, PHP_CHECK, None),
    (APPLICATION, "npx playwright test tests/e2e/a.spec.ts", None),
    (COMPONENT, PHP_CHECK, "verb_refused"),                       # a package has no artisan
    (COMPONENT, "npx playwright test e2e/a.spec.ts", None),            # a component with a Playwright config runs its desktop projects
    (COMPONENT, "npx playwright test e2e/panels-mobile.spec.ts", "no_runner"),   # a mobile spec is never run
    (COMPONENT, "npx playwright test --project=mobile e2e/a.spec.ts", "no_runner"),
    (APPLICATION, "make test", "no_runner"),
    (APPLICATION, "npm test | tee out", "no_runner"),
    (COMPONENT, "npm run test:e2e -- a.spec.ts", "no_runner"),
])
def test_unmeasurable_by_the_kind_and_the_line(project, cmd, want):
    measure, _onbase, _plan = _mods()
    got = measure.unmeasurable(cmd, project)
    assert (got[0] if got else None) == want, got
    assert not got or got[1]


def test_the_project_kind_is_the_one_sk_run_reports_never_a_name():
    measure, _onbase, _plan = _mods()
    assert measure.kind_of("components/anything") == measure.kind_of("libs/@x") == "component"
    assert measure.kind_of("kontrl") == measure.kind_of("a-new-app") == "application"


def test_the_runner_must_be_in_the_checkout(tmp_path):
    measure, _onbase, _plan = _mods()
    comp, app = tmp_path / "comp", tmp_path / "app"
    _component(comp, vitest=False, scripts=("test",))
    _application(app)
    facts = measure.runner_facts(str(comp))
    assert measure.unmeasurable(VITEST_CHECK, COMPONENT, facts)[0] == "runner_absent"          # no vitest
    assert "vitest" in measure.unmeasurable(VITEST_CHECK, COMPONENT, facts)[1]
    assert measure.unmeasurable("npm run typecheck", COMPONENT, facts)[0] == "runner_absent"    # no such script
    assert measure.unmeasurable("npm test", COMPONENT, facts) is None
    _component(comp, vitest=True)
    assert measure.unmeasurable(VITEST_CHECK, COMPONENT, measure.runner_facts(str(comp))) is None
    assert measure.unmeasurable(PHP_CHECK, APPLICATION, measure.runner_facts(str(app))) is None
    os.remove(str(app / "artisan"))
    assert measure.unmeasurable(PHP_CHECK, APPLICATION, measure.runner_facts(str(app)))[0] == "runner_absent"
    assert measure.runner_facts(str(tmp_path / "nowhere")) is None, "no checkout to read: nothing is asked of the runner"
    assert measure.unmeasurable(PHP_CHECK, APPLICATION, None) is None


def test_stage_0_builds_the_runner_so_it_is_not_asked_for_one(tmp_path):
    measure, _onbase, _plan = _mods()
    bare = tmp_path / "bare"
    bare.mkdir()
    facts = measure.runner_facts(str(bare))
    assert measure.unmeasurable("npx vitest run src/__tests__/a.spec.js", COMPONENT, facts)[0] == "runner_absent"
    assert measure.unmeasurable("npx vitest run src/__tests__/a.spec.js", COMPONENT, facts, expect="runs") is None


# ---------------------------------------------------------------------------------------------- rule 2: the class

def test_what_a_check_must_do_on_the_base_follows_where_its_test_stands():
    measure, _onbase, _plan = _mods()
    have = {"packages/core/src/__tests__/assets.test.ts", "tests/Feature/Panel/TariffCheckoutContractTest.php"}
    exists = lambda p: p in have                                                       # noqa: E731
    files = ["tests/Feature/Panel/TariffCheckoutContractTest.php", "app/X.php"]
    assert measure.base_class(VITEST_CHECK, [], exists) == "existing"
    assert measure.base_class("npx vitest run packages/core/src/__tests__/new.test.ts", [], exists) == "creates"
    assert measure.base_class(PHP_CHECK, files, exists) == "existing"                  # a class filter found by its file
    assert measure.base_class("php artisan test --filter=test_a_method", files, exists) == "unknown"
    assert measure.base_class("php artisan test tests/Feature/NewTest.php", ["tests/Feature/NewTest.php"], exists) == "creates"
    for bare in ("npm test", "npm run build", "npm run typecheck && npm test"):
        assert measure.base_class(bare, [], exists) == "regression", bare


# ---------------------------------------------------------------------------------------------- the dispatch guard

class _Sk:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, tool, args, timeout=1000):
        self.calls.append((tool, dict(args)))
        return self.answers.pop(0) if self.answers else None


RED_REPORTED = {"exit_code": 1, "output": " FAIL assets.test.ts\n Test Files  1 failed (1)\n      Tests  1 failed (1)"}
GREEN = {"exit_code": 0, "output": " Test Files  1 passed (1)\n      Tests  3 passed (3)"}
NO_FILES = {"exit_code": 1, "output": "No test files found, exiting with code 1"}


def _task(check, files, extra=""):
    return ("---\nid: s1\nproject: x\nseverity: major\nfiles: %s\ncheck: %s\n%sacceptance: \"it works\"\n---\n\n# s1\n"
            % (", ".join(files), check, extra))


def _repo(tmp_path, project, tracked, make):
    root = tmp_path / "projects" / project
    make(root)
    for rel in tracked:
        _write(root, rel, "x")
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
        subprocess.run(["git", "-c", "safe.directory=" + str(root), "-C", str(root)] + args, check=True,
                       capture_output=True)
    return str(root)


def _verdict(onbase, sk, project, root, text, cache=None, run=True):
    onbase._serverkit.sk_call = sk
    return onbase.dispatch_verdict(project, root, text, cache, run)


def test_a_check_that_cannot_be_measured_holds_the_task_and_runs_nothing(tmp_path):
    _measure, onbase, _plan = _mods()
    root = _repo(tmp_path, COMPONENT, [], lambda r: _component(r, vitest=False))
    sk = _Sk()
    code, why, mark = _verdict(onbase, sk, COMPONENT, root, _task(VITEST_CHECK, ["packages/core/src/__tests__/assets.test.ts"]))
    assert code == "check_runner_absent" and "its check cannot be measured (runner_absent)" in why and sk.calls == []
    code, why, _m = _verdict(onbase, sk, COMPONENT, root, _task(PHP_CHECK, ["tests/Feature/A.php"]))
    assert code == "check_verb_refused" and "(verb_refused)" in why
    code, why, _m = _verdict(onbase, sk, COMPONENT, root, _task("make test", []))
    assert code == "check_no_runner" and "(no_runner)" in why


def test_a_task_without_a_check_is_not_this_rules_business(tmp_path):
    _measure, onbase, _plan = _mods()
    sk = _Sk()
    assert _verdict(onbase, sk, COMPONENT, str(tmp_path), "---\nid: a\nacceptance: x\n---\n") == ("", "", "")
    assert sk.calls == []


def test_an_existing_test_that_is_green_on_base_holds_the_task(tmp_path):
    _measure, onbase, _plan = _mods()
    spec = "packages/core/src/__tests__/assets.test.ts"
    root = _repo(tmp_path, COMPONENT, [spec], _component)
    sk, cache = _Sk(GREEN, GREEN), {}
    text = _task("npx vitest run " + spec, [spec])
    code, why, _m = _verdict(onbase, sk, COMPONENT, root, text, cache)
    assert code == "check_green_on_base" and "green on the base before any work" in why
    assert [c[0] for c in sk.calls] == ["run_unit_spec"] and "worktree" not in sk.calls[0][1], "the canonical checkout IS the base"
    assert _verdict(onbase, sk, COMPONENT, root, text, cache)[0] == "check_green_on_base"
    assert len(sk.calls) == 1, "asked once per base commit and line"


def test_an_existing_test_that_is_red_with_a_report_passes_and_one_without_a_report_does_not(tmp_path):
    _measure, onbase, _plan = _mods()
    spec = "packages/core/src/__tests__/assets.test.ts"
    root = _repo(tmp_path, COMPONENT, [spec], _component)
    text = _task("npx vitest run " + spec, [spec])
    assert _verdict(onbase, _Sk(RED_REPORTED), COMPONENT, root, text, {}) == ("", "", "existing")
    code, why, _m = _verdict(onbase, _Sk(NO_FILES), COMPONENT, root, text, {})
    assert code == "check_base_unmeasured" and "proved nothing" in why


def test_a_run_that_cannot_be_made_holds_nothing(tmp_path):
    _measure, onbase, _plan = _mods()
    spec = "packages/core/src/__tests__/assets.test.ts"
    root = _repo(tmp_path, COMPONENT, [spec], _component)
    text = _task("npx vitest run " + spec, [spec])
    assert _verdict(onbase, _Sk(None), COMPONENT, root, text, {})[0] == ""                      # serverkit did not answer
    assert _verdict(onbase, _Sk(), COMPONENT, root, text, None, run=False) == ("", "", "existing")   # a dry run asks no run


def test_a_check_that_creates_its_own_test_passes_and_a_bare_suite_is_marked_regression_only(tmp_path):
    _measure, onbase, _plan = _mods()
    root = _repo(tmp_path, COMPONENT, ["packages/core/src/a.ts"], _component)
    sk = _Sk()
    new = "packages/core/src/__tests__/new.test.ts"
    assert _verdict(onbase, sk, COMPONENT, root, _task("npx vitest run " + new, [new])) == ("", "", "creates")
    assert _verdict(onbase, sk, COMPONENT, root, _task("npm test", ["packages/core/src/a.ts"])) == ("", "", "regression")
    assert _verdict(onbase, sk, COMPONENT, root, _task("npm run typecheck", [])) == ("", "", "regression")
    assert len(sk.calls) == 2, \
        "the creating check needs no base run; each bare suite is run once on the base (red there holds it: tests/test_owner_turn_not_another_room.py)"


def test_stage_0_is_not_held_for_a_runner_it_is_about_to_make(tmp_path):
    _measure, onbase, _plan = _mods()
    root = _repo(tmp_path, "components/poster-gen", ["README.md"], lambda r: _write(r, "x.txt"))
    text = _task("npx vitest run src/__tests__/a.spec.js", ["package.json", "src/__tests__/a.spec.js"], "check_expect: runs\n")
    assert _verdict(onbase, _Sk(), COMPONENT, root, text) == ("", "", "creates")


def test_an_application_check_is_judged_by_the_same_function(tmp_path):
    _measure, onbase, _plan = _mods()
    spec = "tests/Feature/Panel/TariffCheckoutContractTest.php"
    root = _repo(tmp_path, "kontrl", [spec], _application)
    code, _why, _m = _verdict(onbase, _Sk(GREEN), APPLICATION, root, _task(PHP_CHECK, [spec]), {})
    assert code == "check_green_on_base"
    sk = _Sk(RED_REPORTED)
    assert _verdict(onbase, sk, APPLICATION, root, _task(PHP_CHECK, [spec]), {})[2] == "existing"
    assert sk.calls[0][0] == "run_tests" and sk.calls[0][1]["app"] == "kontrl"


# ---------------------------------------------------------------------------------------------- wiring



def test_rig_autodispatch_holds_an_unmeasurable_task_and_the_panel_says_why_in_ukrainian(autodispatch, tmp_path):
    ad = autodispatch
    spec = "packages/core/src/__tests__/assets.test.ts"
    root = _repo(tmp_path, COMPONENT, [spec], lambda r: _component(r, vitest=False))
    ad.PROJECTS_ROOT = str(tmp_path / "projects")
    _write(root, "docs/TASKS/s1.md", _task(VITEST_CHECK, [spec]))
    row = {"id": "s1", "boxes": 0, "todo": 0, "words": 50, "severity": "major", "room": None, "age": 1}
    ok, why, category = ad.judge_task(COMPONENT, row, {}, {}, {})
    assert ok is False and category == "other" and "(runner_absent)" in why
    assert ad.hold_code(why) == "check_runner_absent"
    holds = importlib.import_module("rigcore.panel.holds")
    line = holds.line("check_runner_absent", why)
    assert line and "не можна виміряти" in line and "кімнату не відкрито" in line
    for code in ("check_no_runner", "check_verb_refused", "check_green_on_base", "check_base_unmeasured"):
        assert holds.line(code, "x"), code


def test_rig_autodispatch_passes_a_measurable_task_and_marks_a_bare_suite(autodispatch, tmp_path):
    ad = autodispatch
    root = _repo(tmp_path, COMPONENT, ["packages/core/src/a.ts"], _component)
    ad.PROJECTS_ROOT = str(tmp_path / "projects")
    _write(root, "docs/TASKS/s1.md", _task("npm test", ["packages/core/src/a.ts"]))
    row = {"id": "s1", "boxes": 0, "todo": 0, "words": 50, "severity": "major", "room": None, "age": 1}
    assert ad.judge_task(COMPONENT, row, {}, {}, {}) == (True, "", "")
    assert row["_check_mark"] == "regression"
    holds = importlib.import_module("rigcore.panel.holds")
    now = importlib.import_module("rigcore.panel.now")
    queue = now.dispatch_queue({"pool": {"eligible": 1}, "eligible": [{"project": COMPONENT, "task": "s1", "check_base": "regression"}]})
    assert queue["ready"][0]["note"] == holds.CHECK_BASE_NOTE["regression"] and "регресія" in queue["ready"][0]["note"]


def test_the_picked_task_is_held_when_its_test_is_green_on_base_and_the_next_one_goes(autodispatch, tmp_path):
    ad = autodispatch
    spec = "packages/core/src/__tests__/assets.test.ts"
    root = _repo(tmp_path, COMPONENT, [spec], _component)
    ad.PROJECTS_ROOT = str(tmp_path / "projects")
    _write(root, "docs/TASKS/s1.md", _task("npx vitest run " + spec, [spec]))
    _write(root, "docs/TASKS/s2.md", _task("npm test", ["packages/core/src/a.ts"]))
    ad.SPLIT_MODE = "off"
    ad.rig_onbase._serverkit.sk_call = _Sk(GREEN)
    ad._LAST.clear()
    ad._LAST.update(pool={"eligible": 2, "other": 0}, eligible=[{"project": COMPONENT, "task": "s1"}, {"project": COMPONENT, "task": "s2"}], held=[])
    first = (0, COMPONENT, {"id": "s1"})
    second = (1, COMPONENT, {"id": "s2"})
    state = {}
    assert ad.pick_after_split([first, second], state, True) == second
    held = ad._LAST["held"]
    assert held and held[0]["code"] == "check_green_on_base" and held[0]["tasks"] == ["s1"]
    assert [e["task"] for e in ad._LAST["eligible"]] == ["s2"] and ad._LAST["pool"]["eligible"] == 1
    assert state["check_base"], "the base answer is kept for this base commit"
    ad.rig_onbase._serverkit.sk_call = _Sk()
    assert ad.pick_after_split([first, second], state, True) == second, "the cache holds it again without a run"


def test_review_server_dispatch_refuses_a_check_it_cannot_measure_before_any_room(review_server, tmp_path, monkeypatch):
    rs = review_server
    import rigcore.panel.dispatching as D
    root = tmp_path / "projects" / "components" / "pie-js"
    _component(root, vitest=False)
    _write(root, "docs/TASKS/s1.md", _task(VITEST_CHECK, ["packages/core/src/__tests__/assets.test.ts"]))
    rs.lane_pause = lambda: None
    rs.dash_tasks = lambda: {COMPONENT: {"open": [{"id": "s1", "boxes": 0, "todo": 0}]}}
    # The base pin gate's store read (the settings store these tests never create reads UNREADABLE - a refusal):
    # confirmed unpinned, the legacy base resolution these tests have always meant.
    monkeypatch.setattr(D._basepinstore, "read_pin", lambda project: (D._basepinstore.UNPINNED, {"project": project, "revision": 0}))
    answer, status = rs.dispatch_task("s1", COMPONENT)
    assert status == 409 and answer["hold"] == "check_runner_absent" and "(runner_absent)" in answer["error"]
    _component(root, vitest=True)                                       # now it can be measured: the refusal is gone
    rs.dispatch_project_guard = lambda *a, **k: {"ok": False, "error": "the next guard answered"}
    answer, _status = rs.dispatch_task("s1", COMPONENT)
    assert answer.get("hold") is None and answer["error"] == "the next guard answered", "it goes on to the guards that follow"


def test_review_server_refuses_a_dispatch_it_cannot_measure_and_the_gate_asks_the_same_function():
    server = _src("devtools-stacks", "host-scripts", "review-server")
    assert "_onbase.dispatch_verdict(" in server and 'refused_by("check", check_why, hold=check_code)' in server
    check = _src("devtools-stacks", "rig-core", "rigcore", "gate", "check.py")
    assert "_measure.unmeasurable(" in check
    for name in ("scout.py", "split.py"):
        assert "_measure.unmeasurable(" in _src("devtools-stacks", "rig-core", "rigcore", name)
    assert "plausible" not in _src("devtools-stacks", "rig-core", "rigcore", "common", "checkplan.py"), "replaced, so deleted"
