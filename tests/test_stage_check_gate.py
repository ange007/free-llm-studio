"""rig-bridge-2026-10-03-a-stage-is-done-when-its-check-passes: a task or stage file's `check:` is run by the gate.

A `check:` is one front-matter command (`&&` between steps). The gate runs it in the room's own tree on every new
head (`check_gate_run`), records `check_green`/`check_head`/`check_line`/`check_state` on the goal record, the card
shows it, and `merge_allowed` refuses while a declared check is not green on the CURRENT head. A task without
`check:` behaves exactly as before. A check that cannot run is `unmeasured` with the reason and is never green.

The two task files below are copies of the stage files committed on 2026-10-03 (pie-js-24-s15-s1 on `future`,
vicus-prod-47-s1 on master). Everything is stubbed at the module boundary: no sk-run, no canvas, no network.
"""
import importlib
import os
import re

import pytest

import conftest
import skrun_src

PIE_STAGE = """---
id: pie-js-24-s15-s1-asset-table
project: components/pie-js
source: analysis
severity: major
depends_on: pie-js-24-s11-stickers-become-objects
parent: pie-js-24-s15-add-image-object
files: packages/core/src/document.ts, packages/core/src/types.ts, packages/core/src/__tests__/assets.test.ts
check: npx vitest run packages/core/src/__tests__/assets.test.ts && npm run typecheck
acceptance: "PieDocument has an asset table"
generated_by: split
---

# s15 stage 1 - the document asset table
"""

VICUS_STAGE = """---
id: vicus-prod-47-s1-manual-checkout-carries-hours
project: vicus
source: analysis
severity: major
parent: vicus-prod-47-no-checkout
files: config/billing.php, app/Http/Controllers/Api/Panel/TariffOrdersController.php, tests/Feature/Panel/TariffCheckoutContractTest.php
check: php artisan test tests/Feature/Panel/TariffCheckoutContractTest.php
acceptance: "manual checkout carries approval_hours"
generated_by: split
---

# prod-47 stage 1
"""

PLAIN_TASK = """---
id: plain-1
project: vicus
source: analysis
severity: minor
acceptance: "it works"
generated_by: test
---

# plain
"""


def _plan():
    # only ever called by a test that holds no bridge: a host script may have left an installed rigcore in sys.modules
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    return importlib.import_module("rigcore.common.checkplan")


# ------------------------------------------------------------------------------------------ the command

def test_the_real_stage_files_declare_their_check():
    plan = _plan()
    assert plan.field(PIE_STAGE, "check") == (
        "npx vitest run packages/core/src/__tests__/assets.test.ts && npm run typecheck")
    assert plan.field(VICUS_STAGE, "check") == "php artisan test tests/Feature/Panel/TariffCheckoutContractTest.php"
    assert plan.field(PLAIN_TASK, "check") == ""
    assert plan.file_list(plan.field(PIE_STAGE, "files"))[-1] == "packages/core/src/__tests__/assets.test.ts"


def test_a_quoted_check_is_unquoted():
    assert _plan().field('---\ncheck: "npm test"\n---\n', "check") == "npm test"


def test_plan_check_maps_the_real_checks_to_serverkit_calls():
    plan = _plan()
    steps, why = plan.plan_check(
        "npx vitest run packages/core/src/__tests__/assets.test.ts && npm run typecheck")
    assert why == ""
    assert [(s["tool"], s["args"]) for s in steps] == [
        ("run_unit_spec", {"spec": "packages/core/src/__tests__/assets.test.ts"}),
        ("run_npm_script", {"script": "typecheck"})]
    steps, why = plan.plan_check("php artisan test tests/Feature/Panel/TariffCheckoutContractTest.php")
    assert (steps[0]["tool"], steps[0]["args"]) == ("run_tests", {"filter": "TariffCheckoutContractTest"})
    steps, _ = plan.plan_check("php artisan test --filter=test_manual_mode")
    assert steps[0]["args"] == {"filter": "test_manual_mode"}
    steps, _ = plan.plan_check("npm test")
    assert (steps[0]["tool"], steps[0]["args"]) == ("run_npm_script", {"script": "test"})


@pytest.mark.parametrize("cmd", [
    "",                                         # nothing
    "npm test | tee out.txt",                   # a pipe
    "npm test; rm -rf /",                       # a second command
    "npm test || true",                         # a check that cannot fail
    "echo $(whoami)",                           # a substitution
    "make test",                                # no runner for it
    "npm run deploy",                           # a script the runner does not allow
    "npm run lint:fix",                         # writes into the tree
    "npx vitest run",                           # no spec named
    "npx vitest run ../../etc/passwd",          # outside the project
    "npx vitest run --coverage a.test.ts",      # flags are not passed on
    "php artisan test --parallel",              # unknown flag
    "cd packages && npm test",                  # a directory change
])
def test_a_command_the_runner_cannot_run_has_no_steps_and_says_why(cmd):
    steps, why = _plan().plan_check(cmd)
    assert steps == [] and why


# ------------------------------------------------------------------------------------------ the gate run

class _Sk:
    """A scripted serverkit: `answers` is a list of results handed out in order; every call is recorded."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, tool, args, timeout=1000):
        self.calls.append((tool, dict(args)))
        if not self.answers:
            raise AssertionError("unexpected serverkit call %s %s" % (tool, args))
        return self.answers.pop(0)


OK = {"exit_code": 0, "output": "Tests 3 passed"}
RED = {"exit_code": 1, "output": "FAIL packages/core/src/__tests__/assets.test.ts\n x unknown id reads undefined"}


def _room(bridge, cid, task_text, project="components/pie-js", task="pie-js-24-s15-s1-asset-table", head="h1",
          worktree=True, **extra):
    m = bridge.module
    row = {"objective": "x", "projects": [project], "branch": "task/" + task, "task": task}
    if worktree:
        row["worktree"] = "/workspace/.worktrees/" + cid
    row.update(extra)
    m.save_goal(cid, row)
    state = {"head": head}
    m.branch_head = lambda c, p: state["head"]
    m.room_tree_retired = lambda c, r=None: ""
    m.oh_post = lambda path, body: {"stdout": task_text}
    return state


def test_a_task_without_check_is_not_measured_and_nothing_is_written(bridge):
    m = bridge.module
    _room(bridge, "nochk-1", PLAIN_TASK, project="vicus", task="plain-1")
    sk = _Sk()
    m.sk_call = sk
    assert m.check_gate_run("nochk-1") == (None, "")
    assert sk.calls == []
    row = m.recall_goal("nochk-1")
    assert not any(k in row for k in ("check_cmd", "check_state", "check_green", "check_head", "check_line"))
    assert m.check_gate("nochk-1", row) == (True, "")


@pytest.mark.parametrize("answer,state,exit_code,tested", [
    ({"exit_code": 0, "output": "Tests 3 passed", "tested_head": "a" * 40}, "green", 0, "a" * 40),
    ({"exit_code": 1, "output": "Tests 1 failed", "tested_head": "a" * 40}, "red", 1, "a" * 40),
    ({"exit_code": 127, "output": "sh: 1: vitest: not found", "tested_head": "a" * 40}, "unmeasured", 127, "a" * 40),
    ({"exit_code": None, "output": "DENIED: unknown app"}, "unmeasured", None, ""),
    ({"exit_code": 0, "output": "Tests 3 passed", "tested_head": "b" * 40}, "unmeasured", 0, "b" * 40),
    ({"exit_code": 0, "output": "Tests 3 passed"}, "unmeasured", 0, ""),
])
def test_declared_check_retains_runner_exit_and_exact_tested_head(bridge, answer, state, exit_code, tested):
    m = bridge.module
    cid, head = "evidence-1", "a" * 40
    command = "npx vitest run tests/example.test.ts"
    task = "---\ncheck: %s\n---\n" % command
    _room(bridge, cid, task, head=head)
    m.sk_call = _Sk(answer)

    green, _ = m.check_gate_run(cid)
    row = m.recall_goal(cid)
    assert row.get("check_evidence") == {
        "command": command, "requested_head": head, "verdict": state,
        "steps": [{"command": command, "tested_head": tested, "exit": exit_code, "verdict": state}],
    }
    if tested != "b" * 40 and exit_code == 0 and not tested:
        assert green is True  # legacy runner remains usable by the existing merge gate
    else:
        assert green is {"green": True, "red": False, "unmeasured": None}[state]


def test_a_green_check_is_recorded_on_the_goal_record_with_its_head(bridge):
    m = bridge.module
    _room(bridge, "green-1", PIE_STAGE)
    sk = _Sk(OK, OK)
    m.sk_call = sk
    green, line = m.check_gate_run("green-1")
    assert green is True
    # one ServerKit call per step, in the room's own tree (key = first 8 of the cid), app = the package leaf
    assert [c[0] for c in sk.calls] == ["run_unit_spec", "run_npm_script"]
    assert sk.calls[0][1]["app"] == "pie-js" and sk.calls[0][1]["worktree"] == "green-1"[:8]
    assert sk.calls[0][1]["spec"] == "packages/core/src/__tests__/assets.test.ts"
    assert sk.calls[1][1]["script"] == "typecheck"
    row = m.recall_goal("green-1")
    assert row["check_green"] is True and row["check_head"] == "h1" and row["check_state"] == "green"
    assert row["check_line"] and row["check_cmd"].startswith("npx vitest run")
    assert row["check_history"][-1]["green"] is True


def test_a_red_check_stops_at_the_first_red_step_and_keeps_its_output(bridge):
    m = bridge.module
    _room(bridge, "red-1", PIE_STAGE)
    sk = _Sk(RED)                                 # a second call would raise: the shell stops at the first failure
    m.sk_call = sk
    green, line = m.check_gate_run("red-1")
    assert green is False and "код 1" in line
    row = m.recall_goal("red-1")
    assert row["check_green"] is False and row["check_state"] == "red"
    assert "FAIL packages/core" in row["check_excerpt"]
    assert "FAIL packages/core" in m.check_fix_note(row)


def test_the_check_is_measured_once_per_head(bridge):
    m = bridge.module
    state = _room(bridge, "head-1", VICUS_STAGE, project="vicus", task="vicus-prod-47-s1-manual-checkout-carries-hours")
    sk = _Sk(OK, RED)
    m.sk_call = sk
    assert m.check_gate_run("head-1")[0] is True
    assert m.check_gate_run("head-1")[0] is True
    assert len(sk.calls) == 1, "a branch that has not moved costs no second run"
    assert sk.calls[0] == ("run_tests", {"filter": "TariffCheckoutContractTest", "app": "vicus",
                                         "worktree": "head-1", "timeout": 1500})
    state["head"] = "h2"
    assert m.check_gate_run("head-1")[0] is False
    assert len(sk.calls) == 2
    row = m.recall_goal("head-1")
    assert row["check_head"] == "h2" and [h["green"] for h in row["check_history"]] == [True, False]


@pytest.mark.parametrize("name,task_text,room_args,answers,reason", [
    ("badcmd", PIE_STAGE.replace("npx vitest run packages/core/src/__tests__/assets.test.ts && npm run typecheck",
                                 "npm test | tee x"), {}, [], "не запускається"),
    ("notree", PIE_STAGE, {"worktree": False}, [], "дерева"),
    ("nosk", PIE_STAGE, {}, [None], "не відповів"),
    ("denied", PIE_STAGE, {}, [{"exit_code": 2, "output": "DENIED: npm script 'typecheck' not allowed"}], "відмовив"),
    ("noexit", PIE_STAGE, {}, [{"exit_code": None, "output": "hm"}], "коду виходу"),
    ("err", PIE_STAGE, {}, [{"error": "timed out after 960s", "output": ""}], "не запустився"),
])
def test_a_check_that_cannot_run_is_unmeasured_with_a_reason_and_never_green(bridge, name, task_text, room_args,
                                                                             answers, reason):
    m = bridge.module
    cid = "unm-" + name
    _room(bridge, cid, task_text, **room_args)
    # a stale green from an earlier head must not survive an unmeasured run
    row = m.recall_goal(cid)
    row.update({"check_green": True, "check_head": "old", "check_ran": "something else"})
    m.save_goal(cid, row)
    m.sk_call = _Sk(*answers)
    green, line = m.check_gate_run(cid)
    assert green is None and reason in line
    row = m.recall_goal(cid)
    assert row["check_state"] == "unmeasured" and "check_green" not in row
    ok, why = m.check_gate(cid, row)
    assert ok is False and "не виміряна" in why


# ------------------------------------------------------------------------------------------ merge_allowed

def _open_every_other_gate(m):
    m.room_outcome_blocks = lambda row, head=None: ""
    m.review_approval_stale = lambda cid, row: ""
    m.validate_gate = lambda cid, row: (True, "")
    m.branch_without_source_change = lambda *a, **k: (False, "")
    m.run_still_valid = lambda cid, row: (True, "")
    m.hygiene_gate = lambda cid, row: (True, "")
    m.owner_merge_overlap = lambda projects, branch: (True, "")


def _mergeable(bridge, cid, **extra):
    m = bridge.module
    _open_every_other_gate(m)
    row = {"objective": "x", "projects": ["vicus"], "branch": "task/x", "review_ok": True, "review_rounds": 1,
           "test_green": True, "test_scope": "повний", "test_line": "Tests: 9 passed"}
    row.update(extra)
    m.save_goal(cid, row)
    m.branch_head = lambda c, p: "h1"


def test_merge_is_unchanged_for_a_task_without_a_check(bridge):
    _mergeable(bridge, "mg-none")
    assert bridge.module.merge_allowed("mg-none")[0] is True


def test_a_declared_check_must_be_green_on_the_current_head_to_merge(bridge):
    m = bridge.module
    cmd = "npm test"
    _mergeable(bridge, "mg-chk", check_cmd=cmd)
    allowed, why = m.merge_allowed("mg-chk")
    assert allowed is False and "ще не запускалась" in why                      # declared, never run

    row = m.recall_goal("mg-chk")
    row.update({"check_state": "red", "check_green": False, "check_head": "h1", "check_line": "`npm test`: код 1"})
    m.save_goal("mg-chk", row)
    allowed, why = m.merge_allowed("mg-chk")
    assert allowed is False and "червона" in why

    row.update({"check_state": "green", "check_green": True, "check_head": "old"})
    m.save_goal("mg-chk", row)
    allowed, why = m.merge_allowed("mg-chk")
    assert allowed is False and "іншій голові" in why                           # green, but for another head

    row.update({"check_head": "h1"})
    m.save_goal("mg-chk", row)
    assert m.merge_allowed("mg-chk")[0] is True


def test_an_unmeasured_check_keeps_the_merge_shut_even_with_a_green_suite(bridge):
    m = bridge.module
    _mergeable(bridge, "mg-unm", check_cmd="npm test", check_state="unmeasured", check_line="sk-run відмовив: x")
    allowed, why = m.merge_allowed("mg-unm")
    assert allowed is False and "не виміряна" in why


def test_the_check_also_gates_a_docs_only_diff(bridge):
    """A declared check is not waived by `docs only`: the check is the definition of done."""
    m = bridge.module
    _mergeable(bridge, "mg-docs", check_cmd="npm test", test_green=None)
    m.diff_is_docs_only = lambda projects, branch: True
    allowed, why = m.merge_allowed("mg-docs")
    assert allowed is False and "перевірка" in why


# ------------------------------------------------------------------------------------------ stage 0: check_expect runs

STAGE0 = """---
id: poster-gen-01-s0-make-the-check
project: components/pie-js
source: analysis
severity: major
parent: poster-gen-01
files: package.json, vitest.config.js, src/__tests__/poster-gen-01.spec.js
check: npx vitest run src/__tests__/poster-gen-01.spec.js
check_expect: runs
acceptance: "the runner exists and the new test runs (red is expected)"
generated_by: split
---

# poster-gen-01 stage 0 - make the check
"""
RED_AND_REPORTED = {"exit_code": 1, "output": " FAIL src/__tests__/poster-gen-01.spec.js > a payload is a PNG\n"
                                              " Test Files  1 failed (1)\n      Tests  1 failed (1)"}
NO_TEST_FILES = {"exit_code": 1, "output": "No test files found, exiting with code 1"}
RUNNER_MISSING = {"exit_code": 127, "output": "sh: 1: vitest: not found"}
EXITS_ZERO_SAYS_NOTHING = {"exit_code": 0, "output": ""}


def test_a_stage_0_check_that_runs_and_reports_a_red_test_is_acceptable(bridge):
    m = bridge.module
    _room(bridge, "s0-red", STAGE0, task="poster-gen-01-s0-make-the-check")
    m.sk_call = _Sk(RED_AND_REPORTED)
    green, line = m.check_gate_run("s0-red")
    assert green is True and "червоний очікується" in line and "тест червоний" in line
    row = m.recall_goal("s0-red")
    assert row["check_expect"] == "runs" and row["check_state"] == "green" and row["check_head"] == "h1"
    assert m.check_gate("s0-red", row) == (True, "")
    # the very same red output on a stage WITHOUT check_expect stays red (every other stage keeps "green or no merge")
    _room(bridge, "s1-red", STAGE0.replace("check_expect: runs\n", ""), task="poster-gen-01-s0-make-the-check")
    m.sk_call = _Sk(RED_AND_REPORTED)
    assert m.check_gate_run("s1-red")[0] is False
    assert "check_expect" not in m.recall_goal("s1-red")


@pytest.mark.parametrize("name,answer", [("nofiles", NO_TEST_FILES), ("silent", EXITS_ZERO_SAYS_NOTHING)])
def test_a_stage_0_check_that_did_not_run_a_test_is_still_red(bridge, name, answer):
    m = bridge.module
    _room(bridge, "s0-" + name, STAGE0, task="poster-gen-01-s0-make-the-check")
    m.sk_call = _Sk(answer)
    green, line = m.check_gate_run("s0-" + name)
    assert green is False and ("не запустився" in line or "жодного тесту" in line or "збирається раннером" in line)
    row = m.recall_goal("s0-" + name)
    assert row["check_state"] == "red" and row["check_green"] is False
    assert m.check_gate("s0-" + name, row)[0] is False


def test_unavailable_runner_does_not_count_as_a_stage_0_test_failure(bridge):
    m = bridge.module
    _room(bridge, "s0-missing", STAGE0, task="poster-gen-01-s0-make-the-check")
    m.sk_call = _Sk(RUNNER_MISSING)
    assert m.check_gate_run("s0-missing")[0] is None
    row = m.recall_goal("s0-missing")
    assert row["check_state"] == "unmeasured" and "check_green" not in row
    assert m.check_gate("s0-missing", row)[0] is False


# Output of each runner when the new test does NOT load, and when it loads and fails by an assertion.
LOAD_ERRORS = {
    "vitest-cannot-find": "811 passed\n FAIL  src/__tests__/a.spec.js [ src/__tests__/a.spec.js ]\nError: Cannot find module './pie-editor.js'\n"
                          " Test Files  1 failed | 50 passed (51)\n      Tests  811 passed (811)",
    "vitest-failed-to-load": " FAIL  src/a.spec.ts\nError: Failed to load url ./x (resolved id: ./x) in src/a.spec.ts. Does the file exist?\n"
                             " Test Files  1 failed (1)\n      Tests  no tests",
    "vitest-file-failed-no-test-failed": " FAIL  src/a.spec.ts\n Test Files  1 failed (1)\n      Tests  2 passed (2)",
    "phpunit-cannot-open": "Cannot open file \"tests/Unit/NewTest.php\".\n\nTests: 1, Assertions: 0, Errors: 1.",
    "phpunit-parse": "PHP Parse error:  syntax error, unexpected token \"}\" in /app/tests/Unit/NewTest.php on line 9\nTests: 3, Assertions: 4, Errors: 1.",
    "pytest-collection": "ERROR collecting tests/test_new.py\nImportError while importing test module\n"
                         "=== short test summary info ===\nERROR tests/test_new.py\n!!! Interrupted: 1 error during collection !!!\n1 passed, 1 error in 0.3s",
}
ASSERTIONS = {
    "vitest": " FAIL src/a.spec.ts > a payload is a PNG\nAssertionError: expected 200 to be 404\n Test Files  1 failed (1)\n      Tests  1 failed | 2 passed (3)",
    "phpunit": "There was 1 failure:\n1) NewTest::test_it\nFailed asserting that 200 matches expected 404.\nFAILURES!\nTests: 1, Assertions: 1, Failures: 1.",
    "pytest": "FAILED tests/test_new.py::test_it - assert 200 == 404\n=== 1 failed, 2 passed in 0.2s ===",
}


@pytest.mark.parametrize("name", sorted(LOAD_ERRORS))
def test_a_stage_0_test_that_does_not_load_is_not_an_acceptable_red(bridge, name):
    m = bridge.module
    # the file that does not load is the room's own test (in the task's FILES): a load failure in a file the task may NOT change is the base's
    own = STAGE0.replace("files: ", "files: src/__tests__/a.spec.js, src/a.spec.ts, tests/Unit/NewTest.php, tests/test_new.py, ")
    _room(bridge, "s0-load-" + name, own, task="poster-gen-01-s0-make-the-check")
    m.sk_call = _Sk({"exit_code": 1, "output": LOAD_ERRORS[name]})
    green, line = m.check_gate_run("s0-load-" + name)
    assert green is False and ("does not load" in line or "не завантажується" in line), line
    row = m.recall_goal("s0-load-" + name)
    assert row["check_state"] == "red" and m.check_gate("s0-load-" + name, row)[0] is False
    assert row["check_history"][-1]["green"] is False                 # the 3-red-heads review escape reads this


@pytest.mark.parametrize("runner", sorted(ASSERTIONS))
def test_a_stage_0_test_that_fails_by_an_assertion_is_accepted(bridge, runner):
    m = bridge.module
    _room(bridge, "s0-assert-" + runner, STAGE0, task="poster-gen-01-s0-make-the-check")
    m.sk_call = _Sk({"exit_code": 1, "output": ASSERTIONS[runner]})
    assert m.check_gate_run("s0-assert-" + runner)[0] is True


def test_load_error_reader_is_by_runner_and_says_nothing_for_an_assertion():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    result = importlib.import_module("rigcore.actions.result")
    for name, said in LOAD_ERRORS.items():
        assert result.load_error(said), name
    for runner, said in ASSERTIONS.items():
        assert result.load_error(said) == "", runner


RED_BY_DESIGN = {
    "playwright-assertion": "Error: expect(locator).toBeVisible() failed\n\nLocator: getByText('x')\n  1 failed\n    a.spec.ts:3 > shows x",
    "playwright-timeout": "Error: Timed out 5000ms waiting for expect(locator).toHaveText(expected)\n  1 failed\n  2 passed (4.1s)",
    "vitest-type-error": " FAIL src/a.spec.ts > it\nTypeError: makePoster is not a function\n Test Files  1 failed (1)\n      Tests  1 failed (1)",
    "pytest-quoted-source": "    try:\n        import x\n    except ImportError:\n        pass\nE   assert 200 == 404\n=== 1 failed, 2 passed in 0.2s ===",
    "console-line": "[browser] Failed to load resource: the server responded with a status of 404\nError: expect(page).toHaveURL failed\n  1 failed",
}
REAL_LOAD_FAILURES = {
    "vitest-failed-to-load": "Error: Failed to load url ./x (resolved id: ./x)\n Test Files  1 failed (1)\n      Tests  no tests",
    "cannot-find-module-no-test": "Error: Cannot find module './x.js'\nRequire stack:\n- a.spec.js",
    "pytest-collection": "_____ ERROR collecting tests/test_new.py _____\nE   ModuleNotFoundError: No module named 'x'\n1 error in 0.1s",
    "pytest-collection-with-other-failure": "ERROR collecting tests/test_new.py\n1 failed, 1 error in 0.3s",
    "phpunit-cannot-open": "Cannot open file \"tests/Unit/NewTest.php\".\n\nTests: 1, Assertions: 0, Errors: 1.",
    "php8-class": "Error: Class \"App\\Poster\" not found\nTests: 1, Assertions: 0, Errors: 1.",
    "php7-class": "Error: Class 'App\\Poster' not found\nTests: 1, Assertions: 0, Errors: 1.",
}


def test_load_error_leaves_a_run_that_reported_a_failed_test_alone_and_still_sees_real_load_failures():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    result = importlib.import_module("rigcore.actions.result")
    for name, said in RED_BY_DESIGN.items():
        assert result.load_error(said) == "", name
    for name, said in REAL_LOAD_FAILURES.items():
        assert result.load_error(said), name
    # the quoted source line alone (a run that reported no test) is not a load failure either
    assert result.load_error("    except ImportError:\n        pass\n") == ""


def test_a_stage_0_check_that_passes_is_fine_too_it_only_has_to_report_a_test(bridge):
    m = bridge.module
    _room(bridge, "s0-ok", STAGE0, task="poster-gen-01-s0-make-the-check")
    m.sk_call = _Sk({"exit_code": 0, "output": " Test Files  1 passed (1)\n      Tests  1 passed (1)"})
    assert m.check_gate_run("s0-ok")[0] is True


def test_the_test_report_reader_knows_vitest_phpunit_and_pytest_and_refuses_an_empty_run():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    result = importlib.import_module("rigcore.actions.result")

    def _reported(said):
        return result.shape(said)["counts"]["reported"]
    for said in ("      Tests  2 failed | 3 passed (5)", "Tests: 3, Assertions: 4, Failures: 1.", "OK (3 tests, 4 assertions)",
                 "FAILURES!\nTests: 1, Assertions: 1, Failures: 1.", "1 failed, 2 passed in 0.3s"):
        assert _reported(said), said
    for said in ("", "No test files found, exiting with code 1", "No tests executed!", "sh: vitest: not found",
                 "Test Files  no tests", "Tests: 0, Assertions: 0"):
        assert not _reported(said), said


def test_merge_accepts_stage_0_over_its_own_red_suite_and_only_stage_0(bridge):
    m = bridge.module
    red = {"test_green": False, "test_line": "Tests: 1 failed", "check_cmd": "npx vitest run a.spec.js",
           "check_state": "green", "check_green": True, "check_head": "h1", "check_line": "`x`: запускається"}
    _mergeable(bridge, "mg-s0", check_expect="runs", **red)
    allowed, why = m.merge_allowed("mg-s0")
    # stage 0 passes its gate but is never merged on its own: it is carried to the last stage (tests/test_stage0_carried_to_the_last_stage.py)
    assert allowed is False and "етап 0" in why and m.merge_verdict("mg-s0")[2] is True
    _mergeable(bridge, "mg-no-s0", **red)                                   # no check_expect: the red suite refuses it
    allowed, why = m.merge_allowed("mg-no-s0")
    assert allowed is False and "червоний" in why
    stale = dict(red, check_head="old")                                     # stage 0 measured on another head
    _mergeable(bridge, "mg-s0-stale", check_expect="runs", **stale)
    assert m.merge_allowed("mg-s0-stale")[0] is False and m.merge_verdict("mg-s0-stale")[2] is False
    unran = dict(red, check_green=False, check_state="red")                 # it did not run: refused as before
    _mergeable(bridge, "mg-s0-red", check_expect="runs", **unran)
    assert m.merge_allowed("mg-s0-red")[0] is False


def test_a_done_over_stage_0s_expected_red_suite_is_not_refused():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    outcome = importlib.import_module("rigcore.outcome")
    row = {"outcome": "done", "test_green": False, "test_line": "Tests: 1 failed"}
    assert outcome.done_claim_problem(row)                                  # an ordinary stage: refused
    assert outcome.done_claim_problem(dict(row, check_expect="runs", check_green=True)) == ""
    assert outcome.done_claim_problem(dict(row, check_expect="runs", check_green=False))   # it never ran: refused


# ------------------------------------------------------------------------------------------ fail-to-pass

def _f2p(state, line=""):
    """Stand in for `rigcore.gate.base.fail_to_pass` (its own run is tests/tier2/test_check_on_base_scratch_repo.py);
    the gate reaches it through the module, so the bridge's own import sees this."""
    import sys
    calls = []
    sys.modules["rigcore.gate.base"].fail_to_pass = lambda cid, row, cmd, files, head: (calls.append(head), (state, line))[1]
    return calls


def test_a_green_check_whose_new_test_passes_on_the_base_is_refused_with_why(bridge):
    m = bridge.module
    _room(bridge, "f2p-pass", PIE_STAGE)
    m.sk_call = _Sk(OK, OK)
    calls = _f2p("passes", "новий тест (a.test.ts) проходить і на коді без змін: він не перевіряє зміну")
    green, line = m.check_gate_run("f2p-pass")
    assert green is False and "не перевіряє зміну" in line and calls == ["h1"]
    row = m.recall_goal("f2p-pass")
    assert row["check_state"] == "red" and row["check_green"] is False and row["check_f2p"] == "passes"
    ok, why = m.check_gate("f2p-pass", row)
    assert ok is False and "не перевіряє зміну" in why
    assert "не перевіряє зміну" in m.check_fix_note(row), "the room is handed the sentence, and told to make the test fail on base"
    assert m.check_gate_run("f2p-pass")[0] is False and calls == ["h1"], "asked once per head"


def test_a_green_check_whose_new_test_fails_on_the_base_merges(bridge):
    m = bridge.module
    _room(bridge, "f2p-red", PIE_STAGE)
    m.sk_call = _Sk(OK, OK)
    _f2p("red", "новий тест на базі червоний, на голові зелений - перевіряє зміну")
    assert m.check_gate_run("f2p-red")[0] is True
    row = m.recall_goal("f2p-red")
    assert row["check_f2p"] == "red" and m.check_gate("f2p-red", row) == (True, "")


def test_a_base_run_that_could_not_be_made_is_recorded_and_asked_again_later(bridge):
    m = bridge.module
    _room(bridge, "f2p-unm", PIE_STAGE)
    m.sk_call = _Sk(OK, OK)
    calls = _f2p("unmeasured", "тимчасове дерево на базі не створилось")
    assert m.check_gate_run("f2p-unm")[0] is True, "an unproven test does not refuse by itself"
    assert m.recall_goal("f2p-unm")["check_f2p"] == "unmeasured" and len(calls) == 1
    assert m.check_gate_run("f2p-unm")[0] is True and len(calls) == 1, "not asked on every pass"
    row = m.recall_goal("f2p-unm")
    row["check_f2p_ts"] = 1.0                                                       # long ago
    m.save_goal("f2p-unm", row)
    _f2p("passes", "новий тест проходить і на коді без змін: він не перевіряє зміну")
    green, line = m.check_gate_run("f2p-unm")
    assert green is False and "не перевіряє зміну" in line
    assert m.recall_goal("f2p-unm")["check_state"] == "red"


def test_stage_0_is_never_asked_for_fail_to_pass_because_its_test_is_red_on_purpose(bridge):
    m = bridge.module
    _room(bridge, "f2p-s0", STAGE0, task="poster-gen-01-s0-make-the-check")
    m.sk_call = _Sk(RED_AND_REPORTED)
    calls = _f2p("passes", "x")
    assert m.check_gate_run("f2p-s0")[0] is True and calls == []


# ------------------------------------------------------------------------------------------ wiring

def _src(*parts):
    with open(os.path.join(conftest.REPO_ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def test_goal_watch_runs_the_check_beside_the_other_gates():
    src = _src("devtools-stacks", "studio-bridge", "goal-watch.py")
    assert "b.check_gate_run(cid)" in src and "b.check_fix_note(" in src
    # once per head: the fix note is guarded by a per-head mark
    assert 'fresh_chk.get("check_told") != head' in src


def test_a_stale_run_is_regated_with_the_check_too():
    assert "_check.check_gate_run" in _src("devtools-stacks", "rig-core", "rigcore", "gate", "tests.py")


def test_the_card_carries_the_check_state(review_server):
    rs = review_server
    room = rs.room_gate({"checkstate": "red", "checkline": "`npm test`: код 1", "mergeok": "false"}, "cid1")
    assert room["check_state"] == "red" and "код 1" in room["check_line"]
    assert rs.GATE_EMPTY["check_state"] == "" and rs.room_gate({}, "c")["check_state"] == ""
    # the page draws a pill from exactly these two fields, so the shared payload must carry both
    dash = _src("devtools-stacks", "review-panel", "pages", "dash.html")
    body = dash[dash.index("function gateBits("):]
    body = body[:body.index("\n}") + 2]
    assert "r.check_state" in body and "r.check_line" in body and "checkRed" in body


def test_the_bridge_mirrors_the_check_into_the_tags(bridge):
    fields = dict(bridge.module.TAG_FIELDS)
    assert fields["check_state"] == "checkstate" and fields["check_line"] == "checkline"


def test_sk_run_and_serverkit_can_run_what_the_planner_promises():
    sk = skrun_src.text()
    assert "\n  unit) verb_unit ;;\n" in sk and "vitest run \"$arg\"" in sk
    import rigcore.common.packspec as packspec
    assert "typecheck" in packspec.NPM_SCRIPTS and "packspec.NPM_SCRIPTS" in sk
    assert "def run_unit_spec(" in _src("devtools-stacks", "serverkit-mcp", "server.py")


# ------------------------------------------------------------------------------------------ a retired room

def _retired(m, restore_ok):
    """A room whose tree is gone until `ensure_task_tree` brings it back (or refuses)."""
    flag = {"gone": True, "restores": 0}
    m.room_tree_retired = lambda c, r=None: "room retired: its own tree is gone" if flag["gone"] else ""
    m.task_home = lambda c, r=None: "/workspace/.worktrees/%s/pie-js" % c

    def restore(home, projects, branch, task=""):
        flag["restores"] += 1
        if restore_ok:
            flag["gone"] = False
            return True, ""
        return False, "branch is checked out elsewhere"
    m.ensure_task_tree = restore
    return flag


def test_a_retired_room_gets_its_tree_back_and_its_check_is_measured(bridge):
    """13 of the 15 approved-but-unmerged rooms the 2026-10-04 review counted had 'no green run recorded' because
    their tree was retired before anything measured it: the gate re-adds the tree itself."""
    m = bridge.module
    _room(bridge, "ret-1", PIE_STAGE)
    flag = _retired(m, True)
    sk = _Sk(OK, OK)
    m.sk_call = sk
    assert m.check_gate_run("ret-1")[0] is True
    assert flag["restores"] == 1 and len(sk.calls) == 2


def test_a_tree_that_will_not_come_back_is_tried_once_per_head_and_stays_unmeasured(bridge):
    m = bridge.module
    state = _room(bridge, "ret-2", PIE_STAGE)
    flag = _retired(m, False)
    m.sk_call = _Sk()
    green, line = m.check_gate_run("ret-2")
    assert green is None and "room retired" in line and flag["restores"] == 1
    assert m.check_gate_run("ret-2")[0] is None and flag["restores"] == 1, "same head: not tried again"
    state["head"] = "h2"
    assert m.check_gate_run("ret-2")[0] is None and flag["restores"] == 2, "a new head is another try"
    assert m.recall_goal("ret-2")["check_state"] == "unmeasured"


def test_the_suite_gate_also_brings_a_retired_tree_back_before_it_measures(bridge):
    m = bridge.module
    m.save_goal("ret-3", {"objective": "x", "projects": ["vicus"], "branch": "task/x",
                          "worktree": "/workspace/.worktrees/ret-3"})
    m.branch_head = lambda c, p: "h1"
    flag = _retired(m, True)
    calls = []
    m.sk_call = lambda tool, args, timeout=1000: calls.append((tool, args)) or {"exit_code": 0,
                                                                              "output": "Tests: 3 passed (3)"}
    green, said = m.gate_run("ret-3")
    assert green is True and flag["restores"] == 1
    assert calls and calls[0][0] == "run_tests" and calls[0][1]["worktree"] == "ret-3"
    assert m.recall_goal("ret-3")["test_green"] is True


def test_goal_watch_measures_the_rest_of_the_ending_once_the_tree_is_back():
    src = _src("devtools-stacks", "studio-bridge", "goal-watch.py")
    assert "restore_retired_tree" in src and "retired = b.room_tree_retired(cid, row)" in src


# ------------------------------------------------------------------------------------------ a component's check

def _verb_of_each_tool():
    """serverkit-mcp/server.py: the sk-run verb each MCP tool is sent as."""
    verbs = {}
    for block in _src("devtools-stacks", "serverkit-mcp", "server.py").split("@mcp.tool()")[1:]:
        name, verb = re.match(r"\s*def (\w+)", block), re.search(r'_remote\("([\w-]+)"', block)
        if name and verb:
            verbs[name.group(1)] = verb.group(1)
    return verbs


def _components_take():
    """sk-run's own allow-list for a component: the verbs its `is_component` branch lets through."""
    src = _src("devtools-stacks", "app-host-scripts", "sk-run")
    found = re.search(r"  case \"\$verb\" in\n    ([a-z0-9|-]+)\) : ;;\n    \*\) deny \"'\$app' is a component", src)
    assert found, "sk-run no longer has the component verb allow-list in the shape this test reads"
    return set(found.group(1).split("|"))


class _ComponentSkRun:
    """What a component project gets from serverkit: sk-run's real allow-list, and its real refusal otherwise."""

    def __init__(self):
        self.verbs, self.takes, self.calls = _verb_of_each_tool(), _components_take(), []

    def __call__(self, tool, args, timeout=1000):
        verb = self.verbs[tool]
        self.calls.append((tool, verb, dict(args)))
        if verb not in self.takes:
            return {"exit_code": 2, "output": "DENIED: '%s' is a component: it has no compose stack, so there is nothing "
                    "for '%s' to run against (components take: %s)" % (args["app"], verb, ", ".join(sorted(self.takes)))}
        return {"exit_code": 0, "output": "Tests 3 passed"}


def test_sk_run_lets_a_component_run_every_verb_the_gate_sends_for_a_stage_check():
    """4fa9bb5f (pie-js-24-s15-s1), 2026-10-04: `unit` was refused for a component, so no pie-js stage with a check:
    could ever be measured - the gate's plan, the MCP tool's verb and sk-run's allow-list are one contract."""
    steps, _why = _plan().plan_check(
        "npx vitest run packages/core/src/__tests__/assets.test.ts && npm run typecheck && npm test")
    verbs = _verb_of_each_tool()
    assert {verbs[s["tool"]] for s in steps} == {"unit", "npm"}
    assert {"unit", "npm"} <= _components_take()
    assert verbs["run_tests"] not in _components_take(), "a Laravel verb stays refused for a component"


def test_a_component_stage_check_is_measured_green_and_recorded(bridge):
    m = bridge.module
    _room(bridge, "comp-1", PIE_STAGE)                     # project: components/pie-js
    sk = _ComponentSkRun()
    m.sk_call = sk
    green, line = m.check_gate_run("comp-1")
    assert green is True, line
    assert [(tool, verb) for tool, verb, _a in sk.calls] == [("run_unit_spec", "unit"), ("run_npm_script", "npm")]
    assert all(a["app"] == "pie-js" and a["worktree"] == "comp-1" for _t, _v, a in sk.calls)
    row = m.recall_goal("comp-1")
    assert row["check_state"] == "green" and row["check_green"] is True
    assert m.check_gate("comp-1", row) == (True, "")


def test_a_check_sk_run_cannot_take_for_a_component_stays_unmeasured_with_its_reason(bridge):
    m = bridge.module
    _room(bridge, "comp-2", PIE_STAGE.replace(
        "npx vitest run packages/core/src/__tests__/assets.test.ts && npm run typecheck", "npx playwright test e2e/a-mobile.spec.ts"))
    sk = _ComponentSkRun()
    m.sk_call = sk
    green, line = m.check_gate_run("comp-2")
    # the one rule (rigcore.common.measure) refuses it before sk-run is asked: a mobile spec is never run
    assert green is None and "component" in line and "mobile" in line and sk.calls == []


def test_a_desktop_playwright_check_on_a_component_is_sent_to_sk_run_as_e2e(bridge):
    m = bridge.module
    _room(bridge, "comp-3", PIE_STAGE.replace(
        "npx vitest run packages/core/src/__tests__/assets.test.ts && npm run typecheck", "npx playwright test e2e/a.spec.ts"))
    sk = _ComponentSkRun()
    m.sk_call = sk
    green, line = m.check_gate_run("comp-3")
    assert green is True, line
    assert [(tool, verb) for tool, verb, _a in sk.calls] == [("run_e2e", "e2e")]
    assert sk.calls[0][2]["app"] == "pie-js" and sk.calls[0][2]["spec"] == "e2e/a.spec.ts"


def test_the_reviewer_of_a_stage_0_is_told_the_check_is_red_by_design():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    brief = importlib.import_module("rigcore.review.brief")
    text = brief.build("main", "task/x", ["p"], "the test asserts 404", "r", check="npx vitest run a.spec.js", expect="runs")
    assert "red BY DESIGN" in text and "passes, and" not in text and "the test asserts 404" in text
    assert "passes, and: the test asserts 404" in brief.build("main", "task/x", ["p"], "the test asserts 404", "r", check="npx vitest run a.spec.js")
    assert "red on purpose" in brief.check_result({"check_state": "green"}, "npx vitest run a.spec.js", "runs")


MEASURES = STAGE0.replace("check_expect: runs", "check_expect: measures")


def test_a_measurement_stage_0_must_run_and_report_and_is_not_asked_to_fail_first(bridge):
    m = bridge.module
    _room(bridge, "ms-ok", MEASURES, task="poster-gen-01-s0-make-the-check")
    sk = _Sk({"exit_code": 0, "output": " Test Files  1 passed (1)\n      Tests  3 passed (3)"})
    m.sk_call = sk
    assert m.check_gate_run("ms-ok")[0] is True and len(sk.calls) == 1, "no fail-to-pass run on the base"
    assert m.recall_goal("ms-ok")["check_expect"] == "measures"
    _room(bridge, "ms-red", MEASURES, task="poster-gen-01-s0-make-the-check")
    m.sk_call = _Sk(RED_AND_REPORTED)
    green, line = m.check_gate_run("ms-red")
    assert green is True and "тест червоний" in line, "the base does not hold the goal yet: stage 0 only has to run and report the numbers it prints"
    assert m.check_gate("ms-red", m.recall_goal("ms-red")) == (True, "")
    _room(bridge, "ms-dead", MEASURES, task="poster-gen-01-s0-make-the-check")
    m.sk_call = _Sk(NO_TEST_FILES)
    assert m.check_gate_run("ms-dead")[0] is False, "a command that does not run or reports nothing is still not a measurement"
