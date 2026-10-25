---
id: rig-bridge-2026-10-04-a-scout-plans-the-task-before-anyone-writes-code
project: free-llm-studio
source: owner
severity: important
evidence:
  - "Owner, 2026-10-04: choose the model and the path at the start depending on how many files are touched, as originally
    planned - first a reviewer works on the new task, then the code is written (in the same conversation or in
    sub-agents)."
  - "Today the start is a heuristic (s3 first rung: >= 4 files or >= 800 lines -> strong) and a free-form brief; weak
    models then plan for themselves, read whole trees and exhaust context (13 of 35 bad rooms context-exhausted, 12
    big-file, 8 gave-up-early in the 09-16..09-30 backfill). The independent review (2026-10-03) ranked 'a strong model
    splits tasks into stages before dispatch' and 'a stage is done when its check passes' among its top changes."
depends_on:
  - rig-bridge-2026-10-03-a-stage-is-done-when-its-check-passes   # check: + dispatch-time split (agent in progress)
  - rig-model-2026-10-04-a-lane-is-a-role-and-a-variant-is-a-model  # variants to route to
acceptance: "(1) a scout phase runs before the first worker room of a task without a valid plan: one strong variant,
  read-only tools (outline, grep, ranged view; no writes), bounded steps, writes a structured plan record next to the
  goal record: files to touch (verified to exist), size estimate, risks, the check command(s), open questions;
  (2) routing by rules from the plan, no LLM: small (<=3 files, check known) -> one worker on a cheaper variant; medium
  -> a stronger variant; large -> the split module creates stages, each with its own files, steps and check; unclear
  (open questions, no check) -> 'needs clarification' on the panel/Telegram, not dispatched; thresholds in policy;
  (3) the worker brief is the plan: concrete steps and files, not 'figure it out'; (4) stages may run as sub-agents on
  smaller variants with the concrete brief, results verified by their check, the parent collects; (5) the final review
  compares the result with the scout plan (files touched outside the plan are flagged); (6) statistics: scout estimate
  vs actual (files, rounds, outcome) per task, to tune the thresholds; (7) tests with recorded fixtures for each route,
  and one live task per route after install."
generated_by: owner
proposed_on: 2026-10-04
priority: P2
estimate_h: 3
triage: "items 1-3 shipped (2fa2b1dd (archive: «scout: one lead completion plans a task before dispatch; rules route…»), 4fa6ab4e (archive: «feat: the dispatcher prefers staged tasks with a check; the rest go…»), 3ee6ee7e (archive: «fix: the scout routes a small task to the room's default rung, not to…»), rigcore/scout.py); open: review compares with plan, estimate-vs-actual, one live task per route (2026-10-13)"
---

# A scout plans the task before anyone writes code

A strong model reads the task first and writes a plan; rules pick the path and the model from that plan; the workers get
concrete steps instead of an open question; the review checks the result against the plan.

## Changes from the independent design review (docs/research/2026-10-04-design-review-of-the-next-changes.md)

- The scout is ONE single-shot completion over context gathered by a script (task file, outline of named files, grep
  hits, check command), not an agent: an agent scout on kimi-k3 (110 s per step, 51% success) would take 30+ minutes.
- One planner: the scout and the dispatch-time splitter (rig-bridge-2026-10-03-a-stage-is-done-when-its-check-passes)
  are the same module and write the same plan record.
- Small tasks go to the best FAST model, not the cheapest.
- Stages run as separate rooms, not sub-agents inside one room.
- Paid budget, if any, goes to the scout and the review (under $1 per task), not to coding rooms (> $50 per finished task).

## Delivered (2026-10-04, branch worktree-agent-a3ce5dfd4fa79af92)

Done, with tests (`tests/test_scout.py`, 30 tests, recorded-fixture model, real git repos):
- (1) `rigcore/scout.py`: ONE completion on lane `lead` (caller `lead-scout`), context gathered by script (task file,
  `outline.py` of named files plus files found by `git grep` of the symbols the task names, the task's `check:`, the
  project's test command - artisan / phpunit / npm scripts as `sk-run` runs them), plan validated by rules (files exist,
  new files anchored, check plausible), one redo with the refusal handed back. The plan record is the splitter's own
  `plans/<task>.plan.json`, role `scout`, plus `route`, `model_lane`, `base`, `estimate`, `elapsed_s`.
- (2) routing by rules in `scout.route()`, thresholds in `DEFAULT_POLICY` (overridable by a `scout` object in
  `$PANEL_STATE/scout-policy.json`): unclear = 2+ open questions or no runnable check or nothing to touch; large = more
  than 6 files, more than 900 lines or size `l` (goes to `run_split(force=True, extra=<scout reading>)`); small = at most
  3 files and 300 lines (lane `fast`); medium otherwise (lane `strong`). Unclear writes `blocked_on: needs
  clarification: ...`, tells the panel/Telegram urgently and is told again after `clarify_days` (3).
- (3) the plan reaches the worker through `files:` (merged with the author's), `steps:`, `check:`, `acceptance:`
  (never over an author's own) in the task file, committed to the working branch; `worker_brief()` already reads them.
  `lane:` is read by `ladder.first_rung` (review-server's `first_rung_lane` already calls it), so the room starts on the
  routed lane - review-server is untouched.
- the call site is `pick_after_split` in `rig-autodispatch`; once per task per base commit, cached in `state["scout"]`
  (a commit elsewhere keeps the plan, a commit touching a planned file or an edited task file re-scouts); a scout that
  cannot answer falls back to the splitter's own rules. `AUTODISPATCH_SCOUT=off` skips it. `rig-autodispatch
  --scout-dry <project> <task> [--with-split]` asks the model and writes nothing.

Not done:
- (4) stages as in-room sub-agents: dropped by the review (stages are separate rooms through the splitter).
- (5) the final review comparing the result with the scout plan: lives in `rigcore/review/*`, owned by another agent.
  The record carries `plan.files` and `plan.new_files` for it to read.
- (6) statistics (estimate vs actual files, rounds, outcome): the estimate is recorded; the join with the goal records
  is not written.
- (7) one live task per route after install.

## Delivered 2 (2026-10-04, owner: "unclear is not an option"; branch worktree-agent-a82947b4b6a8a0c88)

The `unclear` route is gone (`ROUTES = small, medium, large, blocked`; the `unclear_questions` policy key is gone).
- **No runnable check -> stage 0, "make the check".** `route()` sends the task to `large`; the splitter runs with
  `first_stage=scout.make_stage0(...)` (built by rules, not by the model, from the conventions of libs/@foundation:
  vitest ^1.6, `test: vitest run`, `vitest.config`, `__tests__/*.spec.*`; and libs/php-foundation: phpunit
  ^9.5|^10|^11, `phpunit.xml`, `tests/Unit`, PSR-4 `Tests`). It sets the runner up only when missing, then writes ONE
  test that fails on the current code and captures the acceptance line. Its front matter has `check_expect: runs`;
  the LAST later stage gets that test's command as its `check:` (earlier stages keep the splitter's own checks, which
  may name stage 0's file/class/directory). `rigcore/gate/check.py`: `check_expect: runs` is read with the check,
  the run must execute and `tests_reported()` a test summary; red with a report is recorded green ("етап 0"), no
  report (crash, `No test files found`, exit 0 with nothing) is red. `merge/policy.py` accepts stage 0 over its own red
  suite (review, validate, hygiene, overlap still apply); `outcome.run_problem` does not refuse a `done` over that red.
- **Open questions -> `assumptions:`** (list in the task front matter, also on every stage and the parent). The
  worker brief prints `ASSUMPTIONS (...)`, review-server `task_file_facts`/cards/`task_detail` carry them, panel.js shows
  `Припущення: ...`, and the scheduler tells it once (`scout-assumed-<task>`, non-urgent; a large task's rides on the
  split notice).
- **Block only on a contradiction:** the model's `contradiction` -> `blocked_on: needs a person: <text>`, urgent notice,
  reminder after `clarify_days`. Old `unclear` cache entries are re-scouted.
- The installed `rig/.rig-prompts-2026-10-04-devtools.py` no longer pins review-server (it is live and changed).
- Filed: rig-host-2026-10-04-a-php-package-has-no-way-to-run-phpunit-through-serverkit (a stage 0 for a PHP
  component cannot be measured until sk-run can run phpunit there).
- Measured on 109 (lead lane, `--scout-dry`): of 11 real open tasks scouted, 0 reported a contradiction.
  foundation-test-14 and poster-gen-01 went large with stage 0 (s0 + 1-2 stages); foundation-test-13 and -14 (one run
  each) came out small because the model named an existing spec as the check - the same task can route either way.

## Delivered 3 (2026-10-06, owner: prefer staged tasks with a check)

- `rigcore.scout.triage` classes every task by rules, no model: `staged` (a stage file with a measurable `check:`),
  `direct` (a measurable check, at most `direct_max_files` 3 source files, no size marker, no bad earlier room, an
  acceptance of at most `direct_max_acceptance` 700 characters - or already planned by the scout), `scout` (anything else),
  `bypass` (`scout: skip` in the task file: dispatched as written).
- `rig-autodispatch.triage_order` puts staged/direct tasks before those that need the scout; a task a room can start on
  as it is no longer costs a scout call; the best-ranked task still needing a plan is scouted first in a live tick (no
  starvation), and a scout that fails does not let the task jump the queue. `AUTODISPATCH_PREFER_DIRECT=off` or
  `prefer_direct: false` restores the old order.
- The scout's lane is configurable: `AUTODISPATCH_SCOUT_LANE` or `lane` in the `scout` policy (default `lead`), falling back
  to the default lane on 400/403/404. Point it at the gateway's short-prompt lane when it exists.
- Install: `rig/scout-prefers-staged-tasks-with-a-check-devtools.py` (rig-autodispatch) + `rig-core/install --ref <sha>`.
