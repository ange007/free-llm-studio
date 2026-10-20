"""rig-dispatch-2026-10-13-a-stage-0-check-tests-something-the-task-is-not-about.

A task whose acceptance is a measurement (vicus-e2e-60: "the e2e suite measures 61 passed / 18 skipped") gets a stage 0 whose
check is the measuring command with its expected result - never an invented red test; a stage 0 that names nothing of the
acceptance is refused; and a measurement that already holds on the base closes the task instead of dispatching it.
"""
import importlib
import subprocess

import conftest
import test_check_measurable_before_dispatch as base_tests
from test_scout import PROJECT, _front, _git, _model, _plan, _repo

ACCEPT = "the e2e suite measures 61 passed / 18 skipped"
MEASURED = ("---\nid: meas-1\nproject: %s\nsource: analysis\nseverity: major\nfiles: src/a.ts\nacceptance: \"%s\"\n"
            "generated_by: test\nproposed_on: 2026-10-13\n---\n\n# meas-1\n\nMeasure with `npm test` on the base.\n" % (PROJECT, ACCEPT))
NO_COMMAND = MEASURED.replace("`npm test`", "the e2e command")


def _m():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    return importlib.import_module("rigcore.common.measurement")


def test_counts_and_timings_are_measurements_a_behaviour_is_not():
    m = _m()
    assert m.expected(ACCEPT) == {"passed": 61, "skipped": 18} and m.result_line(ACCEPT) == "61 passed, 18 skipped"
    assert m.is_measurement(ACCEPT) and m.is_measurement("the build finishes in 40 s")
    assert not m.is_measurement("an unknown URL answers 404")
    assert m.command_of("see `src/a.ts`, run `npm test`") == "npm test" and m.command_of("run e2e vicus") == ""
    assert m.holds("61 passed, 18 skipped", {"passed": 61, "skipped": 18, "reported": True})
    assert not m.holds("61 passed, 18 skipped", {"passed": 60, "skipped": 18, "reported": True}) and not m.holds("", {"passed": 1})


def test_the_validator_refuses_a_test_for_a_measurement_and_a_check_naming_nothing_of_the_acceptance():
    m = _m()
    test_stage = {"check": "npx vitest run src/__tests__/x.spec.ts", "spec": "src/__tests__/x.spec.ts",
                  "new_files": ["src/__tests__/x.spec.ts"], "files": []}
    assert "not a new test file" in m.stage0_problems(test_stage, ACCEPT, "npm test", "meas-1")[0]
    assert "names no command" in m.stage0_problems(test_stage, ACCEPT, "", "meas-1")[0]
    assert m.stage0_problems({"check": "npm test", "files": [], "new_files": []}, ACCEPT, "npm test", "meas-1") == []
    behaviour = "an unknown URL answers 404"
    assert "names nothing from the acceptance" in m.stage0_problems(test_stage, behaviour, "", "vicus-e2e-60")[0]
    named = dict(test_stage, spec="src/__tests__/unknown-url.spec.ts", check="npx vitest run src/__tests__/unknown-url.spec.ts")
    assert m.stage0_problems(named, behaviour, "", "other-task") == []


def test_a_measurement_acceptance_yields_a_command_check_not_a_test_file(tmp_path):
    root = _repo(tmp_path, {"meas-1": MEASURED})
    (root / "package.json").unlink()
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "no runner")
    scout = importlib.import_module("rigcore.scout")
    res = scout.run_scout(str(root), PROJECT, "meas-1", _model(_plan(["src/a.ts"], [], check="")), str(tmp_path / "projects"),
                          date="2026-10-13")
    stage0 = res["stage0"]
    assert res["route"] == "large" and stage0["kind"] == "measure" and stage0["check"] == "npm test"
    assert stage0["check_result"] == "61 passed, 18 skipped" and stage0["new_files"] == [] and not stage0["spec"]
    assert any("Do NOT write a new test file" in s for s in stage0["steps"])
    assert "invent a test" in scout.split_extra(res)
    split = importlib.import_module("rigcore.split")
    text = split.render_stage("meas-1", PROJECT, "major", 0, stage0, "", ["x"], "2026-10-13", stage0["note"])
    assert "check: npm test" in text and "check_result: 61 passed, 18 skipped" in text and "check_expect: measures" in text


def test_a_measurement_with_no_runnable_command_needs_a_person_not_an_invented_test(tmp_path):
    root = _repo(tmp_path, {"meas-1": NO_COMMAND})
    (root / "package.json").unlink()
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "no runner")
    scout = importlib.import_module("rigcore.scout")
    res = scout.run_scout(str(root), PROJECT, "meas-1", _model(_plan(["src/a.ts"], [], check="")), str(tmp_path / "projects"),
                          date="2026-10-13")
    assert res["route"] == "blocked" and "names no command" in res["plan"]["contradiction"] and not res.get("stage0")


class _Sk(base_tests._Sk):
    pass


def _holds(tmp_path, answer, cache=None):
    _measure, onbase, _plan_mod = base_tests._mods()
    root = base_tests._repo(tmp_path, base_tests.COMPONENT, ["a.txt"], base_tests._component)
    text = base_tests._task("npm test", [], "check_expect: runs\ncheck_result: 61 passed, 18 skipped\n")
    return base_tests._verdict(onbase, _Sk(answer), base_tests.COMPONENT, root, text, cache), root


def test_a_measurement_that_already_holds_on_the_base_is_closed_not_dispatched(tmp_path):
    out = {"exit_code": 0, "output": " Test Files  4 passed (4)\n      Tests  61 passed | 18 skipped (79)"}
    (code, why, _m_), _root = _holds(tmp_path, out, {})
    assert code == "check_holds_on_base" and "already holds on the base" in why and "61 passed" in why


def test_a_measurement_that_differs_on_the_base_is_dispatched(tmp_path):
    out = {"exit_code": 0, "output": " Test Files  4 passed (4)\n      Tests  60 passed | 18 skipped (78)"}
    assert _holds(tmp_path, out, {})[0] == ("", "", "creates")
    assert _holds(tmp_path / "x", None, {})[0] == ("", "", "creates")          # no answer from the runner holds nothing


def test_close_measured_moves_the_task_to_done_with_the_measured_line(tmp_path):
    root = _repo(tmp_path, {"meas-1": MEASURED})
    split = importlib.import_module("rigcore.split")
    sha, why = split.close_measured(str(root), str(tmp_path / "projects"), "meas-1", MEASURED, "Tests 61 passed | 18 skipped", "2026-10-13")
    assert sha and not why, why
    assert not (root / "docs" / "TASKS" / "meas-1.md").exists()
    done = (root / "docs" / "TASKS" / "done" / "meas-1.md").read_text(encoding="utf-8")
    assert "## Outcome (rig, 2026-10-13)" in done and "61 passed | 18 skipped" in done
    assert subprocess.run(["git", "-C", str(root), "status", "--porcelain"], capture_output=True, text=True).stdout.strip() == ""
