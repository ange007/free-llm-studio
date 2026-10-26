"""docs/research/2026-10-14-role-contracts.md, proposals 2 and 5.

P2: only the LAST stage of a split carries the whole-task check; every earlier stage is measured by a check that stage alone can turn
green (kontrl-e2e-61: four stages each fixing one Playwright spec, all measured by one test that needs all six green).
P5: a whole-suite acceptance ("`e2e kontrl` green", "61 passed / 18 skipped") is a measurement with a command the rig can run, and a
base that already satisfies it closes the task without a room (vicus-e2e-60: 80 review rounds, the base measured 62 / 18).
"""
import importlib
import json

import conftest
import test_check_measurable_before_dispatch as base_tests
from test_scout import _model, _repo
from test_task_split import PROJECT, _stage

APP = "kontrl"
WHOLE = "e2e kontrl"


def _m(name):
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    return importlib.import_module(name)


# ------------------------------------------------------------------------------------------------ P5: forms and detection

def test_whole_suite_forms_are_runnable_through_the_rigs_own_runners():
    plan = _m("rigcore.common.checkplan").plan_check
    assert plan("e2e kontrl")[0] == [{"tool": "run_e2e", "args": {}, "text": "e2e kontrl"}]
    assert plan("sk-run e2e kontrl a.spec.ts")[0][0]["args"] == {"spec": "a.spec.ts"}
    assert plan("sk-run tests kontrl")[0][0]["tool"] == "run_tests"
    # `proj-test <project> <suite>`: a suite of the project's toolchain packs (s6: node22's are sk-run's own verbs behind run_suite)
    assert plan("proj-test kontrl e2e-desktop")[0][0] == {"tool": "run_suite", "args": {"suite": "e2e-desktop"}, "text": "proj-test kontrl e2e-desktop"}
    assert plan("proj-test kontrl unit")[0][0]["args"] == {"suite": "unit"} and plan("proj-test kontrl tests")[0][0]["args"] == {"suite": "tests"}
    for bad in ("e2e", "e2e kontrl ../x", "proj-test kontrl rm-rf", "proj-test kontrl e2e-mobile", "sk-run deploy kontrl", "tests kontrl && rm x"):
        assert not plan(bad)[0], bad


def test_suite_green_no_failures_and_counts_are_measurements_a_behaviour_is_not():
    m = _m("rigcore.common.measurement")
    for text in ("`e2e kontrl` green", "the whole suite passes", "no failures in the e2e run", "61 passed / 18 skipped"):
        assert m.is_measurement(text), text
    assert m.expected("`e2e kontrl` green") == {"failed": 0} and m.result_line("`e2e kontrl` green") == "0 failed"
    assert m.is_measurement("anything", "measurement") and not m.is_measurement("an unknown URL answers 404")
    assert m.command_of("run `e2e kontrl` and read it") == "e2e kontrl"


def test_holds_reads_passed_as_a_floor_and_everything_else_exactly():
    holds = _m("rigcore.common.measurement").holds
    want = "61 passed, 18 skipped"
    run = {"reported": True, "passed": 62, "skipped": 18}
    assert holds(want, run) and holds(want, dict(run, passed=61))
    assert not holds(want, dict(run, passed=60))                      # fewer than asked
    assert not holds(want, dict(run, skipped=19)) and not holds(want, dict(run, skipped=17))   # a test turned off, or another suite
    assert not holds(want, dict(run, failed=1))                       # a red suite never holds
    assert not holds(want, {"passed": 62, "skipped": 18})             # a run that reported nothing proves nothing
    assert not holds("exactly " + want, run) and holds("exactly " + want, dict(run, passed=61))
    assert holds("0 failed", {"reported": True, "passed": 5}) and not holds("0 failed", {"reported": True, "failed": 2})


# ------------------------------------------------------------------------------------------------ P5: the replays

def _text(accept, check_result=""):
    return ("---\nid: %s\nproject: %s\nseverity: major\nfiles:\ncheck: %s\ncheck_expect: runs\n%sacceptance: \"%s\"\n---\n\n# t\n"
            % ("t-1", APP, WHOLE, ("check_result: %s\n" % check_result) if check_result else "", accept))


def _verdict(tmp_path, answer, text):
    _measure, onbase, _plan = base_tests._mods()
    root = base_tests._repo(tmp_path, APP, ["a.txt"], base_tests._application)
    return base_tests._verdict(onbase, base_tests._Sk(answer), APP, root, text, {})[:2]


PW_62 = {"exit_code": 0, "output": "Running 80 tests using 4 workers\n  18 skipped\n  62 passed (11.4m)"}
PW_GREEN = {"exit_code": 0, "output": "Running 6 tests using 2 workers\n  6 passed (3.1m)"}
PW_RED = {"exit_code": 1, "output": "Running 6 tests using 2 workers\n  2 failed\n  4 passed (3.1m)"}


def test_replay_vicus_e2e_60_the_base_measures_62_18_against_61_18_and_the_task_closes(tmp_path):
    scout = _m("rigcore.scout")
    accept = "the e2e suite measures 61 passed / 18 skipped"
    text = "---\nacceptance: \"%s\"\n---\nRun `e2e kontrl`.\n" % accept
    stage0 = scout.make_stage0(str(tmp_path), APP, "vicus-e2e-60", {"files": [], "new_files": []}, text)
    assert not stage0.get("refused") and stage0["kind"] == "measure" and stage0["check"] == WHOLE and not stage0["new_files"]
    assert stage0["check_result"] == "61 passed, 18 skipped"
    code, why = _verdict(tmp_path, PW_62, _text(accept, stage0["check_result"]))
    assert code == "check_holds_on_base" and "62 passed" in why
    # a base that skips more, or is red, still needs the work
    skipped = {"exit_code": 0, "output": "  19 skipped\n  62 passed (11.4m)"}
    assert _verdict(tmp_path / "a", skipped, _text(accept, "61 passed, 18 skipped"))[0] == ""
    assert _verdict(tmp_path / "b", PW_RED, _text(accept, "61 passed, 18 skipped"))[0] == ""


def test_replay_kontrl_e2e_61_a_green_e2e_suite_on_the_base_closes_the_task_a_red_one_does_not(tmp_path):
    scout = _m("rigcore.scout")
    accept = "`e2e kontrl` green"
    text = "---\nacceptance: \"%s\"\n---\nRun `e2e kontrl`. Six specs under tests/e2e.\n" % accept
    stage0 = scout.make_stage0(str(tmp_path), APP, "kontrl-e2e-61", {"files": [], "new_files": []}, text)
    assert not stage0.get("refused") and stage0["kind"] == "measure" and stage0["check"] == WHOLE
    assert stage0["check_result"] == "0 failed"
    code, why = _verdict(tmp_path, PW_GREEN, _text(accept, "0 failed"))
    assert code == "check_holds_on_base" and "6 passed" in why
    assert _verdict(tmp_path / "r", PW_RED, _text(accept, "0 failed"))[0] == ""


def test_a_measurement_kind_without_a_count_still_gets_a_measuring_stage_0(tmp_path):
    scout = _m("rigcore.scout")
    text = "---\nkind: measurement\nacceptance: \"the dashboard is fast enough\"\n---\nRun `e2e kontrl`.\n"
    stage0 = scout.make_stage0(str(tmp_path), APP, "t-1", {"files": [], "new_files": []}, text)
    assert stage0["kind"] == "measure" and not stage0.get("refused")


# ------------------------------------------------------------------------------------------------ P2: one check per stage

def _kontrl_repo(tmp_path):
    root = _repo(tmp_path, {"small-1": "---\nid: small-1\nproject: %s\nseverity: major\nfiles: tests/e2e/a.spec.ts\n"
                                       "acceptance: \"e2e green\"\n---\n\n# small-1\n" % APP})
    for name in "abc":
        (root / "tests" / "e2e").mkdir(parents=True, exist_ok=True)
        (root / "tests" / "e2e" / (name + ".spec.ts")).write_text("x\n", encoding="utf-8")
    return root


def _zero():
    return {"slug": "measure-it", "title": "m", "files": [], "new_files": [], "check": WHOLE, "check_expect": "runs",
            "check_result": "0 failed", "acceptance": "it runs", "steps": ["run it"], "kind": "measure"}


def _stages(first, second, third):
    # kontrl-e2e-61's shape: each stage fixes one existing spec that fails on the base, so it says `check_expect: red` (a stage measured by an
    # existing test that is not red there would pass before any work: `split.validate_plan`, 2026-10-26)
    return {"stages": [dict(_stage(slug, ["tests/e2e/%s.spec.ts" % slug[0]], [], check), check_expect="red")
                       for slug, check in (("a-spec", first), ("b-spec", second), ("c-spec", third))]}


def test_the_validator_refuses_an_earlier_stage_that_reuses_the_whole_task_check():
    sp = _m("rigcore.split")
    own = "npx playwright test tests/e2e/b.spec.ts"
    always = lambda p: True                                                                        # noqa: E731
    bad = sp.validate_plan(_stages(WHOLE, own, WHOLE), APP, [], always, always, whole=WHOLE)
    assert len(bad) == 1 and bad[0].startswith("stage 1:") and "only the LAST stage" in bad[0]
    assert sp.validate_plan(_stages("npx playwright test tests/e2e/a.spec.ts", own, WHOLE), APP, [], always, always, whole=WHOLE) == []
    assert sp.validate_plan(_stages(WHOLE, own, WHOLE), APP, [], always, always) == []             # no whole check named: nothing to refuse


def test_a_stage_reusing_the_stage_0_test_is_refused_unless_it_is_the_last():
    sp = _m("rigcore.split")
    always = lambda p: True                                                                        # noqa: E731
    reuse = "npx vitest run src/__tests__/zero.spec.ts"
    plan = {"stages": [_stage("a-one", ["src/a.ts"], [], reuse), _stage("b-two", ["src/b.ts"], [], reuse)]}
    got = sp.validate_plan(plan, PROJECT, [], always, always, known_specs=("src/__tests__/zero.spec.ts",))
    assert len(got) == 1 and got[0].startswith("stage 1:") and "only the LAST stage" in got[0]


def test_the_splitter_derives_each_stage_check_from_its_own_spec_before_asking_again(tmp_path):
    root = _kontrl_repo(tmp_path)
    sp = _m("rigcore.split")
    model = _model(_stages(WHOLE, WHOLE, WHOLE))                       # the model keeps reusing it
    got = sp.run_split(str(root), APP, "small-1", model, str(tmp_path / "projects"), force=True, min_stages=1,
                       first_stage=_zero(), date="2026-10-14")
    assert got["status"] == "split", got.get("why")
    assert len(model.calls) == 1, "a rule mends it: the model is not asked again"
    assert "whole task's check" in sp.SYSTEM and "LAST stage" in sp.SYSTEM
    checks = {sid: text.split("check: ")[1].splitlines()[0] for sid, text in got["files"].items() if "-s" in sid}
    assert checks["docs/TASKS/small-1-s1-a-spec.md"] == "npx playwright test tests/e2e/a.spec.ts"
    assert checks["docs/TASKS/small-1-s2-b-spec.md"] == "npx playwright test tests/e2e/b.spec.ts"
    assert checks["docs/TASKS/small-1-s3-c-spec.md"] == WHOLE, "only the last stage carries the whole-task check"
    assert checks["docs/TASKS/small-1-s0-measure-it.md"] == WHOLE


def test_a_stage_with_no_spec_to_derive_a_check_from_is_left_to_a_person(tmp_path):
    root = _kontrl_repo(tmp_path)
    (root / "docs" / "notes.md").write_text("n\n", encoding="utf-8")
    sp = _m("rigcore.split")
    plan = _stages(WHOLE, "npx playwright test tests/e2e/b.spec.ts", WHOLE)
    plan["stages"][0] = _stage("docs-only", ["docs/notes.md"], [], WHOLE)
    got = sp.run_split(str(root), APP, "small-1", _model(plan), str(tmp_path / "projects"), force=True, min_stages=1,
                       first_stage=_zero(), date="2026-10-14")
    assert got["status"] == "person" and "stage 1" in got["why"] and "whole task's check" in got["why"]
    assert sp.own_check({"files": ["tests/Feature/XTest.php"]}, APP) == "php artisan test tests/Feature/XTest.php"
    assert sp.own_check({"files": ["src/x.test.ts"]}, "libs/foundation") == "npx vitest run src/x.test.ts"
