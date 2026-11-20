"""A split that ends with a person is remembered per task file version; mechanical faults of a plan are mended without the model;
an already-split parent is not split again; an occupancy refusal backs no project off; a waiting room holds its project.

Tier 1: real git repositories in tmp_path and a fake model, no network. Source: the 2026-10-14 `rig-autodispatch` journal
(31 identical splitter calls in 3 h for one task, a 240 min back-off of a project over a room that was only waiting).
"""
import copy

import pytest

import conftest
from rigcore.panel import holds
from test_task_split import BIG, GOOD, PROJECT, _ad, _candidates, _model, _repo, _run, _split, _stage


@pytest.fixture(autouse=True)
def _whole_first_off():
    """These tests hold the splitter's own path for a task large by the count of its named files (BIG names five). Since 2026-11-20 such a task gets
    one whole room first (`tasks.whole_first`, tests/test_split_rules_2026_11_20.py): the rule is off here."""
    conftest.pin_setting("tasks.whole_first", False)

SPLIT_LINE = "split into big-1-s1-x, big-1-s2-y (rig-autodispatch 2026-10-01)"


def _ad_with_goals(tmp_path):
    goals = tmp_path / "goals"
    goals.mkdir(exist_ok=True)
    ad = _ad(tmp_path, env={"RIG_GOAL_DIR": str(goals)})
    ad.tell = lambda text, **kw: True
    return ad


def _counting(answer):
    calls = []

    def complete(system, user):
        calls.append(user)
        return answer
    complete.calls = calls
    return complete


# ------------------------------------------------------------------------------------------ 1: a person answer is remembered

def test_a_split_that_ends_with_a_person_is_not_asked_again_until_the_file_changes(tmp_path, monkeypatch):
    root = _repo(tmp_path, {"big-1": BIG})
    ad = _ad_with_goals(tmp_path)
    # `lifecycle.who_fixes` off: the splitter's person mark and park as before (on: test_who_fixes_a_hold_2026_11_04)
    for fn in (ad.pick_after_split, ad.task_owner_hold, ad.judge_task):
        monkeypatch.setattr(fn.__globals__["_parked"], "fixes_on", lambda: False)
    model = _counting("nonsense")
    ad.split_complete_for = lambda task: model
    state = {}
    assert ad.pick_after_split(_candidates("big-1"), state, True) is None
    asked = len(model.calls)
    assert asked >= 1 and state["split"]["big-1"]["status"] == "person"
    hold = ad.task_owner_hold(PROJECT, "big-1", {})
    assert "ended with a person" in hold and "not asked again until the task file changes" in hold
    assert ad.hold_code(hold) == "split_person"
    # the dispatcher's own eligibility gate holds it every following tick: the splitter is not reached
    ok, why, _category = ad.judge_task(PROJECT, {"id": "big-1", "severity": "major", "age": 1}, {}, {}, {})
    assert not ok and why
    # the file changes (the owner edits it): held no more, and the next tick asks once
    path = root / "docs" / "TASKS" / "big-1.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("blocked_on:", "unused_on:") + "\nOne more line from the owner.\n", encoding="utf-8")
    ad._RUN_READ.clear()
    assert ad.task_owner_hold(PROJECT, "big-1", {}) == ""
    assert ad.pick_after_split(_candidates("big-1"), state, True) is None
    assert len(model.calls) > asked
    assert "ended with a person" in ad.task_owner_hold(PROJECT, "big-1", {}), "the new answer is remembered against the new version"


def test_the_hold_line_names_the_validators_reason_in_both_languages():
    why = "the split of the task ended with a person (stage 1: its check runs a.spec.ts, which no step writes): not asked again until the task file changes"
    line = holds.line("split_person", why)
    assert "stage 1: its check runs a.spec.ts, which no step writes" in line
    assert holds.UNBLOCK["split_person"]


# ------------------------------------------------------------------------------------------ 2: mechanical repairs, no model

def _with_check(check):
    return BIG.replace("severity: major", "severity: major\ncheck: %s" % check)


def _plan_with(stage_one):
    plan = copy.deepcopy(GOOD)
    plan["stages"][0] = stage_one
    return plan


def test_a_spec_in_new_files_that_no_step_writes_gets_a_write_step_and_no_second_call(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    plan = _plan_with(_stage("ab-pair", ["src/a.ts", "src/b.ts"], ["src/__tests__/ab.test.ts"],
                             "npx vitest run src/__tests__/ab.test.ts", steps=["Change a and b"]))
    model = _model(plan)
    res = _run(tmp_path, root, model, write=False)
    assert res["status"] == "split" and len(model.calls) == 1
    steps = res["plan"]["stages"][0]["steps"]
    assert steps[0].startswith("Write src/__tests__/ab.test.ts: the test this stage's check runs") and steps[1] == "Change a and b"


def test_a_spec_listed_as_an_existing_file_that_is_missing_moves_to_new_files(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    plan = _plan_with(_stage("ab-pair", ["src/a.ts", "src/__tests__/ab.test.ts"], [],
                             "npx vitest run src/__tests__/ab.test.ts", steps=["Change a"]))
    model = _model(plan)
    res = _run(tmp_path, root, model, write=False)
    stage = res["plan"]["stages"][0]
    assert res["status"] == "split" and len(model.calls) == 1
    assert stage["new_files"] == ["src/__tests__/ab.test.ts"] and stage["files"] == ["src/a.ts"]
    assert stage["steps"][0].startswith("Write src/__tests__/ab.test.ts:")


def test_an_early_stage_with_the_whole_check_and_no_spec_gets_one_derived_from_its_source(tmp_path):
    root = _repo(tmp_path, {"big-1": _with_check("npm test")})
    plan = _plan_with(_stage("ab-pair", ["src/a.ts", "src/b.ts"], [], "npm test", steps=["Change a and b"]))
    model = _model(plan)
    res = _run(tmp_path, root, model, write=False)
    stage = res["plan"]["stages"][0]
    assert res["status"] == "split" and len(model.calls) == 1
    assert stage["new_files"] == ["src/__tests__/a.spec.ts"]
    assert stage["check"] == "npx vitest run src/__tests__/a.spec.ts"
    assert stage["steps"][0].startswith("Write src/__tests__/a.spec.ts:")
    assert res["plan"]["stages"][-1]["check"] == "npx vitest run src/__tests__/e.test.ts && npm run typecheck"


def test_nothing_to_derive_goes_to_the_model_twice_more_and_then_to_a_person(tmp_path):
    root = _repo(tmp_path, {"big-1": _with_check("npm test")})
    (root / "docs" / "notes.md").write_text("n\n", encoding="utf-8")
    plan = _plan_with(_stage("notes-only", ["docs/notes.md"], [], "npm test", steps=["Edit notes"]))
    model = _model(plan)
    res = _run(tmp_path, root, model, write=False)
    assert res["status"] == "person" and len(model.calls) == 3 and "whole task's check" in res["why"]


# ------------------------------------------------------------------------------------------ 2c: an already-split parent

def test_a_parent_that_says_it_was_split_is_not_split_again(tmp_path):
    split_parent = BIG.replace("severity: major", "severity: major\nblocked_on: %s" % SPLIT_LINE)
    root = _repo(tmp_path, {"big-1": split_parent})
    model = _model(GOOD)
    res = _run(tmp_path, root, model, write=True)
    assert res["status"] == "has-stages" and not model.calls
    ad = _ad_with_goals(tmp_path)
    ad.split_complete_for = lambda task: model
    cands = _candidates("big-1")
    assert ad.pick_after_split(cands, {}, True) is None, "not dispatched either: its stages are"
    assert not model.calls


def test_a_parent_with_another_blocked_on_goes_to_a_person_without_asking_the_model(tmp_path):
    parent = BIG.replace("severity: major", "severity: major\nblocked_on: waiting for the legal answer")
    root = _repo(tmp_path, {"big-1": parent})
    model = _model(GOOD)
    res = _run(tmp_path, root, model, write=False)
    assert res["status"] == "person" and "blocked_on" in res["why"] and not model.calls
    assert _split().mark_parent(parent, "x") is None


def test_this_rigs_own_earlier_person_mark_is_written_over_not_refused(tmp_path):
    s = _split()
    marked = s.mark_parent(BIG, s.blocked_line("person", [], "stage 1: x", "2026-10-01"))
    again = s.mark_parent(marked, s.blocked_line("person", [], "stage 2: y", "2026-10-02"))
    assert again is not None and again.count("blocked_on:") == 1 and "stage 2: y" in again


# ------------------------------------------------------------------------------------------ 3: occupancy

def test_an_occupancy_refusal_is_transient_and_backs_no_project_off(tmp_path):
    ad = conftest.load_autodispatch(tmp_path)
    said = "room(s) c3968d83 already working in libs/@foundation (limit 1)"
    assert ad.classify_dispatch_failure(409, said)[0] == "occupied"
    state = {"project_backoff": {}}
    kind, _why = ad.apply_dispatch_refusal(state, "libs/@foundation", 409, said)
    assert kind == "occupied" and state["project_backoff"] == {}
    # any other 4xx is still the project's own
    assert ad.classify_dispatch_failure(404, "no open task file x in libs/@foundation")[0] == "project"


def test_a_room_waiting_for_confirmation_holds_its_project_the_way_the_panel_counts_it(tmp_path):
    ad = conftest.load_autodispatch(tmp_path)
    waiting = {"cid": "c3968d83-0000", "status": "waiting_for_confirmation", "project": "", "projects": "libs/@foundation", "task": "t1",
               "calls": 0}
    busy, troubled, released, _errors = ad.project_locks([waiting])
    assert [h["cid"] for h in busy["libs/@foundation"]] == ["c3968d83"] and not troubled and not released
    usable, why, category = ad.project_usable("libs/@foundation", busy, {}, {}, policy={})
    assert not usable and category == "held" and "c3968d83" in why
    # the panel's admission reads the same projects out of the same tags
    places = ad._places
    assert places.room_projects("", "libs/@foundation, a/b".replace(", ", ",")) == ["a/b", "libs/@foundation"]
    row = places.room_row({"id": "c3968d83", "execution_status": "waiting_for_confirmation",
                           "tags": {"projects": "libs/@foundation", "task": "t1"}})
    assert row["holds"] and row["projects"] == ["libs/@foundation"] and not row["lane"]


def test_a_stage_zero_split_mends_a_spec_no_step_writes_without_a_second_call(tmp_path):
    """pie-js-32 on 2026-10-14: the scout's stage 0 makes the check, the model's stages name new specs in `new_files` and no step writes
    them. The same repair runs on that path (first_stage), so the answer is taken on the first call."""
    root = _repo(tmp_path, {"big-1": BIG})
    zero = {"slug": "make-the-check", "title": "m", "files": [], "new_files": ["src/__tests__/zero.spec.ts"],
            "check": "npx vitest run src/__tests__/zero.spec.ts", "check_expect": "runs", "acceptance": "it runs",
            "steps": ["Write src/__tests__/zero.spec.ts: a test"], "spec": "src/__tests__/zero.spec.ts"}
    plan = copy.deepcopy(GOOD)
    for stage in plan["stages"]:
        stage["steps"] = ["Change the sources"]
    model = _model(plan)
    res = _split().run_split(str(root), PROJECT, "big-1", model, str(tmp_path / "projects"), write=False, force=True,
                             min_stages=1, first_stage=zero, date="2026-10-14")
    assert res["status"] == "split" and len(model.calls) == 1, res.get("why")
    assert all(s["steps"][0].startswith("Write src/__tests__/") for s in res["plan"]["stages"][1:])
