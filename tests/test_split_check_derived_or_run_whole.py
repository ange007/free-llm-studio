"""A split is not refused because a stage carries the whole task's check (2026-11-19: 15 tasks held "stage N: its check is the whole task's check ... only the LAST stage
carries it" and never reached a room). By rule, in this order: the stage's own test file; `check_expect: runs` for the stage that creates the test the whole task is proved
by; the project's own typecheck/build script for a pure refactor stage. Only when no rule applies, the task runs as ONE room (`run_whole`) provided its `estimate_h` is at
most `tasks.whole_fallback_max_h` (default 12); a larger one stays held, with the same sentence. Every other refusal is unchanged.

Real git repositories in tmp_path and a fake model, as `test_task_split.py`.
"""
import copy
import json

from test_task_split import BIG, PROJECT, _model, _repo, _run, _split, _stage

PROOF = "src/__tests__/proof.test.ts"
WHOLE = "npx vitest run " + PROOF


def _task(hours=8):
    return BIG.replace("acceptance:", "check: %s\nestimate_h: %s\nacceptance:" % (WHOLE, hours))


def _plan_with_whole_on_stage_one(stage_one):
    return {"stages": [
        stage_one,
        _stage("de-pair", ["src/d.ts", "src/e.ts"], [PROOF], WHOLE, steps=["Write proof.test.ts", "Change d and e"]),
    ]}


def _full_source_stage(check=WHOLE):
    """Three source files, no test: the stage has no room for a derived spec, so the existing mend does nothing."""
    return _stage("abc-triple", ["src/a.ts", "src/b.ts", "src/c.ts"], [], check, steps=["Move the code of a, b and c into modules"])


def _no_typecheck(root):
    (root / "package.json").write_text(json.dumps({"scripts": {"test": "vitest run"}, "devDependencies": {"vitest": "1"}}), encoding="utf-8")


# ------------------------------------------------------------------------------------------ the rules

def test_a_stage_that_creates_the_proof_test_carries_it_with_check_expect_runs(tmp_path):
    root = _repo(tmp_path, {"big-1": _task()})
    one = _stage("ab-proof", ["src/a.ts", "src/b.ts"], [PROOF], WHOLE, steps=["Write proof.test.ts", "Change a and b"])
    last = _stage("cde-rest", ["src/c.ts", "src/d.ts", "src/e.ts"], [], "npm run typecheck", steps=["Change c, d and e"])
    res = _run(tmp_path, root, _model({"stages": [one, last]}))
    stage = res["plan"]["stages"][0]
    assert res["status"] == "split", res.get("why")
    assert stage["check"] == WHOLE and stage["check_expect"] == "runs"


def test_a_pure_refactor_stage_is_measured_by_the_projects_typecheck(tmp_path):
    root = _repo(tmp_path, {"big-1": _task()})
    res = _run(tmp_path, root, _model(_plan_with_whole_on_stage_one(_full_source_stage())))
    assert res["status"] == "split", res.get("why")
    first = res["plan"]["stages"][0]
    assert first["check"] == "npm run typecheck" and not first.get("check_expect")
    assert res["plan"]["stages"][1]["check"] == WHOLE                       # the last stage still carries the whole proof


def test_a_stage_with_two_tests_is_given_the_one_that_is_not_the_whole_proof():
    s = _split()
    stage = _stage("ab-tests", ["src/a.ts"], [PROOF, "src/__tests__/a.test.ts"], WHOLE)
    got = s.derive_stage_check(stage, WHOLE, PROJECT, lambda p: False, {})
    assert got["check"] == "npx vitest run src/__tests__/a.test.ts" and "check_expect" not in got


def test_no_rule_applies_to_a_stage_that_has_no_tests_and_a_project_with_no_build_script():
    s = _split()
    assert s.derive_stage_check(_full_source_stage(), WHOLE, PROJECT, lambda p: True, {"test": "vitest run"}) is None


# ------------------------------------------------------------------------------------------ the fallback

def test_when_no_rule_applies_a_task_within_the_limit_runs_whole_and_says_so_in_its_file(tmp_path):
    root = _repo(tmp_path, {"big-1": _task(hours=8)})
    _no_typecheck(root)
    res = _run(tmp_path, root, _model(_plan_with_whole_on_stage_one(_full_source_stage())), write=True)
    assert res["status"] == "whole", (res["status"], res.get("why"))
    text = (root / "docs" / "TASKS" / "big-1.md").read_text(encoding="utf-8")
    assert "run_whole:" in text and "blocked_on" not in text


def test_a_task_above_the_limit_stays_refused_with_the_same_sentence(tmp_path):
    root = _repo(tmp_path, {"big-1": _task(hours=20)})
    _no_typecheck(root)
    res = _run(tmp_path, root, _model(_plan_with_whole_on_stage_one(_full_source_stage())))
    assert res["status"] == "person" and "whole task's check" in res["why"]


def test_a_task_that_states_no_estimate_stays_refused(tmp_path):
    root = _repo(tmp_path, {"big-1": _task().replace("estimate_h: 8\n", "")})
    _no_typecheck(root)
    res = _run(tmp_path, root, _model(_plan_with_whole_on_stage_one(_full_source_stage())))
    assert res["status"] == "person" and "whole task's check" in res["why"]


def test_the_waiting_form_of_a_refusal_is_run_whole_too_for_a_small_task(tmp_path):
    root = _repo(tmp_path, {"big-1": _task(hours=12)})
    _no_typecheck(root)
    res = _split().run_split(str(root), PROJECT, "big-1", _model(_plan_with_whole_on_stage_one(_full_source_stage())), str(tmp_path / "projects"),
                             date="2026-11-19", form_waits=True)
    assert res["status"] == "whole"


def test_another_refusal_beside_the_whole_check_is_not_a_fallback(tmp_path):
    root = _repo(tmp_path, {"big-1": _task(hours=8)})
    _no_typecheck(root)
    bad = _full_source_stage()
    bad["files"] = ["src/a.ts", "src/b.ts", "src/missing.ts"]                  # a file that is not there: a different rule, unchanged
    res = _run(tmp_path, root, _model(_plan_with_whole_on_stage_one(bad)))
    assert res["status"] == "person" and "src/missing.ts does not exist" in res["why"]


def test_the_fallback_limit_is_the_registered_setting():
    s = _split()
    problems = ["stage 1: its check is the whole task's check `%s`; only the LAST stage carries it" % WHOLE]
    text = _task(hours=12)
    assert s.whole_fallback(problems, text, setting=12) is True
    assert s.whole_fallback(problems, text, setting=11) is False
    assert s.whole_fallback(problems, text) is True                              # the registry's default is 12
    assert s.whole_fallback([], text) is False
    assert s.whole_fallback(copy.copy(problems) + ["stage 2: acceptance is empty or too long"], text) is False


def test_the_setting_is_registered_with_an_owner_and_a_default_of_twelve():
    _split()
    import importlib
    settings = importlib.import_module("rigcore.common.settings")
    entry = settings.BY_KEY["tasks.whole_fallback_max_h"]
    assert entry.default == 12 and "split.whole_fallback" in entry.owner
