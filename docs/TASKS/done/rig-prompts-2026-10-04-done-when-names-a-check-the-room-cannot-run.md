---
id: rig-prompts-2026-10-04-done-when-names-a-check-the-room-cannot-run
project: free-llm
source: independent-review
severity: major
depends_on: []
evidence:
  - "review-server:4113-4114 renders DONE WHEN as '`<check>` passes. Run it yourself before you stop.' The
    check is a shell line: live task files on 109 hold `php artisan test tests/Feature/Panel/...php`,
    `npx vitest run packages/... && npm run typecheck` (all four split pie-js-24-s15 stages) and
    `npx playwright test ...`."
  - "The sandbox has no php (skill rule 5). 41 `php: not found` observations in the 91 newest rooms. The gate
    runs the check as ServerKit calls through checkplan.plan_check: run_tests, run_phpunit, run_unit_spec,
    run_npm_script, run_e2e."
  - "worker-tool-profiles.json: `lib` ServerKit tools are run_npm_script, install_deps, validate_code,
    lint_code and run_tests. They lack run_unit_spec and run_e2e, the runners every pie-js stage check maps to;
    `app` lacks run_phpunit and run_unit_spec. serverkit-mcp/server.py:283,392 defines both."
  - "Skill rule 17 lists npm scripts test, build, lint, build:lib, build:types, test:vue2, test:coverage. The
    checks use `typecheck`, which checkplan.NPM_SCRIPTS allows."
  - "The outcome tool (rigcore/outcome.py:58-90) defines `done` as 'the task's `acceptance:` line is met', not
    the check, and `blocked` as 'something outside the task'. Skill rule 36 uses `blocked` for 'two different
    attempts failed'. reject_done_over_bad_run (reviewer.py:430-451) refuses `done` over a red or unmeasured
    run, and no instruction says so."
  - "split.py SYSTEM (130-144) lets a stage's check be any of the five runners whatever the stage room's
    profile, says '2-%d short steps' while validate_plan takes 1-6, and puts no rule on step content. The steps
    are printed verbatim as the worker's STEPS."
acceptance: "(1) Every DONE WHEN a worker brief renders is a list of ServerKit calls with `app` and `worktree`
  filled in, produced by checkplan.plan_check, and every tool it names is in that room's profile (a tier-1 test
  over the live task files' check: lines and worker-tool-profiles.json); (2) skill rule 17's script list is
  checkplan.NPM_SCRIPTS (test); (3) the outcome tool is `submit_task_outcome_v2` with the R4 text, and v1 is
  still read (OUTCOME_TOOL_NAMES); (4) over the next 10 worker rooms on a task with `check:`, `php: not
  found` observations are 0 and at least 8 rooms call every DONE WHEN tool at least once."
generated_by: independent-review
proposed_on: 2026-10-04
---

# DONE WHEN names a check the room cannot run

## Why

The rig now has one executable definition of done, `check:`, and the gate runs it as ServerKit calls. The room is shown the shell line instead and told to run it. In a PHP project that line cannot run in the sandbox. In a library room the runner the gate uses is not in the room's tool list.

So the room either fails at its own definition of done or runs something else. It then claims `done` against the acceptance prose, which the outcome tool still names as the bar.

## Stages (one slice)

- **Brief.** `worker_brief()` renders `check:` through `checkplan.plan_check` as tool calls (`docs/research/2026-10-04-model-instructions-by-role.md` R1). An acceptance-only task gets the R1 fallback.
- **Profiles.**
  - `lib` gets `run_unit_spec`; `app` gets `run_phpunit` and `run_unit_spec`.
  - `run_e2e` stays out of `lib`: the pie-js mobile e2e has killed hosts. Instead, the splitter may not write a playwright check for a `lib` project.
- **Skill.** Rule 17's list is generated from `checkplan.NPM_SCRIPTS`. Add rule 18b, `run_unit_spec` (R2).
- **Outcome tool v2** (R4):
  - `done` means DONE WHEN is green;
  - `blocked` includes "two attempts failed";
  - say that `done` over a red run is refused.
  - A changed schema needs a new name (see `canvas-client-tool-versioning` in memory). Keep reading v1.
- **Splitter** (R8): steps 1-6; no commit, install or terminal php in a step; `check` runners limited to the project's worker profile.

## Out of scope

- The gate running the check by itself at the ending is already built (`rig-bridge-2026-10-03-a-stage-is-done-when-its-check-passes`, done).
- The scout: `rig-bridge-2026-10-04-a-scout-plans-the-task-before-anyone-writes-code`. It writes the same `check:`, so the runner rule there is the one in this task.

## Outcome (2026-10-04): built and tested, not installed

Moved to `done/` on the owner's instruction; acceptance (1)-(3) are met by tests, (4) counts the next 10 worker
rooms on a task with `check:` after the install (steps in
`rig-prompts-2026-10-04-a-fix-round-forgets-the-task-and-restates-old-fixes`, Outcome).

**What changed.**
- Brief (R1): `worker_brief` renders DONE WHEN with `prompts.done_when` - the check as the gate's own
  ServerKit calls with `app` and `worktree` (`run_tests(app="kontrl", filter="TariffCheckoutContractTest",
  worktree="8d7a5ef7")`), "Run them yourself, with these exact arguments", "The rig runs the same calls after
  you stop". A runner the profile lacks is named as the rig's ("You have no run_e2e here"). An acceptance-only
  task gets the quoted line and "Quote one ServerKit run that shows it in acceptance_quote".
- Profiles: `lib` + `run_unit_spec`; `app` + `run_unit_spec`, `run_phpunit`; `site` the same. `run_e2e` stays
  out of `lib`, and `checkplan.plausible` refuses a playwright check for a library.
- Skill rule 17 lists `checkplan.NPM_SCRIPTS` (`typecheck` included); rule 18 is `run_unit_spec`; serverkit-mcp's
  `run_npm_script` description lists the same scripts.
- Outcome tool `submit_task_outcome_v2` (R4): `done` = every DONE WHEN call green; `blocked` includes "two
  different attempts failed"; "`done` over a red or unmeasured run is refused and counts as a failed round".
  `OUTCOME_TOOL_NAMES` still reads v1. Spec text 194 -> 136 words.
- Splitter (R8): "1-6 steps, each one edit or one ServerKit run; never a step that commits, pushes, installs
  packages, or runs php or composer in a terminal"; `validate_plan` refuses such a step; the prompt names the
  check runners of the project's kind (`CHECK RUNNERS FOR components/pie-js: npm test, npm run <script>, npx
  vitest run <spec file>`).

**Tests:** `tests/test_done_when_is_a_call_the_room_can_make.py` (8): DONE WHEN for the live check lines the
review quoted, every tool they name is in that room's profile, playwright refused for a library, the acceptance
fallback, outcome v2 + v1 read, rule 17 = `NPM_SCRIPTS`, the splitter's step rule and runner list.
`test_workspace_skill_is_rules.py`, `test_worker_brief_and_profiles.py`, `test_task_split.py` updated to the new
texts. Pre-fix code: the file does not import (`rigcore.common.prompts` is new), 8 of 8 fail.
