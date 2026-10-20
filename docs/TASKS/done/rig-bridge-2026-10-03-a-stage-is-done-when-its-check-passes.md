---
id: rig-bridge-2026-10-03-a-stage-is-done-when-its-check-passes
project: free-llm
source: independent-review
severity: major
depends_on: []
evidence:
  - "Done is the end of a turn. plan_names() matches only *PLAN*.md names in the objective
    (rigcore/records.py:656), and open_plan_items() returns None without one. goal-watch treats None as
    nothing left (goal-watch.py:394), so a plan-less room that stops talking goes to commit, gate and
    review."
  - "submit_task_outcome_v1 is optional (rigcore/merge/policy.py:238 returns '' with no state).
    acceptance_quote is stored but never checked (rigcore/outcome.py:63-69). gave_up_early fires only
    when the room claimed blocked/partial with 30 or fewer calls and 0 commits (rigcore/review/sweeps.py:224)."
  - "room-failures.jsonl since 09-16: misreport 12, gave-up-early 13, test-red 18, validate-fail 13 of
    71 failed rooms. Review rounds: 66% reject (81 of 122), 6% of rejections followed by ok."
  - "Task files carry prose acceptance only, a median of 622 words (89 rooms with a task file). No
    front-matter field names an executable check (rig-change SKILL front matter: id, project, source,
    severity, evidence, acceptance, generated_by, proposed_on)."
acceptance: "A task or stage file may carry `check:` (one ServerKit call: run_tests with a filter,
  run_npm_script with args, or validate_code with files). For such a task (1) the gate runs it on every
  new head and records check_green/check_head; (2) merge_allowed refuses while check_green is not True
  for the current head; (3) the room's brief shows the command as its definition of done; (4) a room that
  ends with the check red gets the check output back as its fix note, not a reviewer. Proven by unit tests
  for (1), (2) and (4), and by one live stage room whose goal record shows check_green false, then true,
  then merged."
generated_by: independent-review
proposed_on: 2026-10-03
---

# A stage is done when its check passes

## Why

Every protection that grew around "done" (the plan watcher, outcome checks, gave-up-early, s1's "worse round" heuristics, and much of what reviewers flag) is a substitute for one missing thing: an executable definition of done.

Free models misreport completion. An executable check makes the claim irrelevant: the rig runs the check. It also gives a reviewer an objective fact to start from, and gives s1 a simple measure ("check went from green to red").

## Stages

- **s1: the field and the gate.**
  - Parse `check:` from task front matter, next to where `rig-autodispatch` `judge_task()` already reads `acceptance:`.
  - Store it in the goal record at dispatch.
  - Add `check_run(cid)` beside `gate_run` (`rigcore/gate/tests.py`). It runs the call through `rigcore/serverkit.py`, caches per head, and records `check_green`, `check_head` and `check_line`.
  - `merge_allowed` requires `check_green is True` for the current head when `check:` exists.
  - Tasks without `check:` behave exactly as today.
- **s2: the room is told, and the end follows the check.**
  - The brief prints `DONE WHEN: <check> passes` (`review-server` `DISPATCH_BRIEF`).
  - At a room's ending, a red check is sent back as the fix note. It costs one round, and no reviewer is started.
  - A green check proceeds to review.
- **s3: s1 uses the check.** When `check:` exists, `round_regression_check` judges "worse" only as check green→red or more failures in it. It drops the scope heuristic for those tasks (`rigcore/gate/rounds.py:116-134`).
- **s4: the splitter writes checks.** The pre-dispatch splitter (`rig-bridge-2026-09-29-a-task-too-big-for-one-room-is-split-before-work-starts`, parts 2-4) must emit `check:` per stage and verify that it runs red or not-yet on base.

## Out of scope

- Writing `check:` into existing task files by hand. Do it when a task is next touched.
- Review changes: `rig-bridge-2026-10-03-the-reviewer-is-the-authors-model`.

## Outcome (rig, 2026-10-04)

Built on branch `worktree-agent-a53900a741aab6c1f`; not yet installed (see the install steps in the session report).

- `check:` front matter (one command, `&&` between steps) is read by `rigcore.common.checkplan` and run by
  `rigcore.gate.check.check_gate_run` in the room's own tree, once per head, through ServerKit
  (`php artisan test` / `phpunit` -> run_tests/run_phpunit, `npm test|run <script>` -> run_npm_script,
  `npx vitest run <spec>` -> new `run_unit_spec`, `npx playwright test <spec>` -> run_e2e). Pipes, `;`, `||`, flags and
  unknown scripts are refused as "unmeasured: <reason>".
- Result on the goal record: `check_cmd`, `check_green`, `check_head`, `check_line`, `check_state`
  (green|red|unmeasured), `check_excerpt`, `check_history`. The card shows a pill (tags `checkstate`/`checkline`,
  `room_gate`, `dash.html gateBits`).
- `merge_allowed` calls `check_gate`: a declared check must be green on the CURRENT head, whatever the suite, review or a
  docs-only diff says. No `check:` -> unchanged. goal-watch runs it in the ending pass beside the other gates and sends a
  red check's own output back to the room once per head.
- 2026-10-04 operator note: 13 of the 15 approved-but-unmerged rooms with "no green run recorded" were "room retired".
  `restore_retired_tree` re-adds the tree once per head before both `gate_run` and `check_gate_run` measure.
- Needs on VM 105: sk-run `unit` verb and the `typecheck` npm script; ServerKit `run_unit_spec`. Until installed, a check
  that needs them is "unmeasured" and keeps the merge shut.
- Not done from the original stage list: s3 (`round_regression_check` using the check), and the room-ends-red-gets-the-
  output-instead-of-a-reviewer routing (a red check is told to the room, a reviewer is still started).
- Tests: `tests/test_stage_check_gate.py`; full tier 1 on 109: 1983 passed; the new tests fail on origin/main (95 of 95
  new tests fail there).
