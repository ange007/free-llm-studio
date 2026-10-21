---
id: rig-dispatch-2026-10-21-the-ladder-climbs-on-out-of-steps-and-starts-by-size
project: free-llm
source: owner-request
severity: major
priority: P2
estimate_h: 6
evidence:
  - "pie-js-30-s3 (2026-10-20/21): eight rooms, four ended at the step limit (`Agent reached maximum iterations limit (300)`, panel `fail_code` MaxIterationsReached, reason code `out_of_steps`), the others finished with 0 commits; every later room started on the `code` lane, because only a counted review rejection ever moved the ladder (`ladder.py`, 2026-10-12)."
  - "Its stages 4 and 5 change `tool-panel.ts` (1279 lines) and `pie-editor.ts` (2918) and add a jsdom `<pie-editor>` test; they start on `code` today because staged tasks bypass the scout (`scout.triage`: STAGED) and `first_rung` reads only a `lane:` the scout wrote."
  - "Replay over the room records on CT 109 (read-only, 2026-10-22; the file `room-failures.jsonl` holds 21 days, from 2026-09-30, so 'the last 30 days' is all of it): 319 rooms with a task; 22 ended at the step limit (13 tasks)."
acceptance: "(1) A room that ends at its step limit with no result is a failure of the lane it ran on, credited like a counted rejection, so its heir, a fix round or a new room goes up the ladder; an infra end, an operator stop, a task merged through another room and a lost tool call do not count. (2) The first rung follows the work's size from data (lines of the files to change, kind of the check): small -> code, medium -> strong, large -> split; thresholds and lane names in the scout policy; stages are routed too (`lane:` in the stage file, never over an author's), no model call. (3) pie-js-30 stages 4 and 5 route to strong. (4) The money rules hold: no first rung on last-chance or plan-paid."
generated_by: operator
proposed_on: 2026-10-21
status: done
resolved_on: 2026-10-22
outcome: "Branch worktree-agent-aef6fddf9e0727e32 (on the installed line), three commits: 1a93a6b2 (change 1), 91286759 (change 2), and the docs commit (OPERATOR.md, this file). Change 1: ladder.steps_out_credit is the one reading; handover.credit_out_of_steps credits the lane through lanes.rotate_worker (record only) and stamps `steps_out`; attempts.cut_short makes such a room a failed attempt for parked.newest_rejected / _since_last_approval / attempt_decision, so a new room of the dispatcher starts one rung up; an heir of a wall room takes the ladder's lane as after the calls ceiling. Change 2: scout.work_size / work_route / text_route / stage_lane_for, policy data medium_lane strong, medium_min_lines 600, heavy_check_lines 300, heavy_check_patterns; the dispatcher writes `lane:` into a staged or direct task before its room opens (scouting.route_by_size), the splitter into every stage it renders. Not installed: needs rig-ship; nothing running moves (a lane is chosen at start). Phase 2 (owner, 2026-10-22), further commits on the same branch: complexity written by the scout and the splitter and joined to the size route (scout._max_route), kept on the goal record and in the room-failures record; a strong plan before the first room of medium or high-complexity work (rigcore.roomplan, `## Plan` in the task file, carried by the worker brief, made again once per failed rung); a stage that starts on strong gets a second free strong-class attempt before last-chance (ladder.build_ladder peers)."
---

# The ladder climbs on a room that ran out of steps, and the first rung follows the size of the work

Owner choice, 2026-10-21 («Розумна драбина»): two changes, the rest of the 2026-10-12 ladder stands. The rules are in `docs/OPERATOR.md`
("The ladder climbs on a room that ran out of steps...") and in the docstring of `rigcore/common/ladder.py`.

## What counts, and what does not (change 1)

Read once, by `ladder.steps_out_credit`, from the room's own goal record, after `handover.wall_reached` has seen the room's last error to be
`MaxIterationsReached`:

| room ending | climbs the ladder? |
|---|---|
| ran out of steps (MaxIterationsReached), no result | yes: its lane gets a failure, the next attempt starts one rung up |
| a gateway or canvas restart, the planned reboot (any other error code) | no: it never reaches this reading |
| the operator stopped the room (`operator_stopped`) | no |
| the task merged through another room, or its file is in `done/`, or the room merged | no |
| handed over (its heir carries the task), task parked, own review approved | no |
| a tool call written as text (`common.calltext`, `rooms.lost_call_why`) | no, unchanged: the model's fault, the next link of the same lane |
| finished with 0 commits (no step-limit error) | unchanged: the empty path (`cause`/`retry_lane`, one retry on strong) |

The dispatcher's failure breaker (`rooms.room_ended_badly`) is not changed: it counts error rooms for the scheduler as before.

## What the first rung is (change 2)

`scout.work_size`: the lines the files a task or stage must change hold in the project tree now (`files:` minus tests, non-sources and new files), plus
`heavy_check_lines` (300) when the `check:` command or the path of a test it runs matches `heavy_check_patterns` (jsdom/happy-dom, an end-to-end or browser runner; acceptance prose is not read, nor a path named in the prose).
Weight < `medium_min_lines` (600): small, `code`. Weight >= 600: medium, `medium_lane` = `strong`. Large (files, lines, size marker, no check) goes to
the splitter exactly as before. Where nothing can be measured (a task that only adds files) the plan's own estimate decides as before.

- A whole task: the scout decides (`run_scout`), writes `lane: strong` with the plan.
- A stage or a direct task (no scout): `scouting.before_room` (phase 1: `route_by_size`) writes `lane:` in one `route:` commit just before its room opens; the splitter writes it when it renders a stage.
  Never over an author's `lane:`, never for `scout: skip`, never a paid / last-chance / presiding lane (`ladder.routable`).
- A stage that starts on `strong` has no `code` rung under it: in phase 1 its ladder was `strong`, then its one `last-chance` attempt, one free rung fewer than a stage that starts on
  `code`. Phase 2 (C below) gives it a second free attempt.

## Phase 2 (owner, 2026-10-22): complexity, a strong plan, a second free attempt

**A. Complexity beside size.** The scout's JSON and the splitter's per-stage JSON carry `complexity: low|medium|high` and `complexity_why` (one sentence: geometry or algorithms,
concurrency or caching, several modules at once, a public interface, risk to neighbours). They are written into the task or stage file (the scout with `overwrite=False`, so an author's
value stands; an unreadable value is no value, never a refusal). The route is the larger of the size route and the complexity route (`scout._max_route`; policy `complexity_medium`,
default `["high"]`): `route()` for a scouted task, `work_route_of`/`text_route` for a stage or direct task that has the fields, `stage_lane_for` for the splitter. A task with neither a scout
nor a splitter pass keeps the size route alone (the hand-made pie-js-30 stages 4 and 5 have no complexity field). Kept for calibration: `panel.brief.outcome_marks` puts `complexity`,
`complexity_why` and `planned` on the goal record of every room at its start (heirs carry them), and `room-failures` copies `complexity`, `planned` and `steps_out` into its record
of a room that ended badly, next to `lane`, `calls`, `review`, `outcome`.

**B. A strong plan before the first room** (`rigcore.roomplan`, policy `plan_*`). Wanted for medium work (size or complexity) and for the complexities in `plan_complexities`
(`medium`, `high`); low and small work skip it. ONE single-shot completion on the first answering lane of `plan_lanes` (`strong`, then `reasoning`; paid, last-chance and presiding
lanes are refused by `ladder.routable`), `plan_timeout_s` = 600 s client timeout, `plan_max_tokens` 4000, over the scout's own context (`scout.gather` / `scout_user`: the task
file, the outline of the named files, grep hits, the check, the test command). The answer is markdown (headings made bold so they cannot end the section), written as a `## Plan`
section plus the stamps `planned: <date> (<lane>)` and `plan_failed: <failed rungs>`, in the SAME `route:` commit as the lane (`scouting.before_room`, called in `pick_after_split`
for staged, direct and scouted tasks; not for `scout: skip`). The worker brief carries it (`PLAN (written for you ...)`, 4200 characters at most). After a failed rung the same step runs
again once, given the previous room's findings and where it stopped (`parked.failed_attempts` counts the rungs, `roomplan.failure_text`). An author's own `## Plan` (no `planned:`
stamp) is never touched. When no lane answers (or the answer is no plan) the room starts without one, the dispatcher log says so and it does not ask again for `SPLIT_RETRY_H`; a plan
that must wait for the tick's one model call leaves the task for the next tick.

**Cost per task (model calls).** Scout: 1 `lead` call per unscouted task (unchanged). Splitter: 1 call per split task (unchanged; complexity rides in it). Plan: 1 `strong`/`reasoning`
call per medium or high-complexity task or stage before its first room (about 4.5-5k tokens in, at most 4k out for pie-js-30 stages 4 and 5), plus 1 per failed rung afterwards - at most
3 more on a stage (strong, second strong-class, last-chance), 1 more on a whole task (before its split). Low-complexity small work: 0 extra calls.

**C. A second free attempt.** `ladder.build_ladder(own, strong, stage, peers)`: a STAGE whose first rung is the strong one is `strong`, then the free strong-class lanes the gateway lists
(`ladder.STRONG_CLASS`; `lanes.rotate_worker` passes them), then `last-chance`. `pick_lane` already skips a rung served by the model that failed, so a peer that is the same model is no second
chance; a gateway with no such lane gives the phase-1 ladder. A stage that starts on `code` (`code`, `strong`, `last-chance`) and a whole task are unchanged.

pie-js-30 (read-only on `/mnt/mega/components/pie-js`, with the code of this branch): stage 4 -> **strong** (4197 lines in 2 files to change, of 600; its check is a plain vitest command on a new test, so no heavy-check weight since the review fix),
stage 5 -> **strong** (4394 lines in 3 files), stage 3 (`shared-values.ts`, a pure helper) -> `code`.

## Replay over the room records (CT 109, read-only)

Source: `/var/lib/review-server/room-failures.jsonl` (565 rows, 289 rooms, from 2026-09-30) and the goal records; each room's start lane is the lane of its first round; "the state at the ending"
is read, not what happened after it (a later hand-over or a sibling's abandon is not held against the credit).

**Change 1 - 22 rooms ended at the step limit, in 13 tasks.** 2 were not counted (the task had already merged when they ended: `pie-js-32-...-s2`, `-s4`). The other **20 are credited**:

- **11 rooms, on 5 tasks, would have moved up a rung**: the next room of the task started on the same non-strong lane. `pie-js-24-s15-add-image-object` (7 rooms: 96a5463c on plan, then 645a601b, a4f8069b, efd44ce4,
  bbc9b82a, df7e807b, a00c4ef0 each followed by a room on code), `foundation-i18n-15-locales-in-the-boot-bundle` (15b65f2a on review, then dff94626 on plan), `vicus-prod-47-no-checkout` (69f6fdf6 on review,
  then c8959f9b on plan), `kontrl-api-41-canonical-tag-string-formats` (fb821caa on code, then 4e546879 on code), `pie-js-30-...-s3-shared-tool-fields` (183b925a on code, then ed73b1e6 on code).
- 2 rooms were already followed by a room on a strong-class lane (`pie-js-25-...-26-standing-failures`, and ed73b1e6 -> 433bdfc1 of pie-js-30-s3): no change for the next room.
- 7 rooms ran out of steps on a strong-class lane (strong, reasoning, last-chance): there the ladder would END (split for a whole task; for a stage its one last-chance attempt, else park) instead of a
  next room on the same lane: `poster-gen-01`, `pf-03-auth-billing-tariff-have-almost-no-tests`, `foundation-i18n-15` (b389592e), `vicus-settings-59`, `pie-js-32-filter-entries` (on last-chance), `kontrl-api-40`,
  `pie-js-30-s3` (433bdfc1; its next room bf193345 ran on strong again).
- The replay finds three of the four step-limit rooms of pie-js-30-s3 (183b925a, ed73b1e6, 433bdfc1); the fourth has no step-limit row in the file.

**Change 2 - what would have started on strong.** 85 tasks and stages had a room in the window; 7 task files were not found, 8 carry their own `lane:`, 70 were measured with today's line counts
(files of finished tasks are bigger now than when the room ran: an upper bound). **19 would start on strong - 7 stages and 12 whole tasks** (a whole task is read by its `files:`; the real scout plans the files itself),
51 stay on `code`. The 19 used 69 rooms in the window, **45 of which started on a non-strong lane**. Stages: `pie-js-15-s1`, `pie-js-15-s2`, `pie-js-24-s03`, `pie-js-24-s05`, `pie-js-24-s15-s1-asset-table`,
`pie-js-30-s1`, `pie-js-30-s2`. Tasks: `pie-js-04`, `-14`, `-15`, `-17`, `-39`, `-42` (7 rooms), `-43`, `-44`, `rig-host-32`, `kontrl-tariff-34`, `foundation-i18n-15` (22 rooms), `vicus-prod-47` (10 rooms).
Open now: only pie-js-30 stages 4 and 5 would be routed (2 of the open staged or checked task files).

## Review fixes (independent Opus review of phases 1-2, 2026-10-22)

1. **A dark lane is no failure.** `common.infraend` is the one reading of an infra end: the room's lane in guard.json `dead_lanes` (`audit.hold` now asks the same `lane_dead`), a room the audit holds
   (`room-audit.json` `held`), or recent events that are mostly LLM or gateway errors (`roomerrors` kinds, at least 3 and at least half, the step limit itself not counted). `credit_out_of_steps` asks
   it first; a yes stamps `steps_out_skipped` (lane, why), credits nothing, and the heir path (`over_calls`) is not entered either, so a dead `strong` can no longer walk a stage to `last-chance`.
2. **No revert of an edit made during the plan call.** `scouting.before_room` re-reads the file after the call and lays lane and plan on the text as it is then (`wanted` is asked again, `lane:` never
   over a value); a file that is gone is not written.
3. **The plan refuses a thought process and half an answer.** `split.gateway_complete(reasoning_ok=False)` (the JSON callers keep the old fallback); `finish == "length"` is asked again once, shorter
   (`roomplan.SHORTER`), then recorded as `truncated`.
4. **Money by the gateway's positive word.** `ladder.deployment_is_free` (`model_info.free` or both costs zero, none priced), `gateway.litellm_tiers` rows carry `free` beside the old `paid`, `ladder.lane_is_free`
   needs every deployment of the lane (fallbacks included) free: the second free attempt (`lanes.rotate_worker`) and, in the dispatcher, the plan lane (`laneread.router_lane_is_free` over the router
   config's own entries, `litellm_params` costs included). Live: 87 of 122 router entries say `free: true`, including every deployment of `strong`, `reasoning` and `code`.
5. **The scout's cache survives a `route:` commit** (`text_sha` renewed from the file as committed).
6. **Size from `files:` only; heavy from `check:` and test paths.** `work_route_of` reads `files:` minus `new_files:` - the same reading `stage_lane_for` makes of a planned stage - and `work_size` no longer
   takes the acceptance. For pie-js-30 stages 4 and 5 that is the same route (`strong`, 4197 and 4394 lines) without the +300 their jsdom acceptance prose used to add.
7. **One wall-time deadline** `plan_deadline_s` 900 s over lanes, retries and the re-ask (calls of 600, 500 and 100 s in the test where every attempt takes 400 s and fails); a plan step that made none
   (`unavailable`, `empty`, `truncated`) waits `SPLIT_RETRY_H`; a plan made but not committed is kept in the state and committed next tick without a new call.
8. **The end of a ladder goes through `_end_over_ceiling`** (stop, commit, free the claims) and the room is stamped only when that is done; `steps_out.lane` is the lane the room ran on; a merge of an
   earlier life of a re-opened task is not "the task is over" (`_task_over` counts only rooms that began at or after this one).

The live scout policy: no `scout-policy.json` exists at the dispatcher's default path on CT 109 and `/etc/rig.conf` and the units do not name one, so no `"medium_lane": ""` of the old default is pinned.

## After install

- Rooms already at the step limit now (7 on the panel: d362cf9b, 433bdfc1, ed73b1e6, 183b925a, 6a431499, fb821caa, 0c453112) are all stopped by the operator or handed over: none is credited retroactively.
- Running or idle rooms keep their lane (it is chosen at start): `ec460b37` (pie-js-40, running) and `fa6666f4` (pie-js-30-s3, idle) are untouched.
- At its next dispatch pie-js-30 stage 4 (after its dependency), then stage 5, gets a `route: ... starts on strong` commit in `components/pie-js` and its room starts on `strong`; no other open task changes lane.
  Phase 2: the same commit carries a `## Plan` for each (read-only check on the real files: complexity field none - hand-made stages have no scout or splitter pass -, route medium by size, plan wanted;
  one call on `strong` (then `reasoning`; both are free all down their chain in the live router config), 600 s timeout and 900 s in all, about 4.8k tokens in for stage 4 and 5.1k for stage 5, at most 4k out). That call is the tick's one model call: if the tick already used it on a scout or a split, the stage waits for the next tick and
  is then planned and dispatched together; a plan call can take up to the 600 s timeout, during which the tick is busy as it is for a scout call.
- The dispatcher commits `lane:` through `commit_files` (the project's checkout must be on its working branch with the task file clean); when that is refused the line says "NOT written" and the room starts on `code` as before.

## Tests

`tests/test_a_room_out_of_steps_fails_its_lane_2026_10_21.py` (15), `tests/test_the_first_rung_follows_the_size_of_the_work_2026_10_21.py` (8), `tests/test_scout.py` updated (the medium lane, the data-decided route).
Run on CT 109 (`rig/slot-test ld`): narrow on the ladder, scout, split, handover and names tests 199 passed; `--affected` 8106 passed, 7 failed, of which 6 are in the baseline (the planner
golden `adapt_moved` among them) and 1 was new - `test_user_text_catalogue` (a Cyrillic log line in `handover.py`, now English). Phase 1 final `--affected`: 8107 passed,
6 failed, all 6 in the baseline, none new.

Phase 2: `tests/test_complexity_plan_and_second_strong_attempt_2026_10_22.py` (19 tests: complexity A, plan B, second attempt C) and `tests/test_scout.py` / the size test updated for the new dry-run line.
`--affected` found three things, all fixed: `rigcore.roomplan` was not in `rigcore.LAYERS` / `HOST_SAFE` (added: level 3, host-safe); `route_of`, `clean`, `apply` and `lanes_of` collided with names of other
rigcore modules (renamed `work_route_of`, `plan_text_of`, `plan_into`, `plan_lanes_of`); and `worker_brief` (which tests slice out with a bare namespace) reads the `## Plan` section inline, because
a test that loads an old `rigcore` leaves a stale `rigcore.common.taskfile` in `sys.modules` for later tests of the same worker. `--affected`: 8133 passed, 6 failed, all 6 in the baseline, none new.

Review fixes: `tests/test_smart_ladder_review_fixes_2026_10_22.py` (21 tests: the infra reading, money by the positive word, the plan's refusal of reasoning text and of a cut answer, the race with an
owner's or an author's edit and with a file moved to done/, an uncommitted plan, no repeat after a failed plan step, the scout's `text_sha`, the deadline, the free-lane filter) and new cases in
`tests/test_a_room_out_of_steps_fails_its_lane_2026_10_21.py` (dark lanes, the ladder's end through the same stop/commit/release, a re-opened task) and `tests/test_scout.py` (size read from `files:`,
heavy from `check:`). Final `--affected` on the tree of the review-fix commits: 8159 passed, 6 failed, all 6 in the baseline, none new.
