"""rig-prompts-2026-10-04-done-when-names-a-check-the-room-cannot-run.

DONE WHEN printed the task's shell `check:` ("`php artisan test ...` passes. Run it yourself") into a sandbox with
no php (41 `php: not found` in 91 rooms), and `npx vitest run ... && npm run typecheck` into a `lib` room whose
ServerKit list had no `run_unit_spec`. The gate runs the same line as ServerKit calls (`checkplan.plan_check`).

Now DONE WHEN is those calls, with `app` and `worktree`, every one of them in the room's profile; the outcome tool
(v2) defines `done` by them; the splitter writes no step the rig does itself and no check the room cannot run.
"""
import io
import json
import os
import re

import conftest

import rigcore.common.checkplan as checkplan
import rigcore.common.measure as measure
import rigcore.common.prompts as prompts

PROFILES = json.load(io.open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "etc-openhands",
                                          "worker-tool-profiles.json"), encoding="utf-8"))
# check: lines of the live task files on 109 the 2026-10-04 review quoted, and the shapes the splitter writes
LIVE_CHECKS = {
    "kontrl": ["php artisan test tests/Feature/Panel/TariffCheckoutContractTest.php",
               "vendor/bin/phpunit tests/Unit/MoneyTest.php", "npm run build"],
    "components/pie-js": ["npx vitest run packages/core/src/__tests__/assets.test.ts && npm run typecheck",
                          "npm test", "npm run lint"],
}


def _profile_for(project):
    return "lib" if checkplan.is_library(project) else "app"


def test_done_when_is_the_gates_own_calls_with_app_and_worktree():
    text = prompts.done_when(LIVE_CHECKS["components/pie-js"][0], "", app="pie-js", worktree="0877cd56")
    assert text.splitlines()[:3] == [
        "DONE WHEN: these calls are green:",
        '  run_unit_spec(app="pie-js", spec="packages/core/src/__tests__/assets.test.ts", worktree="0877cd56")',
        '  run_npm_script(app="pie-js", script="typecheck", worktree="0877cd56")']
    php = prompts.done_when(LIVE_CHECKS["kontrl"][0], "", app="kontrl", worktree="8d7a5ef7")
    assert 'run_tests(app="kontrl", filter="TariffCheckoutContractTest", worktree="8d7a5ef7")' in php
    assert "php artisan" not in php and "npx" not in php


def test_every_call_a_live_check_names_is_in_that_rooms_profile():
    for project, checks in LIVE_CHECKS.items():
        have = set(PROFILES["profiles"][_profile_for(project)]["serverkit"])
        for check in checks:
            bad = measure.unmeasurable(check, project)
            assert bad is None, (project, check, bad)
            for tool in prompts.check_tools(check):
                assert tool in have, (project, check, tool)
            for line in prompts.done_when(check, "", app="a", worktree="k").splitlines()[1:]:
                if "(" in line:
                    assert 'app="a"' in line and 'worktree="k"' in line, line


def test_a_playwright_check_is_measurable_for_a_component_that_has_a_playwright_config(tmp_path):
    assert "run_e2e" in PROFILES["profiles"]["lib"]["serverkit"]
    spec = "npx playwright test packages/element/e2e/x.spec.ts"
    steps, _why = checkplan.plan_check(spec)
    assert [(s["tool"], s["args"]) for s in steps] == [("run_e2e", {"spec": "packages/element/e2e/x.spec.ts"})]
    (tmp_path / "packages" / "element").mkdir(parents=True)
    (tmp_path / "package.json").write_text('{"devDependencies": {"@playwright/test": "1"}}', encoding="utf-8")
    (tmp_path / "packages" / "element" / "playwright.config.ts").write_text("export default {};", encoding="utf-8")
    facts = measure.runner_facts(str(tmp_path))
    assert facts["pw_config"] is True
    assert measure.unmeasurable(spec, "components/pie-js", facts) is None
    assert measure.unmeasurable(spec, "components/pie-js") is None            # nothing known about the checkout: nothing refused
    assert measure.unmeasurable("npx playwright test e2e/x.spec.ts", "kontrl") is None


def test_a_mobile_playwright_check_is_refused_for_a_component():
    for line in ("npx playwright test e2e/mobile.spec.ts", "npx playwright test e2e/panels-mobile.spec.ts",
                 "npx playwright test e2e/tablet-layout.spec.ts", "npx playwright test --project=mobile e2e/x.spec.ts",
                 "npx playwright test --project Phone e2e/x.spec.ts"):
        bad = measure.unmeasurable(line, "components/pie-js")
        assert bad and bad[0] == "no_runner" and ("mobile" in bad[1]), (line, bad)
    assert checkplan.is_mobile_name("Mobile") and checkplan.is_mobile_name("e2e/my-phone.spec.ts") and not checkplan.is_mobile_name("desktop")


def test_a_playwright_check_is_refused_for_a_component_with_no_playwright_config(tmp_path):
    (tmp_path / "package.json").write_text('{"devDependencies": {"@playwright/test": "1"}}', encoding="utf-8")
    (tmp_path / "node_modules" / "x").mkdir(parents=True)
    (tmp_path / "node_modules" / "x" / "playwright.config.ts").write_text("", encoding="utf-8")     # a dependency's, not the project's
    facts = measure.runner_facts(str(tmp_path))
    assert facts["pw_config"] is False
    bad = measure.unmeasurable("npx playwright test e2e/x.spec.ts", "components/pie-js", facts)
    assert bad and bad[0] == "runner_absent" and "Playwright config" in bad[1]


def test_an_acceptance_only_task_gets_the_fallback():
    text = prompts.done_when("", "the page shows the price", app="vicus", worktree="k")
    assert text.startswith('DONE WHEN: this is true: "the page shows the price".')
    assert "acceptance_quote" in text


def test_the_outcome_tool_is_v2_defined_by_done_when_and_v1_is_still_read():
    import rigcore.outcome as outcome
    assert outcome.OUTCOME_TOOL == "submit_task_outcome_v2" == prompts.OUTCOME_TOOL_NAME
    assert outcome.OUTCOME_TOOL_NAMES == ("submit_task_outcome_v2", "submit_task_outcome_v1")
    spec = json.dumps(outcome.OUTCOME_TOOL_SPEC)
    assert "every DONE WHEN call is green" in spec and "two different attempts failed" in spec
    assert "refused and counts as a failed round" in spec
    for name in outcome.OUTCOME_TOOL_NAMES:
        ev = {"kind": "ActionEvent", "tool_name": name, "action": {"state": "done", "acceptance_quote": "q"}}
        assert outcome.outcome_tool_call(ev)[0] == "done"


def test_the_splitter_refuses_steps_the_rig_does_and_allows_one_step():
    import rigcore.split as split
    assert "1-%d steps" % split.MAX_STEPS in split.SYSTEM and "2-%d" % split.MAX_STEPS not in split.SYSTEM
    assert "never a step that commits" in split.SYSTEM
    stage = {"slug": "add-event", "title": "t", "files": ["src/a.ts"], "new_files": ["src/__tests__/a.test.ts"],
             "check": "npx vitest run src/__tests__/a.test.ts", "acceptance": "x", "steps": ["Edit src/a.ts.", "Write a.test.ts."]}
    plan = {"stages": [stage, dict(stage, slug="emit-event")]}
    exists = lambda p: p == "src/a.ts"                                  # noqa: E731
    isdir = lambda p: p in ("src", "src/__tests__")                     # noqa: E731
    assert split.validate_plan(plan, "components/pie-js", [], exists, isdir) == []
    bad = {"stages": [dict(stage, steps=["Edit src/a.ts.", "Run `git commit -am wip`."]),
                      dict(stage, slug="emit-event", steps=["Run php artisan test in the terminal."])]}
    problems = split.validate_plan(bad, "components/pie-js", [], exists, isdir)
    assert any("git commit" in p for p in problems) and any("php artisan" in p for p in problems)
    _system, user = split.build_messages("t", "components/pie-js", {"text": "x"})
    assert "CHECK RUNNERS FOR components/pie-js: `npm test`" in user and "php artisan" not in user.split("\n\n")[1]


# ---- tier 1 (docs/research/2026-10-14-library-changes-proven-on-consumers.md, 2(d) items 1, 2 and 4) ----
# Every tool and every `app=` a room is shown must be one it can use. No host, no model: the texts the rig renders, the skill text a
# worker profile keeps, and a corpus of real acceptances, against the profile `dispatch.profile_for` chooses (the task file's `tools:`
# included), never a copy of its rules.
import rigcore.dispatch as dispatch
import rigcore.review.brief as brief

SERVER_TEXT = io.open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "serverkit-mcp", "server.py"), encoding="utf-8").read()
ALL_TOOLS = set(re.findall(r"@mcp\.tool\(\)\s+def (\w+)\(", SERVER_TEXT))
SKILLS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "openhands-canvas", "skills")
CORPUS = json.load(io.open(os.path.join(conftest.REPO_ROOT, "tests", "fixtures", "library-acceptances.json"), encoding="utf-8"))["entries"]
_ANY = "|".join(sorted(ALL_TOOLS, key=len, reverse=True))
_NAME = re.compile(r"(?<![A-Za-z0-9])(?:serverkit[_.])?(%s)(?![A-Za-z0-9_])" % _ANY)
_CALL = re.compile(r"(?<![A-Za-z0-9])serverkit[_ ](%s)(?![A-Za-z0-9_])|(?<![A-Za-z0-9_])(%s)\s*(?:\(|app=)" % (_ANY, _ANY))
_APP = re.compile(r"\bapp\s*=\s*[\"']?(<[^>]*>|[\w@./-]+)")


def _profile_tools(project, tools=""):
    """The ServerKit tools of the room's profile as the rig chooses it, or None for a profile with no narrowed list."""
    chosen = dispatch.profile_for("task", project, {"tools": tools}, table=PROFILES)[0]
    for row in PROFILES["profiles"].values():
        if row["canvas_profile"] == chosen:
            return set(row["serverkit"])
    return None


def _violations(project, text, tools="", calls_only=False):
    """`tool:<name>` for a ServerKit tool the text names that the room's profile lacks, `app:<name>` for an app= that is not the room's
    own project. `calls_only` (a skill text, which lists tools in prose) reads only the call forms."""
    have = _profile_tools(project, tools)
    if calls_only:
        named = {a or b for a, b in _CALL.findall(text)}
    else:
        named = set(_NAME.findall(text))
        for span in re.findall(r"`([^`]+)`", text):
            named |= set(s["tool"] for s in checkplan.plan_check(span)[0])
        if re.search(r"\be2e\b|playwright|end-to-end", text, re.I):
            named.add("run_e2e")
    out = {"tool:" + t for t in named if have is not None and t not in have}
    own = project.rsplit("/", 1)[-1]
    out |= {"app:" + v for v in _APP.findall(text) if not v.startswith("<") and v != own}
    return sorted(out)


def _task_text(entry):
    library = checkplan.is_library(entry["project"]) and entry["tools"] in ("", "lib")
    return prompts.task_block({"task": entry["id"], "title": "t", "check": "", "acceptance": entry["acceptance"],
                               "app": entry["project"].rsplit("/", 1)[-1], "worktree": "7bdf6009", "library": library})


def test_the_acceptance_corpus_is_judged_as_the_profile_judges_it():
    for entry in CORPUS:
        assert _violations(entry["project"], _task_text(entry), entry["tools"]) == entry["violations"], entry["id"]


def test_the_invariant_fails_on_the_foundation_i18n_15_text_the_room_was_given():
    entry = [e for e in CORPUS if e["id"] == "foundation-i18n-15"][0]
    text = _task_text(entry)
    assert text.splitlines()[1].startswith('DONE WHEN: this is true: "The locale files') and "e2e" in text
    assert "run_e2e" in _profile_tools(entry["project"])          # the lib room has run_e2e now; the guard keeps it to the room's own project
    assert _violations(entry["project"], text) == []


def test_the_task_file_tools_override_decides_the_profile():
    assert _profile_tools("libs/@foundation") == set(PROFILES["profiles"]["lib"]["serverkit"])
    assert _profile_tools("libs/@foundation", "app") == set(PROFILES["profiles"]["app"]["serverkit"])


def test_every_text_the_rig_writes_for_a_room_names_only_its_tools_and_project():
    for project, library in (("components/pie-js", True), ("kontrl", False)):
        for check in LIVE_CHECKS[project]:
            facts = {"task": "t-1", "title": "t", "check": check, "acceptance": "it works", "app": project.rsplit("/", 1)[-1],
                     "worktree": "k", "files": ["a.ts"], "library": library}
            block = prompts.task_block(facts)
            round_goal = prompts.fix_round_goal(block, prompts.numbered(["major a.ts:1 - x -> y"]), 1, 3)
            assert _violations(project, block) == _violations(project, round_goal) == [], (project, check)
        assert (prompts.consumers_rule() in prompts.task_block({"task": "t-1", "library": library})) is library
    assert _violations("components/pie-js", prompts.consumers_rule()) == []
    review = brief.build("master", "task/x", ["components/pie-js"], "it works", "green")
    assert prompts.consumers_review_rule() in review and _violations("components/pie-js", review) == []
    assert prompts.CONSUMERS_RULE_PENDING not in brief.build("master", "task/x", ["kontrl"], "it works", "green")


def test_the_skill_text_a_worker_keeps_names_no_foreign_app_or_missing_tool():
    text = io.open(os.path.join(SKILLS, "01-workspace.md"), encoding="utf-8").read()
    assert _violations("libs/@foundation", text, calls_only=True) == []


def test_the_cross_project_skill_gives_a_library_room_no_consumer_call_and_an_application_only_its_own():
    """The skill speaks to both kinds of room: its call examples are an application's (tools checked against the app profile), and no
    application or library room is given another project's `app=`."""
    text = io.open(os.path.join(SKILLS, "cross-project-work", "SKILL.md"), encoding="utf-8").read()
    assert _violations("kontrl", text, calls_only=True) == []
    assert [v for v in _violations("libs/@foundation", text, calls_only=True) if v.startswith("app:")] == []
    assert "run_tests app=<project>" not in text and 'app="kontrl"' not in text and 'app="vicus"' not in text


def test_a_library_room_record_carries_the_library_flag_from_the_task_files_tools(monkeypatch):
    import rigcore.gate.check as gate_check
    row = {"projects": ["libs/@foundation"], "worktree": "/w/7bdf6009-x"}
    for tools, want in (("", True), ("lib", True), ("app", False)):
        monkeypatch.setattr(gate_check, "task_facts", lambda cid, row, tools=tools: {"task": "t-1", "tools": tools})
        assert gate_check.room_facts("7bdf6009-x", row)["library"] is want, tools
    monkeypatch.setattr(gate_check, "task_facts", lambda cid, row: {"task": "t-1"})
    assert gate_check.room_facts("7bdf6009-x", {"projects": ["kontrl"], "worktree": "/w/x"})["library"] is False
