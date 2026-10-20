"""rig-prompts-2026-10-14-the-room-brief-asks-stage-0-for-a-green-check.

A stage-0 room (`check_expect: runs`) is told one rule, by every role: the check is red BY DESIGN (`prompts.STAGE0_RULE`).
The room's DONE WHEN, a fix round, the split's stage note and the reviewer's brief carry that one constant. The last stage of a
split (`carried_from:`) is told that the carried stage-0 test is its check (`prompts.CARRIED_TEST_RULE`).
"""
import importlib

import conftest
import test_worker_brief_and_profiles as wb

import rigcore.common.prompts as prompts

CHECK = "npx vitest run src/__tests__/a.spec.js"


def _brief(tmp_path, front, task="pie-js-04"):
    ns = wb._load(tmp_path)
    path, workdir = wb._task(tmp_path, "components/pie-js", task, dict({"acceptance": "x", "check": CHECK}, **front))
    return ns["worker_brief"](task, "components/pie-js", workdir, "b", path, "worker-lib", "")


def test_a_stage_0_worker_brief_and_fix_round_carry_the_rule_and_never_call_the_check_green(tmp_path):
    brief = _brief(tmp_path, {"check_expect": "runs"})
    facts = {"task": "t-0", "title": "x", "check": CHECK, "acceptance": "x", "check_expect": "runs", "app": "a",
             "worktree": "k"}
    fix = prompts.fix_round_goal(prompts.task_block(facts), "1. fix it", 1, 3)
    for text in (brief, fix, prompts.done_when(CHECK, "x", "a", "k", expect="runs")):
        assert prompts.STAGE0_RULE in text
        assert "green" not in text, text
        assert "must RUN and report" in text and "run_unit_spec" in text
        assert "Nothing else counts as done" not in text
    assert "THIS STAGE" not in brief


def test_a_check_the_rig_cannot_call_is_still_not_green_in_stage_0():
    text = prompts.done_when("make lint", "x", "a", "k", expect="runs")
    assert prompts.STAGE0_RULE in text and "green" not in text


def test_the_split_and_the_reviewer_state_the_same_rule():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    brief = importlib.import_module("rigcore.review.brief")
    split = importlib.import_module("rigcore.split")
    prompts_now = importlib.import_module("rigcore.common.prompts")
    review = brief.build("main", "task/x", ["p"], "the test asserts 404", "r", check=CHECK, expect="runs")
    assert prompts_now.STAGE0_RULE in review
    with open(split.__file__, encoding="utf-8") as fh:
        assert "_prompts.STAGE0_RULE" in fh.read()


def test_a_carried_stage_1_brief_names_the_carried_test_as_its_check(tmp_path):
    brief = _brief(tmp_path, {"carried_from": "t-stage-0"}, task="pie-js-05")
    assert prompts.CARRIED_TEST_RULE in brief
    assert "Do not weaken, skip or delete" in brief
    assert prompts.STAGE0_RULE not in brief
    assert prompts.CARRIED_TEST_RULE in prompts.task_block({"task": "t-1", "check": CHECK, "carried_from": "t-0"})


def test_a_normal_tasks_done_when_is_unchanged():
    text = prompts.done_when(CHECK, "", app="pie-js", worktree="0877cd56")
    assert text.splitlines() == [
        "DONE WHEN: these calls are green:",
        '  run_unit_spec(app="pie-js", spec="src/__tests__/a.spec.js", worktree="0877cd56")',
        "  " + prompts.RUN_THEM,
        "  " + prompts.GREEN_RULE]
    assert prompts.done_when(CHECK, "", "pie-js", "0877cd56", expect="", carried="") == text
    assert prompts.STAGE0_RULE not in text and prompts.CARRIED_TEST_RULE not in text


# ------------------------------------------------------------------------------------------------ the arbiter and measurement stages

def _fresh(name):
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    return importlib.import_module(name)


def test_the_arbiter_contract_of_a_stage_0_task_says_red_by_design_and_a_normal_one_does_not():
    brief = _fresh("rigcore.review.brief")
    prompts_now = _fresh("rigcore.common.prompts")
    arbiter = _fresh("rigcore.review.arbiter")
    stage0 = brief.contract_block("the test asserts 404", CHECK, ["a.spec.js"], "runs")
    assert prompts_now.STAGE0_RULE in stage0 and stage0.startswith("TASK CONTRACT")
    assert prompts_now.STAGE0_RULE in arbiter.build_arbiter_prompt("BUNDLE", [], "claim", stage0)
    assert prompts_now.STAGE0_RULE not in brief.contract_block("it works", CHECK, ["a.spec.js"])
    assert prompts_now.STAGE0_RULE not in brief.contract_block("it works", CHECK, ["a.spec.js"], "measures")
    assert prompts_now.MEASURE_RULE in brief.contract_block("it works", CHECK, ["a.spec.js"], "measures")


def test_task_scope_hands_the_tasks_check_expect_to_the_contract(monkeypatch):
    reviewer = _fresh("rigcore.review.start")
    prompts_now = _fresh("rigcore.common.prompts")
    monkeypatch.setattr(reviewer._check, "task_facts", lambda cid, row: {"acceptance": "a", "check": CHECK, "files": ["a.js"],
                                                                         "check_expect": "runs"})
    files, contract = reviewer.task_scope("c1", {})
    assert files == ["a.js"] and prompts_now.STAGE0_RULE in contract


def test_a_measurement_stage_0_is_told_to_measure_not_to_write_a_failing_test():
    measurement = _fresh("rigcore.common.measurement")
    prompts_now = _fresh("rigcore.common.prompts")
    brief = _fresh("rigcore.review.brief")
    scout = _fresh("rigcore.scout")
    stage0 = scout.make_stage0("/nonexistent", "kontrl", "t-1", {"files": [], "new_files": []},
                               "---\nacceptance: \"the e2e suite measures 61 passed / 18 skipped\"\n---\nRun `e2e kontrl`.\n")
    assert stage0["check_expect"] == measurement.EXPECT_MEASURES
    done = prompts_now.done_when("e2e kontrl", "x", "kontrl", "k", expect=measurement.EXPECT_MEASURES)
    assert prompts_now.MEASURE_RULE in done and "FAIL" not in done and "BY DESIGN" not in done
    review = brief.build("main", "task/x", ["p"], "61 passed", "r", check="e2e kontrl", expect=measurement.EXPECT_MEASURES)
    assert prompts_now.MEASURE_RULE in review and prompts_now.STAGE0_RULE not in review and "BY DESIGN" not in review
