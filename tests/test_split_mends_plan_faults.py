"""rig-dispatch-2026-10-25-a-mendable-plan-fault-sends-the-split-to-a-person.

Five tasks sat on `wants a split by a person` for faults the rig can mend itself (an absent file a step creates, slugs, `npm run <script> -- <spec>`)
or that are the runner's own limit (an npm script outside its list). `repair_plan` mends the first three before the model is asked again; a plan
refused only for the runner's npm limit is a `rig_gap` naming the script; a rule refusal gets two redos; the prompt lists the allowed check forms.

Tier 1: real git repositories in tmp_path and a fake model, no network, no runner.
"""
import copy
import importlib
import json

from test_task_split import BIG, GOOD, PROJECT, _answers, _model, _plan, _repo, _run, _split

SPEC = "src/__tests__/ab.test.ts"


def _measure():
    _split()                                   # a fresh rigcore first: the same modules the splitter holds
    return importlib.import_module("rigcore.common.measure")


def _scripts(root, **scripts):
    """The checkout's package.json with `scripts` added to the fixture's (vitest is a dependency, so `npm test` and the spec forms run)."""
    pkg = {"scripts": dict({"test": "vitest run", "typecheck": "tsc --noEmit"}, **scripts), "devDependencies": {"vitest": "1"}}
    (root / "package.json").write_text(json.dumps(pkg), encoding="utf-8")


def _first(**changes):
    """GOOD with stage 1 changed."""
    plan = copy.deepcopy(GOOD)
    plan["stages"][0].update(changes)
    return plan


# ------------------------------------------------------------------------------------------ mend 1: an absent file a step creates

def test_an_absent_file_in_an_existing_directory_that_a_step_creates_moves_to_new_files(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    plan = _first(files=["src/a.ts", "src/mask.ts"], new_files=[SPEC], steps=["Create src/mask.ts exporting mask", "Use mask in src/a.ts"])
    model = _model(plan)
    res = _run(tmp_path, root, model)
    stage = res["plan"]["stages"][0]
    assert res["status"] == "split" and len(model.calls) == 1, res.get("why")
    assert stage["files"] == ["src/a.ts"] and sorted(stage["new_files"]) == [SPEC, "src/mask.ts"]
    assert any("ab.test.ts" in step for step in stage["steps"])              # the spec got its write step in the same mend


def test_an_absent_file_that_no_step_names_is_still_refused(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    plan = _first(files=["src/a.ts", "src/mask.ts"], new_files=[SPEC], steps=["Change a"])
    model = _model(plan)
    res = _run(tmp_path, root, model)
    assert res["status"] == "person" and "src/mask.ts does not exist" in res["why"]


def test_an_absent_file_in_a_missing_directory_is_not_mended(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    plan = _first(files=["src/a.ts", "nowhere/mask.ts"], new_files=[SPEC], steps=["Create nowhere/mask.ts", "Change a"])
    res = _run(tmp_path, root, _model(plan))
    assert res["status"] == "person" and "nowhere/mask.ts does not exist" in res["why"]


# ------------------------------------------------------------------------------------------ mend 2: slugs

def test_long_and_repeated_slugs_are_shortened_and_made_unique(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    plan = copy.deepcopy(GOOD)
    plan["stages"][1]["slug"] = "ab-pair"                                          # repeated
    plan["stages"][2]["slug"] = "e-alone-" + "a-very-long-name-" * 4              # too long
    model = _model(plan)
    res = _run(tmp_path, root, model)
    slugs = [s["slug"] for s in res["plan"]["stages"]]
    assert res["status"] == "split" and len(model.calls) == 1, res.get("why")
    assert slugs[0] == "ab-pair" and slugs[1] == "ab-pair-2" and len(set(slugs)) == 3
    assert all(_split()._SLUG.match(slug) for slug in slugs), slugs


def test_a_slug_that_is_not_kebab_case_or_too_short_is_rewritten():
    s = _split()
    stages = [{"slug": "Add The Mask!"}, {"slug": "x"}, {"slug": 7}]
    got = [stage["slug"] for stage in s._fix_slugs(stages, {1, 2, 3})]
    assert got == ["add-the-mask", "stage-2", "stage-3"]


# ------------------------------------------------------------------------------------------ mend 3: npm run <script> -- <spec>

def test_npm_run_with_a_spec_becomes_the_direct_form_when_the_script_is_plain_vitest(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    _scripts(root, **{"test:unit": "vitest run"})
    model = _model(_first(check="npm run test:unit -- %s" % SPEC))
    res = _run(tmp_path, root, model)
    assert res["status"] == "split" and len(model.calls) == 1, res.get("why")
    assert res["plan"]["stages"][0]["check"] == "npx vitest run " + SPEC


def test_direct_check_forms_and_what_it_leaves_alone():
    plan = _plan()
    scripts = {"test": "vitest", "test:unit": "vitest run", "e2e": "playwright test", "test:ci": "vitest run --coverage", "lint": "eslint ."}
    assert plan.direct_check("npm run test:unit -- a.test.ts", scripts) == "npx vitest run a.test.ts"
    assert plan.direct_check("npm test -- a.test.ts b.test.ts", scripts) == "npx vitest run a.test.ts b.test.ts"
    assert plan.direct_check("npm run test:unit a.test.ts --silent", scripts) == "npx vitest run a.test.ts"
    assert plan.direct_check("npm run e2e -- e2e/a.spec.ts", scripts) == "npx playwright test e2e/a.spec.ts"
    assert plan.direct_check("npx vitest run a.test.ts && npm run test:unit -- b.test.ts", scripts) == "npx vitest run a.test.ts && npx vitest run b.test.ts"
    for kept in ("npm run test:ci -- a.test.ts",                  # not a plain runner command: flags would be lost
                 "npm run lint -- src",                           # not a test runner
                 "npm run nope -- a.test.ts",                     # no such script
                 "npm run e2e -- a.spec.ts b.spec.ts",            # playwright is one spec
                 "npm run test:unit -- ../secret.test.ts",        # an unsafe argument
                 "npm run test:unit",                             # nothing to pass on: the runner takes it as it is
                 "npm run typecheck && npm test"):
        assert plan.direct_check(kept, scripts) == kept, kept
    assert plan.direct_check("npm run test:unit -- a.test.ts", {}) == "npm run test:unit -- a.test.ts"


# ------------------------------------------------------------------------------------------ the runner's allowlist is a rig gap

def _gap_run(tmp_path, check, **scripts):
    root = _repo(tmp_path, {"big-1": BIG})
    _scripts(root, **scripts)
    model = _model(_first(check=check))
    return _run(tmp_path, root, model), model


def test_a_script_outside_the_runners_list_is_a_rig_gap_naming_the_script(tmp_path):
    res, model = _gap_run(tmp_path, "npm run docs:check", **{"docs:check": "node scripts/docs.js"})
    assert res["status"] == "rig_gap" and res["gap"]["verb"] == "npm docs:check" and res["gap"]["project"] == PROJECT
    assert "docs:check" in res["why"] and len(model.calls) == 3
    assert _measure().gap_open(res["gap"]) is True


def test_npm_arguments_that_cannot_be_mended_are_a_rig_gap_naming_the_script(tmp_path):
    res, _model_ = _gap_run(tmp_path, "npm run test:e2e -- %s" % SPEC, **{"test:e2e": "node run-e2e.js"})
    assert res["status"] == "rig_gap" and "test:e2e" in res["why"] and "arguments" in res["gap"]["verb"]
    assert "test:e2e" in _split().notice(res)


def test_a_gap_closes_when_the_runner_takes_the_line():
    measure = _measure()
    gap = measure.npm_gap("npm run docs:check", PROJECT)
    assert gap and measure.gap_open(gap) is True
    assert measure.gap_open(dict(gap, cmd="npm test")) is False
    assert measure.npm_gap("npm test", PROJECT) is None and measure.npm_gap("npx vitest run a.test.ts", PROJECT) is None
    assert measure.npm_gap("npm run docs:check | tee out", PROJECT) is None             # a syntax refusal is not the runner's limit


def test_a_gap_beside_another_fault_is_not_a_rig_gap(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    plan = _first(check="npm run docs:check", files=["src/a.ts", "src/b.ts", "src/c.ts", "src/d.ts"])
    res = _run(tmp_path, root, _model(plan))
    assert res["status"] == "person" and "touches" in res["why"]


# ------------------------------------------------------------------------------------------ two redos, each with what is still wrong

def test_a_rule_refusal_gets_two_redos_and_each_carries_the_problems(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    bad = _first(files=["src/a.ts", "src/b.ts", "src/c.ts", "src/d.ts"])
    first, other = _answers(json.dumps(bad), json.dumps(bad), json.dumps(GOOD)), _answers()
    res = _split().run_split(str(root), PROJECT, "big-1", first, str(tmp_path / "projects"), write=False, date="2026-10-25", complete_alt=other)
    assert res["status"] == "split" and res["attempts"] == 3 and other.asked == []
    assert "REFUSED" not in first.asked[0]
    assert all("REFUSED BY THE RULES" in ask and "touches 5 files" in ask for ask in first.asked[1:])


def test_a_mended_plan_is_not_asked_again_but_the_remaining_problems_are_handed_back(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    plan = _first(slug="ab-pair", files=["src/a.ts", "src/mask.ts", "src/b.ts", "src/c.ts"], steps=["Create src/mask.ts", "Edit a"])
    model = _model(plan)
    res = _run(tmp_path, root, model)
    assert res["status"] == "person" and len(model.calls) == 3
    assert "touches" in model.calls[1][1] and "touches" in model.calls[2][1]
    assert "does not exist" not in model.calls[1][1], "the mended fault is not handed back"


# ------------------------------------------------------------------------------------------ the prompt says the allowed forms

def test_the_prompt_lists_the_allowed_check_forms_from_the_runners_own_constants():
    s, plan = _split(), _plan()
    system, user = s.build_messages("t", PROJECT, {"text": "x"})
    for script in plan.NPM_SCRIPTS:
        assert script in system and script in user, script
    for form in ("npx vitest run <spec file>", "npx playwright test <spec file>", "npm run <script> -- <spec>"):
        assert form in system and form in user, form
    app_user = s.build_messages("t", "kontrl", {"text": "x"})[1]
    assert all(script in app_user for script in plan.NPM_SCRIPTS) and "php artisan test <TestFile.php>" in app_user


def test_the_scouts_prompt_says_the_same_forms():
    _split()
    scout = importlib.import_module("rigcore.scout")
    assert scout._split.NPM_FORMS in scout.SYSTEM and scout._split.SPEC_FORMS in scout.SYSTEM
