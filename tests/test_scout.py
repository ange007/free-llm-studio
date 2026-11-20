"""rig-bridge-2026-10-04-a-scout-plans-the-task-before-anyone-writes-code: one completion plans the task, rules route it.

The scout is ONE single-shot completion (never an agent) over context a script gathers; RULES pick the route from its
plan - small -> the code lane, medium -> `strong` as the first rung (small or medium by the size of the work: lines of the files to change and the kind of
the check, owner 2026-10-21), large -> the splitter. There is no `unclear` route (owner:
"unclear is not an option"): no runnable check -> large with a stage 0 "make the check"; an open question -> an
assumption written into the task; only a real contradiction -> `needs a person`, not dispatched. The plan reaches the worker through the task file's own `files:`, `steps:`, `check:` (what
`worker_brief()` reads) plus `lane:` (what `ladder.first_rung` reads).

Everything runs against real git repositories in tmp_path and a recorded-fixture model: no network, no gateway.
"""
import importlib
import json
import os
import subprocess
import time

import yaml

import pytest

import conftest


@pytest.fixture(autouse=True)
def _whole_first_off():
    """These tests hold the splitter's own path for a task large by the count of its named files (BIG names five). Since 2026-11-20 such a task gets
    one whole room first (`tasks.whole_first`, tests/test_split_rules_2026_11_20.py): the rule is off here."""
    conftest.pin_setting("tasks.whole_first", False)

PROJECT = "components/pie-js"


def _fresh():
    conftest.fresh_rigcore()                 # and its settings registry pointed at this test's own store


def _mods():
    _fresh()
    return (importlib.import_module("rigcore.scout"), importlib.import_module("rigcore.split"),
            importlib.import_module("rigcore.common.ladder"))


def _git(root, *args):
    got = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-c", "user.email=t@t", "-c", "user.name=t",
                          "-C", str(root)] + list(args), capture_output=True, text=True)
    assert got.returncode == 0, "git %s: %s" % (" ".join(args), got.stderr)
    return got.stdout


def _task(name, files, extra=""):
    return ("---\nid: %s\nproject: %s\nsource: analysis\nseverity: major\nfiles: %s\n%sacceptance: \"it works\"\n"
            "generated_by: test\nproposed_on: 2026-10-04\n---\n\n# %s\n\nSee `renderThing` in `src/a.ts`.\n"
            % (name, PROJECT, files, extra, name))


SMALL = _task("small-1", "src/a.ts")
BIG = _task("big-1", "src/a.ts, src/b.ts, src/c.ts, src/d.ts, src/e.ts")


def _repo(tmp_path, tasks, big=0):
    """A project with five tiny sources; `big` makes src/a.ts that many lines long (the size of the WORK decides small or medium)."""
    root = tmp_path / "projects" / "components" / "pie-js"
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    (root / "src" / "__tests__").mkdir(parents=True)
    for name in "abcde":
        (root / "src" / (name + ".ts")).write_text("export const %s = 1;\nexport function renderThing() {}\n" % name,
                                                   encoding="utf-8")
    if big:
        (root / "src" / "a.ts").write_text("export function renderThing() {}\n" + "export const x = 1;\n" * big, encoding="utf-8")
    (root / "src" / "__tests__" / ".gitkeep").write_text("", encoding="utf-8")
    (root / "package.json").write_text('{"scripts": {"test": "vitest run", "typecheck": "tsc --noEmit"}}\n',
                                       encoding="utf-8")
    (root / "docs" / "TASKS").mkdir(parents=True)
    for task, text in tasks.items():
        (root / "docs" / "TASKS" / (task + ".md")).write_text(text, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "seed")
    return root


def _plan(files, new=(), check="npx vitest run src/__tests__/t.test.ts", lines=60, size="s", assumptions=(), steps=None,
          contradiction=""):
    return {"summary": "do it", "files": list(files), "new_files": list(new), "size": size, "est_lines": lines,
            "risks": ["a risk"], "check": check, "acceptance": "after this it works",
            "steps": ["edit %s" % files[0]] if steps is None else list(steps), "assumptions": list(assumptions),
            "contradiction": contradiction}


SMALL_PLAN = _plan(["src/a.ts"], ["src/__tests__/t.test.ts"])
MEDIUM_PLAN = _plan(["src/a.ts", "src/b.ts", "src/c.ts"], ["src/__tests__/t.test.ts"], lines=500, size="m")
LARGE_PLAN = _plan(["src/a.ts", "src/b.ts", "src/c.ts", "src/d.ts", "src/e.ts"],
                   ["src/__tests__/t.test.ts", "src/__tests__/u.test.ts"], lines=1500, size="l")
ASSUMED_PLAN = _plan(["src/a.ts"], ["src/__tests__/t.test.ts"],
                     assumptions=["Which tariff applies to trial users? -> the free one",
                                  "Is the old price list still valid? -> no, use the new one"])
ONE_ASSUMPTION_PLAN = _plan(["src/a.ts"], ["src/__tests__/t.test.ts"],
                            assumptions=["Which tariff applies to trial users? -> the free one"])
CONTRADICTION = "the task says prices are stored in cents, but src/a.ts and the acceptance line both use whole euros"
CONTRADICTION_PLAN = _plan(["src/a.ts"], ["src/__tests__/t.test.ts"], contradiction=CONTRADICTION)
NO_CHECK_PLAN = _plan(["src/a.ts"], [], check="")

STAGES = {"stages": [
    {"slug": "ab-pair", "title": "ab", "files": ["src/a.ts", "src/b.ts"], "new_files": ["src/__tests__/ab.test.ts"],
     "check": "npx vitest run src/__tests__/ab.test.ts", "acceptance": "ab works", "steps": ["Write ab.test.ts"]},
    {"slug": "cde-trio", "title": "cde", "files": ["src/c.ts", "src/d.ts", "src/e.ts"], "new_files": [],
     "check": "npm run typecheck", "acceptance": "cde works", "steps": ["do cde"]}]}


def _model(*answers):
    """A recorded-fixture model: the n-th call gets the n-th answer (the last repeats)."""
    calls = []

    def complete(system, user):
        calls.append((system, user))
        got = answers[min(len(calls), len(answers)) - 1]
        if isinstance(got, Exception):
            raise got
        return got if isinstance(got, str) else "```json\n%s\n```" % json.dumps(got)
    complete.calls = calls
    return complete


def _run(tmp_path, root, model, task="small-1", write=False, policy=None):
    s, _sp, _l = _mods()
    return s.run_scout(str(root), PROJECT, task, model, str(tmp_path / "projects"), write=write, policy=policy,
                       date="2026-10-04")


def _front(root, task):
    text = (root / "docs" / "TASKS" / (task + ".md")).read_text(encoding="utf-8")
    return yaml.safe_load(text.split("---")[1]), text


# ------------------------------------------------------------------------------------------ routing, by rules

def _validated(plan):
    s, _sp, _l = _mods()
    norm, problems = s.validate(plan, PROJECT, exists=lambda p: "__tests__" not in p, isdir=lambda p: True)
    assert problems == [], problems
    return s, norm


def test_the_routing_rules_small_medium_large_blocked_and_there_is_no_unclear():
    s, norm = _validated(SMALL_PLAN)
    assert s.route(norm, "")[0] == "small"
    s, norm = _validated(MEDIUM_PLAN)
    assert s.route(norm, "")[0] == "medium"
    s, norm = _validated(LARGE_PLAN)
    assert s.route(norm, "")[0] == "large"
    s, norm = _validated(CONTRADICTION_PLAN)
    assert s.route(norm, "")[0] == "blocked" and "contradiction" in s.route(norm, "")[1]
    assert "unclear" not in s.ROUTES and s.ROUTES == ("small", "medium", "large", "blocked")


def test_open_questions_are_assumptions_however_many_and_never_block_a_task(tmp_path):
    s, norm = _validated(ASSUMED_PLAN)                       # two of them: the old rule stopped a task at two
    assert s.route(norm, "")[0] == "small"
    assert norm["assumptions"] == ["Which tariff applies to trial users? -> the free one",
                                   "Is the old price list still valid? -> no, use the new one"]
    root = _repo(tmp_path, {"small-1": SMALL})
    res = _run(tmp_path, root, _model(ASSUMED_PLAN), write=True)
    assert res["route"] == "small" and res["commit"]
    meta, _text = _front(root, "small-1")
    assert meta["assumptions"][0] == "Which tariff applies to trial users? -> the free one" and len(meta["assumptions"]) == 2
    assert not any("Open point" in str(step) for step in meta["steps"])   # no longer a last step the worker answers
    assert "blocked_on" not in meta


def test_a_model_that_still_answers_open_questions_has_them_kept_as_assumptions():
    s, _sp, _l = _mods()
    plan = dict(_plan(["src/a.ts"], []), open_questions=["Which tariff?"])
    norm, problems = s.validate(plan, PROJECT, exists=lambda p: True, isdir=lambda p: True)
    assert problems == [] and norm["assumptions"] == ["Which tariff? -> decide it yourself and say which way in your notes"]


def test_no_check_is_large_with_a_stage_0_unless_the_task_carries_one():
    s, norm = _validated(NO_CHECK_PLAN)
    assert s.needs_check(norm, "") is True
    assert s.route(norm, "") == ("large", "no runnable check - stage 0 makes it")
    assert s.route(norm, "npm test")[0] == "small" and s.needs_check(norm, "npm test") is False
    nothing = dict(NO_CHECK_PLAN, files=[], new_files=[])
    s, norm = _validated(nothing)
    assert s.route(norm, "npm test")[0] == "large" and "no file to touch" in s.route(norm, "npm test")[1]


def test_a_size_word_or_many_lines_alone_move_a_task_up_and_the_thresholds_are_policy():
    s, norm = _validated(_plan(["src/a.ts"], [], check="npm test", lines=700, size="s"))
    assert s.route(norm, "")[0] == "medium"                                   # 700 lines > small_max_lines
    s, norm = _validated(_plan(["src/a.ts"], [], check="npm test", lines=40, size="l"))
    assert s.route(norm, "")[0] == "large"
    s, norm = _validated(SMALL_PLAN)
    tight = dict(s.DEFAULT_POLICY, small_max_files=1)
    assert s.route(norm, "", tight)[0] == "medium"                            # two files now exceed "small"
    loose = dict(s.DEFAULT_POLICY, medium_max_files=1)
    assert s.route(norm, "", loose)[0] == "large"


def test_the_policy_file_overrides_defaults_and_a_broken_one_is_ignored(tmp_path):
    s, _sp, _l = _mods()
    path = tmp_path / "scout-policy.json"
    path.write_text(json.dumps({"scout": {"small_max_files": 1, "small_lane": "bulk", "bogus": 1, "enabled": "no"}}))
    got = s.load_policy(str(path))
    assert got["small_max_files"] == 1 and got["small_lane"] == "bulk" and got["enabled"] is True and "bogus" not in got
    path.write_text("{not json")
    assert s.load_policy(str(path)) == s.DEFAULT_POLICY
    assert s.load_policy(str(tmp_path / "nope.json")) == s.DEFAULT_POLICY


def test_lanes_follow_the_route_and_large_or_blocked_has_none():
    s, _sp, _l = _mods()
    assert s.lane_for("small") == "" and s.lane_for("medium") == "strong"  # small starts on the code lane; a medium task starts on `strong` (owner, 2026-10-21)
    assert s.lane_for("medium", dict(s.DEFAULT_POLICY, medium_lane="reasoning")) == "reasoning"      # a policy file may name another lane
    assert s.lane_for("medium", dict(s.DEFAULT_POLICY, medium_lane="last-chance")) == ""             # ... but never money
    assert s.lane_for("medium", dict(s.DEFAULT_POLICY, medium_lane="plan-paid")) == ""
    assert s.lane_for("large") == "" and s.lane_for("blocked") == ""


# ------------------------------------------------------------------------------------------ the rules on the answer

def test_a_plan_naming_a_missing_file_or_a_foreign_test_is_refused(tmp_path):
    s, _sp, _l = _mods()
    exists = lambda p: p.startswith("src/a")                                   # noqa: E731
    _norm, problems = s.validate(_plan(["src/zzz.ts"]), PROJECT, exists, lambda p: True)
    assert any("src/zzz.ts does not exist" in p for p in problems)
    _norm, problems = s.validate(_plan(["src/a.ts"], [], check="npx vitest run src/__tests__/other.test.ts"),
                                 PROJECT, exists, lambda p: True)
    assert any("neither an existing file nor one of the plan's own files" in p for p in problems)
    _norm, problems = s.validate(_plan(["src/a.ts"], [], check="npx vitest run src/a.spec.ts"), PROJECT, exists,
                                 lambda p: True)
    assert problems == [], "a test that exists and is only run, not edited, is a fine check"
    _norm, problems = s.validate(_plan(["src/a.ts"], [], check="rm -rf /"), PROJECT, exists, lambda p: True)
    assert any("check is not runnable" in p for p in problems)


def test_a_refused_answer_is_redone_once_with_the_refusal_handed_back(tmp_path):
    root = _repo(tmp_path, {"small-1": SMALL})
    model = _model(_plan(["src/ghost.ts"]), SMALL_PLAN)
    res = _run(tmp_path, root, model)
    assert res["status"] == "scouted" and res["attempts"] == 2 and len(model.calls) == 2
    assert "REFUSED BY THE RULES" in model.calls[1][1] and "ghost.ts" in model.calls[1][1]


def test_two_refused_answers_are_invalid_and_write_nothing(tmp_path):
    root = _repo(tmp_path, {"small-1": SMALL})
    res = _run(tmp_path, root, _model("no json at all"), write=True)
    assert res["status"] == "invalid" and "no JSON" in res["why"]
    assert _git(root, "log", "--oneline").count("\n") == 1


def test_a_model_that_cannot_be_asked_is_unavailable_not_a_crash(tmp_path):
    root = _repo(tmp_path, {"small-1": SMALL})
    res = _run(tmp_path, root, _model(RuntimeError("HTTP 503")), write=True)
    assert res["status"] == "unavailable" and "503" in res["why"]


# ------------------------------------------------------------------------------------------ the context

def test_the_context_is_gathered_by_script_with_outline_grep_check_and_test_command(tmp_path):
    root = _repo(tmp_path, {"small-1": SMALL.replace("files: src/a.ts", "files: src/a.ts\ncheck: npm test")})
    model = _model(SMALL_PLAN)
    _run(tmp_path, root, model)
    system, user = model.calls[0]
    assert "TASK FILE small-1" in user and "OUTLINE src/a.ts" in user
    assert "GREP HITS" in user and "renderThing" in user and "src/b.ts:2" in user       # a symbol, found in other files
    assert "THE TASK'S OWN check: npm test" in user
    assert "npm test (the project's `test` script: vitest run)" in user and "npx vitest run <spec file>" in user
    assert "JSON only" in system


def test_the_test_command_is_read_from_the_project_laravel_phpunit_or_node(tmp_path):
    s, _sp, _l = _mods()
    root = tmp_path / "p"
    root.mkdir()
    assert s.project_test_command(str(root)) == ""
    (root / "composer.json").write_text('{"require-dev": {"phpunit/phpunit": "^10"}}', encoding="utf-8")
    assert s.project_test_command(str(root)) == "vendor/bin/phpunit <TestFile.php>"
    (root / "artisan").write_text("", encoding="utf-8")
    assert s.project_test_command(str(root)).startswith("php artisan test")


def test_without_a_known_test_command_the_scout_is_told_to_leave_check_empty(tmp_path):
    root = _repo(tmp_path, {"small-1": SMALL})
    (root / "package.json").unlink()
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "no package")
    model = _model(NO_CHECK_PLAN)
    res = _run(tmp_path, root, model)
    assert "none known - leave `check` empty" in model.calls[0][1]
    assert res["route"] == "large" and res["why"] == "no runnable check - stage 0 makes it"
    assert res["stage0"]["setup"] is True and res["stage0"]["kind"] == "js"      # no package.json: the runner is set up


# ------------------------------------------------------------------------------------------ small and medium

def test_a_small_plan_goes_into_the_task_files_and_steps_check_and_a_fast_lane(tmp_path):
    root = _repo(tmp_path, {"small-1": SMALL})
    res = _run(tmp_path, root, _model(SMALL_PLAN), write=True)
    assert res["route"] == "small" and res["lane"] == "" and res["commit"] and not res.get("commit_error")
    meta, text = _front(root, "small-1")
    assert meta["files"] == "src/a.ts, src/__tests__/t.test.ts"      # worker_brief reads files:, steps:, check:
    assert meta["check"] == "npx vitest run src/__tests__/t.test.ts" and meta["steps"] == ["edit src/a.ts"]
    assert "lane" not in meta and str(meta["scouted"]).startswith("2026-10-04 (small)")
    assert _git(root, "log", "-1", "--format=%s").startswith("scout: plan small-1 as small")
    _s, _sp, ladder = _mods()
    assert ladder.first_rung(text)[0] == "code"                        # a small task starts on the code lane: `fast` is not a room lane


def test_an_authors_own_check_files_and_steps_are_never_overwritten(tmp_path):
    mine = SMALL.replace("files: src/a.ts", "files: src/a.ts\ncheck: npm test\nsteps:\n  - \"my own step\"")
    root = _repo(tmp_path, {"small-1": mine})
    res = _run(tmp_path, root, _model(SMALL_PLAN), write=True)
    meta, _text = _front(root, "small-1")
    assert res["route"] == "small" and meta["check"] == "npm test" and meta["steps"] == ["my own step"]
    assert meta["files"] == "src/a.ts, src/__tests__/t.test.ts"         # theirs kept, the new test file added
    assert "lane" not in meta
    s, _sp, _l = _mods()
    assert s.merge_files("---\nfiles: [a.ts]\n---\n", ["b.ts"]) == "---\nfiles: [a.ts]\n---\n"   # not a plain line


def test_small_or_medium_is_the_size_of_the_work_not_the_number_of_files(tmp_path):
    """The medium plan names three files and guesses 500 lines, but they hold five lines: small, on the code lane. The same plan over a 700-line
    file is medium, and its task file routes it to `strong` as the FIRST rung (owner, 2026-10-21)."""
    root = _repo(tmp_path, {"small-1": SMALL})
    res = _run(tmp_path, root, _model(MEDIUM_PLAN), write=True)
    meta, _text = _front(root, "small-1")
    assert res["route"] == "small" and "lane" not in meta and len(meta["files"].split(", ")) == 4
    assert res["work"]["known"] and res["work"]["lines"] < 20 and not res["work"]["heavy"]


def test_a_medium_plan_over_a_big_file_starts_on_the_strong_lane(tmp_path):
    root = _repo(tmp_path, {"small-1": SMALL}, big=700)
    res = _run(tmp_path, root, _model(MEDIUM_PLAN), write=True)
    meta, text = _front(root, "small-1")
    assert res["route"] == "medium" and res["lane"] == "strong" and meta["lane"] == "strong" and res["work"]["lines"] >= 700
    _s, _sp, ladder = _mods()
    assert ladder.first_rung(text)[0] == "strong"
    assert ladder.first_lane(text, ["code", "strong"])[0] == "strong"
    assert ladder.first_lane(text, ["code"])[0] == "", "a gateway with no strong lane starts it on its own default"


def test_a_heavy_check_adds_to_the_lines_and_an_authors_own_lane_stands(tmp_path):
    s, _sp, ladder = _mods()
    root = _repo(tmp_path, {"small-1": SMALL}, big=400)                     # 401 lines: under the 600 of the policy
    plain = s.work_size(str(root), ["src/a.ts", "src/__tests__/t.test.ts"], "npx vitest run src/__tests__/t.test.ts")
    assert plain["lines"] >= 400 and not plain["heavy"] and s.work_route(plain)[0] == "small"
    heavy = s.work_size(str(root), ["src/a.ts"], "npx vitest run src/__tests__/t.test.ts", tests=["src/__tests__/panel.jsdom.test.ts"])
    assert heavy["heavy"] and heavy["weight"] == heavy["lines"] + 300 and s.work_route(heavy)[0] == "medium", "the path of the test the check runs says it"
    assert s.work_size(str(root), ["src/a.ts"], "npx playwright test e2e/x.spec.ts")["heavy"]
    assert not s.work_size(str(root), ["src/a.ts"], "npx vitest run src/__tests__/t.test.ts")["heavy"], "a pure function, no DOM"
    nothing = s.work_size(str(root), ["src/new-file.ts", "src/__tests__/t.test.ts", "README.md"])
    assert nothing["known"] is False and s.work_route(nothing) == ("", ""), "new files, tests and docs are not the work to change"
    mine = _task("mine-1", "src/a.ts", "lane: code\n")
    assert s.text_route(str(root), mine)[0] == "" and ladder.first_rung(mine)[0] == "code", "an author's lane stands"
    assert s.text_route(str(root), _task("mine-2", "src/a.ts", "check: npx playwright test e2e/x.spec.ts\n"))[0] == "strong"   # 401 lines + a heavy check
    assert s.text_route(str(root), _task("mine-3", "src/a.ts", "check: npx vitest run src/__tests__/t.test.ts\n"))[0] == ""     # 401 lines, a unit check
    # the size is read from `files:` alone: a 401-line file named in the prose, the evidence or a plan is not work to change, and the word "end-to-end" in an
    # acceptance is not a heavy check
    prose = _task("prose-1", "src/b.ts", "check: npx vitest run src/__tests__/t.test.ts\nevidence:\n  - \"`src/a.ts` is the big file\"\n")
    assert s.text_route(str(root), prose + "\n## Plan\n\nchange `src/a.ts` and `src/c.ts`\n") == ("", "")
    wordy = _task("prose-2", "src/a.ts", "check: npx vitest run src/__tests__/t.test.ts\n").replace("it works", "an end-to-end e2e jsdom sentence")
    assert s.text_route(str(root), wordy) == ("", "") and not s.work_route_of(str(root), wordy)[0] == "medium"


def test_a_dry_scout_writes_nothing_but_says_what_it_would(tmp_path):
    root = _repo(tmp_path, {"small-1": SMALL})
    before = _git(root, "rev-parse", "HEAD")
    res = _run(tmp_path, root, _model(SMALL_PLAN), write=False)
    assert res["route"] == "small" and "lane:" not in res["files"]["docs/TASKS/small-1.md"]
    assert _git(root, "rev-parse", "HEAD") == before and _git(root, "status", "--porcelain") == ""


# ------------------------------------------------------------------------------------------ blocked and large

def test_a_real_contradiction_marks_the_task_needs_a_person_and_the_scheduler_refuses_it(tmp_path):
    root = _repo(tmp_path, {"small-1": SMALL})
    res = _run(tmp_path, root, _model(CONTRADICTION_PLAN), write=True)
    assert res["route"] == "blocked" and res["commit"]
    ad = conftest.load_autodispatch(tmp_path, env={"PROJECTS_ROOT": str(tmp_path / "projects")})
    fields, _text = ad.front_matter(str(root / "docs" / "TASKS" / "small-1.md"))
    assert fields["blocked_on"].startswith('needs a person: the task says prices are stored in cents')
    s, _sp, _l = _mods()
    assert "needs a person" in s.blocked_notice(res) and "whole euros" in s.blocked_notice(res)


def test_a_task_with_assumptions_says_them_in_the_owners_word(tmp_path):
    s, _sp, _l = _mods()
    res = {"project": PROJECT, "task": "small-1", "route": "small", "assumptions": ["a -> b", "c -> d"]}
    assert s.assumptions_text(res["assumptions"]) == "Припущення: a -> b; c -> d"
    assert "Припущення: a -> b; c -> d" in s.assumptions_notice(res) and "override" in s.assumptions_notice(res)
    assert s.assumptions_notice(dict(res, assumptions=[])) == ""


def test_a_task_with_no_check_gets_stage_0_make_the_check_whose_own_check_must_only_run(tmp_path):
    root = _repo(tmp_path, {"small-1": SMALL})
    (root / "package.json").unlink()                               # no runner at all
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "no runner")
    scout_model = _model(_plan(["src/a.ts"], [], check="", assumptions=["x -> y"]))
    split_model = _model({"stages": [dict(STAGES["stages"][0], check="npx vitest run src/__tests__/small-1.spec.js",
                                          files=["src/a.ts"], new_files=[])]})
    s, sp, _l = _mods()
    res = s.run_scout(str(root), PROJECT, "small-1", scout_model, str(tmp_path / "projects"), date="2026-10-04")
    assert res["route"] == "large"
    stage0 = res["stage0"]
    assert stage0["slug"] == "make-the-check" and stage0["check_expect"] == "runs"
    assert stage0["spec"] == "src/__tests__/small-1.spec.js"        # next to the code, in __tests__, project convention
    assert stage0["check"] == "npx vitest run src/__tests__/small-1.spec.js"
    assert stage0["new_files"] == ["package.json", "vitest.config.js", "src/__tests__/small-1.spec.js"]
    assert any("vitest" in step and "^1.6.0" in step for step in stage0["steps"])
    assert any("it works" in step and "FAILS" in step for step in stage0["steps"])    # the acceptance line, as a failing test
    assert "stage 0" in s.split_extra(res) and "Assumptions it made" in s.split_extra(res)
    got = sp.run_split(str(root), PROJECT, "small-1", split_model, str(tmp_path / "projects"), write=True, force=True,
                       min_stages=1, extra=s.split_extra(res), first_stage=stage0, assumptions=res["assumptions"],
                       date="2026-10-04")
    assert got["status"] == "split" and got["stages"] == ["small-1-s0-make-the-check", "small-1-s1-ab-pair"]
    zero, _t0 = _front(root, "small-1-s0-make-the-check")
    one, _t1 = _front(root, "small-1-s1-ab-pair")
    assert zero["check_expect"] == "runs" and "depends_on" not in zero and zero["assumptions"] == ["x -> y"]
    assert one["depends_on"] == "small-1-s0-make-the-check" and "check_expect" not in one
    assert one["check"] == stage0["check"], "the later stage is measured by the test stage 0 wrote"
    parent, _tp = _front(root, "small-1")
    assert parent["assumptions"] == ["x -> y"] and parent["blocked_on"].startswith("split into small-1-s0-make-the-check")
    notice = sp.notice(got)
    assert "stage 0 (make the check" in notice and "Припущення: x -> y" in notice


def test_stage_0_follows_the_project_conventions_for_js_and_php(tmp_path):
    s, _sp, _l = _mods()
    plan = {"files": ["src/a.ts"], "new_files": [], "acceptance": "it works", "summary": "s"}
    js = tmp_path / "js"
    (js / "src").mkdir(parents=True)
    (js / "package.json").write_text('{"scripts": {"test": "vitest run"}, "devDependencies": {"vitest": "^1.6.0"}}')
    (js / "tsconfig.json").write_text("{}")
    got = s.make_stage0(str(js), "libs/x", "x-1-task", plan, "---\nacceptance: \"it works\"\n---\n")
    assert got["setup"] is False and got["check"] == "npx vitest run src/__tests__/x-1-task.spec.ts"
    assert got["files"] == [] and got["new_files"] == ["src/__tests__/x-1-task.spec.ts"]
    php = tmp_path / "php"
    (php / "src").mkdir(parents=True)
    (php / "composer.json").write_text('{"autoload": {"psr-4": {"PosterGen\\\\": "src/"}}}')
    got = s.make_stage0(str(php), "components/p", "p-01-warnings", plan, "---\nacceptance: \"no warnings\"\n---\n")
    assert got["kind"] == "php" and got["setup"] is True
    assert got["check"] == "vendor/bin/phpunit tests/Unit/P01WarningsTest.php"
    assert got["files"] == ["composer.json"] and got["new_files"] == ["phpunit.xml", "tests/Unit/P01WarningsTest.php"]
    assert any("phpunit/phpunit" in step and "PosterGen\\\\Tests\\\\" in step for step in got["steps"])
    long_line = "word " * 120
    got = s.make_stage0(str(php), "p-01-warnings", "p-01-warnings", plan, "---\nacceptance: \"%s\"\n---\n" % long_line)
    assert all(len(step) <= 240 for step in got["steps"]), "every step is one short line, the acceptance is shortened"
    assert any(step.endswith('...".') for step in got["steps"]) and got["steps"][-1].startswith("Run `vendor/bin/phpunit")
    assert s._slug_for("foundation-test-14-app-widgets-missing-vitest-and-vite") == "foundation-test-14-app-widgets"
    assert s._slug_for("short-1") == "short-1"
    (php / "artisan").write_text("")
    (php / "composer.json").write_text('{"require-dev": {"phpunit/phpunit": "^10"}}')
    got = s.make_stage0(str(php), "app", "p-01-warnings", plan, "---\n---\n")
    assert got["setup"] is False and got["check"] == "php artisan test tests/Feature/P01WarningsTest.php"


def test_a_large_task_writes_nothing_itself_and_hands_the_splitter_its_reading(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    res = _run(tmp_path, root, _model(LARGE_PLAN), task="big-1", write=True)
    s, _sp, _l = _mods()
    assert res["route"] == "large" and res["lane"] == "" and not res.get("commit")
    assert _git(root, "status", "--porcelain") == "" and _git(root, "log", "--oneline").count("\n") == 1
    extra = s.split_extra(res)
    assert "judged it large" in extra and "src/e.ts" in extra and "a risk" in extra


# ------------------------------------------------------------------------------------------ the call site

def _ad(tmp_path, env=None):
    panel = tmp_path / "panel-state"
    panel.mkdir(exist_ok=True)
    full = {"PROJECTS_ROOT": str(tmp_path / "projects"), "PANEL_STATE": str(panel)}
    full.update(env or {})
    ad = conftest.load_autodispatch(tmp_path, env=full)
    _fresh()
    ad.rig_split = importlib.import_module("rigcore.split")
    ad.rig_scout = importlib.import_module("rigcore.scout")
    ad.SPLIT_KEY_FILE = str(tmp_path / "no-key")
    ad.told = []
    ad.tell = lambda text, **kw: ad.told.append((text, kw)) or True
    return ad


def _cands(*tasks):
    return [((i,), PROJECT, {"id": t, "severity": "major"}) for i, t in enumerate(tasks)]


def test_the_scheduler_scouts_a_small_task_dispatches_it_and_asks_the_model_once(tmp_path):
    root = _repo(tmp_path, {"small-1": SMALL})
    ad = _ad(tmp_path)
    model = _model(SMALL_PLAN)
    ad.scout_complete_for = lambda task: model
    state = {}
    picked = ad.pick_after_split(_cands("small-1"), state, True)
    assert picked[2]["id"] == "small-1" and len(model.calls) == 1
    assert state["scout"]["small-1"]["route"] == "small" and state["scout"]["small-1"]["lane"] == ""
    meta, _text = _front(root, "small-1")
    assert "lane" not in meta and "steps" in meta
    record = json.load(open(state["scout"]["small-1"]["record"], encoding="utf-8"))
    assert record["role"] == "scout" and record["route"] == "small" and record["model_lane"] == ""
    assert record["plan"]["files"] == ["src/a.ts"] and record["estimate"]["files"] == 2 and record["elapsed_s"] >= 0
    # the result is cached: the next tick does not ask again
    assert ad.pick_after_split(_cands("small-1"), state, True)[2]["id"] == "small-1" and len(model.calls) == 1


def test_a_plan_stays_valid_across_commits_elsewhere_and_expires_when_its_files_change(tmp_path):
    root = _repo(tmp_path, {"small-1": SMALL})
    ad = _ad(tmp_path)
    model = _model(SMALL_PLAN)
    ad.scout_complete_for = lambda task: model
    state = {}
    ad.pick_after_split(_cands("small-1"), state, True)
    (root / "README.md").write_text("elsewhere\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "elsewhere")
    ad.pick_after_split(_cands("small-1"), state, True)
    assert len(model.calls) == 1, "a commit that touches none of the plan's files keeps the plan"
    (root / "src" / "a.ts").write_text("export const a = 2;\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "touch the planned file")
    ad.pick_after_split(_cands("small-1"), state, True)
    assert len(model.calls) == 2, "the base moved under the plan: scouted again"


def test_a_blocked_task_is_not_dispatched_and_a_person_is_told_urgently(tmp_path):
    _repo(tmp_path, {"small-1": SMALL, "small-2": SMALL.replace("small-1", "small-2")})
    ad = _ad(tmp_path)
    ad.scout_complete_for = lambda task: _model(CONTRADICTION_PLAN) if task == "small-1" else _model(SMALL_PLAN)
    state = {}
    picked = ad.pick_after_split(_cands("small-1", "small-2"), state, True)
    assert state["scout"]["small-1"]["route"] == "blocked"
    assert len(ad.told) == 1 and "needs a person" in ad.told[0][0] and ad.told[0][1]["urgent"] is True
    assert "whole euros" in ad.told[0][0]
    assert picked is None, "one planning call per tick: the next task waits for the next tick"
    assert ad.pick_after_split(_cands("small-2"), state, True)[2]["id"] == "small-2"


def test_assumptions_are_told_once_in_the_notice_and_never_stop_the_dispatch(tmp_path):
    root = _repo(tmp_path, {"small-1": SMALL})
    ad = _ad(tmp_path)
    ad.scout_complete_for = lambda task: _model(ASSUMED_PLAN)
    state = {}
    assert ad.pick_after_split(_cands("small-1"), state, True)[2]["id"] == "small-1"
    assert len(ad.told) == 1 and "Припущення: Which tariff applies to trial users? -> the free one" in ad.told[0][0]
    assert ad.told[0][1]["urgent"] is False and state["scout"]["small-1"]["assumptions"][0].startswith("Which tariff")
    assert "blocked_on" not in _front(root, "small-1")[0]


def test_an_old_unclear_entry_in_the_state_is_planned_again_not_trusted(tmp_path):
    _repo(tmp_path, {"small-1": SMALL})
    ad = _ad(tmp_path)
    model = _model(SMALL_PLAN)
    ad.scout_complete_for = lambda task: model
    head = _git(tmp_path / "projects" / "components" / "pie-js", "rev-parse", "HEAD").strip()
    state = {"scout": {"small-1": {"status": "scouted", "route": "unclear", "at": time.time(), "project": PROJECT,
                                   "base": head, "files": []}}}
    assert ad.pick_after_split(_cands("small-1"), state, True)[2]["id"] == "small-1"
    assert len(model.calls) == 1 and state["scout"]["small-1"]["route"] == "small"


def test_a_contradiction_nobody_answered_is_told_again_after_the_policy_days(tmp_path):
    _repo(tmp_path, {"small-1": SMALL})
    ad = _ad(tmp_path)
    ad.scout_complete_for = lambda task: _model(CONTRADICTION_PLAN)
    state = {}
    ad.pick_after_split(_cands("small-1"), state, True)
    assert len(ad.told) == 1
    ad.scout_reminders(state, ad.rig_scout.load_policy(""))
    assert len(ad.told) == 1, "not yet"
    state["scout"]["small-1"]["at"] = time.time() - 4 * 86400
    ad.scout_reminders(state, ad.rig_scout.load_policy(""))
    assert len(ad.told) == 2 and "still waiting for a person" in ad.told[1][0]


def test_the_stages_after_stage_0_may_use_what_stage_0_creates_its_directory_its_test_and_its_class(tmp_path):
    root = _repo(tmp_path, {"small-1": SMALL})
    _s, sp, _l = _mods()
    stage0 = {"slug": "make-the-check", "title": "make the check", "files": [], "new_files": ["tests/Unit/NewTest.php"],
              "check": "vendor/bin/phpunit tests/Unit/NewTest.php", "check_expect": "runs", "acceptance": "a",
              "steps": ["write it"], "spec": "tests/Unit/NewTest.php"}
    stage = {"slug": "the-work", "title": "w", "files": ["src/a.ts", "tests/Unit/NewTest.php"],
             "new_files": ["tests/Unit/OtherTest.php"], "check": "vendor/bin/phpunit tests/Unit/NewTest.php",
             "acceptance": "done", "steps": ["do it"]}
    ok = sp.run_split(str(root), "kontrl", "small-1", _model({"stages": [stage]}), str(tmp_path / "projects"),
                      force=True, min_stages=1, first_stage=stage0)      # a phpunit check is for an application
    assert ok["status"] == "split", ok.get("why")                  # tests/Unit is new at the root, NewTest is stage 0's
    last = ok["files"]["docs/TASKS/small-1-s1-the-work.md"]
    assert "check: vendor/bin/phpunit tests/Unit/NewTest.php" in last and "depends_on: small-1-s0-make-the-check" in last
    # without stage 0 the very same answer is refused: the directory and the file do not exist
    bad = sp.run_split(str(root), PROJECT, "small-1", _model({"stages": [stage]}), str(tmp_path / "projects"),
                       force=True, min_stages=1)
    assert bad["status"] == "person" and "does not exist" in bad["why"]


def test_the_scheduler_splits_a_task_with_no_check_into_stage_0_and_the_rest(tmp_path):
    root = _repo(tmp_path, {"small-1": SMALL})
    ad = _ad(tmp_path)
    scout_model = _model(_plan(["src/a.ts"], [], check="", assumptions=["x -> y"]))
    split_model = _model({"stages": [dict(STAGES["stages"][0], files=["src/a.ts"], new_files=[],
                                          check="npx vitest run src/__tests__/small-1.spec.js")]})
    ad.scout_complete_for = lambda task: scout_model
    ad.split_complete_for = lambda task: split_model
    state = {}
    assert ad.pick_after_split(_cands("small-1"), state, True) is None, "stage 0 is the next tick's candidate"
    assert state["scout"]["small-1"]["route"] == "large" and state["scout"]["small-1"]["stage0"]["slug"] == "make-the-check"
    assert state["split"]["small-1"]["status"] == "split"
    assert state["split"]["small-1"]["stages"][0] == "small-1-s0-make-the-check"
    names = os.listdir(str(root / "docs" / "TASKS"))
    assert "small-1-s0-make-the-check.md" in names and "small-1-s1-ab-pair.md" in names
    assert any("stage 0 (make the check" in n[0] and "Припущення: x -> y" in n[0] for n in ad.told)
    record = json.load(open(state["split"]["small-1"]["record"], encoding="utf-8"))
    assert [s["id"] for s in record["stages"]] == ["small-1-s0-make-the-check", "small-1-s1-ab-pair"]


def test_a_large_task_goes_to_the_splitter_forced_with_the_scouts_reading(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    ad = _ad(tmp_path)
    scout_model, split_model = _model(LARGE_PLAN), _model(STAGES)
    ad.scout_complete_for = lambda task: scout_model
    ad.split_complete_for = lambda task: split_model
    state = {}
    assert ad.pick_after_split(_cands("big-1"), state, True) is None, "stages are the next tick's candidates"
    assert len(scout_model.calls) == 1 and len(split_model.calls) == 1
    assert "A scout read this task and judged it large" in split_model.calls[0][1]
    assert state["split"]["big-1"]["status"] == "split" and len(state["split"]["big-1"]["stages"]) == 2
    assert any(n.startswith("big-1-s") for n in os.listdir(str(root / "docs" / "TASKS")))
    record = json.load(open(state["split"]["big-1"]["record"], encoding="utf-8"))
    assert record["role"] == "scout" and record["route"] == "large" and len(record["stages"]) == 2
    assert record["scout"]["why"]


def test_a_task_the_old_rules_call_small_is_still_scouted_and_a_failed_scout_changes_nothing(tmp_path):
    _repo(tmp_path, {"small-1": SMALL, "big-1": BIG})
    ad = _ad(tmp_path)
    down = _model(RuntimeError("503"))
    ad.scout_complete_for = lambda task: down
    ad.split_complete_for = lambda task: _model(STAGES)
    state = {}
    # the scout could not answer: the splitter's own rules decide, exactly as before the scout existed
    assert ad.pick_after_split(_cands("big-1", "small-1"), state, True) is None, "small-1 waits: one planning call"
    assert state["scout"]["big-1"]["status"] == "unavailable" and state["split"]["big-1"]["status"] == "split"
    assert ad.pick_after_split(_cands("small-1"), state, True)[2]["id"] == "small-1"
    assert state["scout"]["small-1"]["status"] == "unavailable"
    n = len(down.calls)
    assert ad.pick_after_split(_cands("small-1"), state, True)[2]["id"] == "small-1"
    assert len(down.calls) == n, "inside the retry window the scout is not asked again"


def test_a_dry_run_asks_no_model_and_says_it_would_scout(tmp_path, capsys):
    _repo(tmp_path, {"small-1": SMALL})
    ad = _ad(tmp_path)

    def boom(task):
        raise AssertionError("a dry run must not call the model")
    ad.scout_complete_for = boom
    ad.split_complete_for = boom
    assert ad.pick_after_split(_cands("small-1"), {}, False)[2]["id"] == "small-1"
    assert "DRY RUN" in capsys.readouterr().out


def test_scout_off_or_missing_changes_nothing(tmp_path):
    _repo(tmp_path, {"small-1": SMALL})
    ad = _ad(tmp_path, env={"AUTODISPATCH_SCOUT": "off"})
    ad.scout_complete_for = lambda task: (_ for _ in ()).throw(AssertionError("no scout call expected"))
    assert ad.pick_after_split(_cands("small-1"), {}, True)[2]["id"] == "small-1"
    ad = _ad(tmp_path)
    ad.rig_scout = None
    assert ad.pick_after_split(_cands("small-1"), {}, True)[2]["id"] == "small-1"


def test_the_scout_calls_the_lead_lane_with_its_own_caller_name(tmp_path):
    ad = _ad(tmp_path)
    seen = {}

    def fake(url, key, system, user, **kw):
        seen.update(kw)
        return "{}"
    ad.rig_split.gateway_complete = fake
    ad.scout_complete_for("small-1")("sys", "usr")
    assert seen["caller"] == "lead-scout" and seen["task"] == "small-1" and "lane" not in seen
    assert ad.rig_split.LANE == "lead"


def test_the_scout_dry_cli_prints_plan_route_and_time_and_writes_nothing(tmp_path, capsys):
    root = _repo(tmp_path, {"small-1": SMALL}, big=700)
    ad = _ad(tmp_path)
    ad.scout_complete_for = lambda task: _model(MEDIUM_PLAN)
    assert ad.scout_dry_run(PROJECT, "small-1") == 0
    out = capsys.readouterr().out
    assert "route: medium" in out and "lane: strong" in out and '"est_lines": 500' in out
    assert _git(root, "status", "--porcelain") == ""


# ------------------------------------------------------------------------------------------ the routed lane

def test_a_routed_lane_is_read_from_the_front_matter_and_money_lanes_are_never_routed():
    _s, _sp, ladder = _mods()
    assert ladder.routed_lane("---\nlane: fast\n---\nx") == "fast"
    assert ladder.routed_lane("---\nlane: plan-paid\n---\nx") == ""
    assert ladder.routed_lane("---\nlane: last-chance\n---\nx") == ""
    assert ladder.routed_lane("---\nlane: lead\n---\nx") == ""
    assert ladder.routed_lane("---\nlane: ../etc\n---\nx") == ""
    assert ladder.routed_lane("no front matter\nlane: fast") == ""
    assert ladder.first_rung("---\nlane: fast\nsize: large\n---\nx")[0] == "fast"
    assert ladder.first_rung("---\nsize: large\n---\nx")[0] == "code"              # a large task is split, never started on strong
