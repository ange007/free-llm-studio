# Every rule that decides when the next piece of work happens (inventory, 2026-10-22)

Owner, 2026-10-22, on finding that the dispatcher's 24 h same-task cool-off outlived the ladder:
«а чому воно було непомічено при розробці і не було прибрано раніше, після реалізації драбини? Знов різні місця імплементації правил і т.д.?»

Status: read-only inventory, nothing changed. Read from the working tree of 2026-10-22 (HEAD `3fc7b7385`); introducing commits come from `git log archive/pre-squash -S<NAME>` (the history before 2026-10-20 is squashed; `b32c6fbc2 2026-09-10` is the first archived commit, so a name that first appears there has "origin unknown"). No live record, journal or host was read: every statement about behaviour is from code and committed docs, and says so where it matters.

Path shorthand: `R` = `devtools-stacks/rig-core/rigcore`, `H` = `devtools-stacks/host-scripts`, `S` = `devtools-stacks/systemd`, `C` = `core/litellm`.

## 1. The answer to the owner's question, with evidence

Yes: the same question ("may the next attempt on this task start now, and on which lane") is answered in several places, and the ladder work of 2026-10-12 and 2026-10-21/22 changed one of them (the lane) and left the other (the when) alone. Facts:

1. **Two owners of "what happens next" were built, and the old one was never removed.** `common/cause.py` `decide_end` (2026-10-15, "retry by cause, not by timer", `docs/research/2026-10-15-retry-by-cause-not-by-timer.md`) answers "what next" by why the room ended, and the design says "No state ends in a timer" (line 281) and "`cooloff_hold` returns '' for these" (line 187). It was implemented as an **exemption list in front of the old clock**, not as a replacement: `R/dispatcher/eligibility.py:42-54` sets `released` only for `NEXT_RUNG`, `RETRY_RUNG`, a fix round that will start, or a `superseded` verdict; `R/common/cooloff.py:38` and `:65` then end in "fail closed": 24 h (`TASK_COOLOFF_H`) or 6 h (`TASK_COOLOFF_PARTIAL_H`) for every end that is not in the list.
2. **The ladder's new causes are not in that list.** `grep -rn "steps_out\|ceiling_cut" R/dispatcher host-scripts/rig-autodispatch R/common/cooloff.py` finds 0 lines. A room that ends out of steps (`ladder.steps_out_credit`, 2026-10-21) climbs the ladder in the goal record (`handover.credit_out_of_steps`), but the dispatcher still reads it through `cooloff_hold` and holds the task for the fall-through clock unless `decide_end` happens to answer `NEXT_RUNG` or `RETRY_RUNG` for it (a committed room with no gate result answers `NONE`, `cause.py:184`). I did not reproduce the incident on a live record, so which exact path held it is not confirmed here.
3. **The ladder change did not look at the cool-off.** Commit `ad7451aef` (28 files) touches `laneread`, `picking`, `scouting`, `handover`, `lanes`, `ladder`, `infraend`, `roomplan`, `scout`, `split`; it does not touch `cooloff.py`, `eligibility.py` or `knobs.py`. Its task file (`docs/TASKS/done/rig-dispatch-2026-10-21-the-ladder-climbs-on-out-of-steps-and-starts-by-size.md`) has no mention of the cool-off (it says only that the failure breaker "is not changed", line 40). Its two test files (`tests/test_a_room_out_of_steps_fails_its_lane_2026_10_21.py`, `tests/test_smart_ladder_review_fixes_2026_10_22.py`) never call `same_task_cooloff` or `cooloff_hold`.
4. **The tests that exist pin the exemptions, not the absence of the clock.** `tests/test_cooloff_follows_how_the_room_ended.py` and `tests/test_cause_review_fixes.py` assert one row per exemption. A new cause with no exemption row fails no test. Nothing says "for every end the ladder can produce, the dispatcher is held only by a state, never by a clock".
5. **It was seen before and not removed.** `docs/research/2026-09-27-pauses-and-cooldowns.md` (the earlier inventory) lists "task cool-off ... `TASK_COOLOFF_H = 24` ... **timer only** — no success check of any kind". `docs/TASKS/done/rig-autodispatch-2026-10-12-the-same-task-cool-off-ignores-why-the-room-ended.md` asked for "a fixed time only where nothing else decides"; the answer was to add rows (`c39c76e59` 10-12, `b2cdcaac1` 10-12, `c60058af4` 10-15, `25c916841` 10-15, `c6f2b1d95` 10-17), each narrowing the clock, none deleting it. The earlier inventory sorted rules by "does it lift on success", not by "which module owns when the next attempt starts", so it could not have found a second owner.
6. **The design now being built repeats the pattern.** `docs/research/2026-10-22-one-state-model-for-tasks-and-rooms-design.md` §B3 (line 301) says "The dispatcher keeps scheduling only: lanes, budget, **cool-off**, overlap, ...". Its step 12 deletes the silence rule `HOLD_SILENT_MIN` but not `ERROR_HOLD_H`, `TRANSIENT_HOLD_MIN`, `CLAIM_STALE_HOURS`, `ROOM_IDLE_DROP`, `UNSTARTED_ROUND_GRACE_S`, `REVIEW_STALE_MINUTES`, the two 24 h sweeps or `TASK_COOLOFF_H`. Its new `closeplan.GRACE_H = 6.0` (`R/state/closeplan.py:19`) sits beside `superseded.DEFAULT_HOURS = 24` and `STALE_HOURS = 24` (`R/superseded.py:21,176`) and `unexplained.CLOSE_H = 24` (`R/unexplained.py:24`) for the same rooms, and `closeplan.TASK_DONE_CLOSE_H = 1.0` equals `superseded.DONE_HOURS = 1.0` (`R/superseded.py:120`). Also `R/state/model.py:237` reads `policy.get("close_grace_h")`, but the policy dict built in `R/state/inputs.py:513` carries only `max_running` and `count_reviewers`, so the design's `room_close_grace_h` setting is not wired and the 6 h is a hard-coded constant.

The structural reason in one sentence: **a "when" rule is a constant plus a branch in the module that happens to use it, so every new owner of "what next" (retry by cause, ladder, state model) adds its own and the old ones stay until somebody remembers them.** There is no list of them and no test that fails when a clock outlives its replacement. This document is the list; section 6 proposes the test.

## 2. Counts

Rows are rules (a tight family of constants that is one rule is one row; the constants it names are all listed).

| Group | Rows |
|---|---|
| 3. Decides WHEN the next attempt happens (dispatcher, fix round / heir / resume, review, gate and measurement retries, merge, which room holds the place and when it is closed) | 122 |
| 4. Protects resources | 22 |
| 5. UX and notification pacing | 24 |
| Timers that start or close rig work (section 7) | listed in section 7 (rig-work timers in one table, infra timers by name) |

Verdict totals over the 168 rows of groups 3-5 are in section 8.

Verdict codes: **N** still needed; **L** superseded by the ladder (`common/ladder.py` + `common/cause.py` `decide_end`: next lane and next step by cause, no clock); **S** superseded by the state model being built (design v2); **D** duplicates another rule (named); **U** unclear (what is missing is said).

## 3. Group A: rules that decide WHEN the next attempt happens

### 3.1 The dispatcher: a new room on a task

| ID | Rule | Constant = value (override) | file:line | Gates | Why (commit) | Verdict |
|---|---|---|---|---|---|---|
| D01 | Same-task cool-off, full | `TASK_COOLOFF_H` = 24 (env `AUTODISPATCH_TASK_COOLOFF_H`) | `R/dispatcher/knobs.py:134`; used `eligibility.py:65`, `common/cooloff.py:25-65`, `H/rig-autodispatch:553` | dispatch of a new room on a task a room was already sent for | "a machine does not re-send the same task the same day" (`98dd50830` 2026-09-21) | L: the clock is the fail-closed default of the pre-ladder era; the owner's incident |
| D02 | Same-task cool-off, partial work | `TASK_COOLOFF_PARTIAL_H` = 6 (env `AUTODISPATCH_TASK_COOLOFF_PARTIAL_H`) | `knobs.py:136`; `cooloff.py:62-64` | dispatch | rooms ended `partial/blocked/wrong-task` wait less (`c39c76e59` 2026-10-12) | L: a partial end is a failed attempt by cause |
| D03 | Exemption list `released` in front of the clock | no constant: `NEXT_RUNG`, `RETRY_RUNG`, `superseded` verdict, a fix round that will start | `R/dispatcher/eligibility.py:42-54` | dispatch | "the cause rules decided what happens next: no clock" (`cooloff.py:28`, 2026-10-15) | L: delete with D01; it is the list the ladder's new causes were never added to (0 hits for `steps_out`, `ceiling_cut`) |
| D04 | Unknown room and "anything else" fail closed | no constant: `return full if ago_h < full_h` | `R/common/cooloff.py:38,65` | dispatch | "unknown: fail closed" | L: the fall-through that holds every cause nobody named |
| D05 | Fix-first hold | `FIX_FIRST_MAX_H` = 3.0 | `cooloff.py:17-18`, `:46-51` | dispatch | safety net if the bridge's fix sweep sends no round (`c60058af4` 2026-10-15) | D: F01 `FIX_HOLD_S` is the same 3 h from the other side; L: `fix_round_will_start` is the fact |
| D06 | Look pending after a room ended | `LOOK_GRACE_S` = 7200 | `R/common/cause.py:20`; asked in `eligibility.py` `judge_task` "deferred" branch | dispatch, audit verdict `unknown` after 2 h | the bridge's look at the tree comes first (`22161d410` 2026-10-15) | N: but D: `records.LEFT_WORK_GRACE` = 7200 (M15) is the same value for the same question |
| D07 | Unreadable room: owner park after 24 h | `UNREAD_PARK_S` = 86400 | `cause.py:21`, `:165` | dispatch | "the only 24 h mark left in the audit" (`22161d410`) | N: owned by the by-cause side |
| D08 | Attempt caps per task | `EMPTIES_PER_SIG` = 2, `ATTEMPTS_PER_SIG` = 6, `ATTEMPTS_PER_DAY` = 4 | `cause.py:22-24`; counted `common/parked.py:639` `_cap_hold` | dispatch, heir, fix round, every start | the counts that replace the clock (`22161d410`, `97d60f40d` 2026-10-15) | N: this is what makes deleting D01 safe |
| D09 | Rooms rejected by their own review before the task parks | `MAX_REJECTED` = 3 | `R/common/parked.py:157` | dispatch, heir | "the next would be a fourth try" (`b6b5aa300` 2026-10-10) | D: D10 and D08 (`ATTEMPTS_PER_SIG` 6) count the same rooms; L: `ladder_end` |
| D10 | Evidence decision after N failed rooms | `rooms.decide_after` = 2 (2-5; setting), `MAX_FAILED` = 3, `backstop()` = max(3, decide_after+1) | `R/common/attempts.py:29-30,53`; `R/common/settings.py:144` | dispatch, split, park | "decide by evidence after two rejected rooms" (`9d20f8d3b` 2026-10-18) | D: D09, D08; four counts of "stop trying" (3, 3, 2, 6) plus the ladder's own end |
| D11 | Handovers of one task in its lifetime | `MAX_HEIRS` = 3 | `parked.py:38`, `:148` | heir | "the 4th would be the 4th inheritor" (`34e8bb1a8` 2026-10-06) | N: backstop |
| D12 | Owner or agent hold on a task or project | `holds.default_hours` = 4 (1-72), `MAX_HOURS` = 72, indefinite = ten years | `R/common/holds.py:31-33`; `settings.py:148` | dispatch, every start, resume, heir | a hand-taken task must not race the dispatcher (`f1b57c01d` 2026-10-18) | N: the owner's lever; the default is also declared in two files (`holds.py:31` and `settings.py:148`) |
| D13 | A failed or refused dispatch attempt blocks the next tick | `FAILURE_RETRY_COOLOFF_MIN` = 10 | `knobs.py:111`; `H/rig-autodispatch:344-348` | dispatch | "a failure cannot loop every tick" (`e270a55c4` 2026-09-27) | N: infra; overlaps D14 |
| D14 | Project back-off after a preflight refusal | `PROJECT_BACKOFF_STEPS_MIN` = (30, 60, 120, 240), `PROJECT_BACKOFF_CAP_H` = 6 | `knobs.py:153,155`; `R/dispatcher/panelio.py:152-154` | dispatch into one project | a dispatch failure backs off only its own project (`8f1232681` 2026-09-27) | N: but D: D13 is a second wait after the same refusal (flat 10 min scheduler-wide, then 30 min up per project) |
| D15 | Daily cap of machine-opened rooms | `MAX_PER_DAY` = 200 | `knobs.py:95`; `rig-autodispatch:329-333` | dispatch | absurdity ceiling, not a throttle (`98dd50830`; 2026-09-27 owner) | N: global backstop; D: D08 `ATTEMPTS_PER_DAY` is the per-task count |
| D16 | Gap between dispatches by anybody | `MIN_GAP_MIN` = 0 (env `AUTODISPATCH_MIN_GAP_MIN`) | `knobs.py:104`; `rig-autodispatch:334-337` | dispatch | zeroed by the owner 2026-09-27 (`e270a55c4`) | U: dead code at 0; delete or keep as a switch |
| D17 | Failure breaker: last 3 tasks all ended badly | "bad" = error, finished with no commit, or fewer than `FAILURE_MIN_CALLS` = 50 calls with no commit | `rig-autodispatch:267-320,485-505`; `R/dispatcher/rooms.py:88-124`; `knobs.py:119` | dispatch (whole scheduler) | replaced `MAX_PER_DAY` as the runaway guard (`e270a55c4`) | D: `cause.classify_end` is the second definition of "ended badly" (EMPTY, COMMITTED, ...); keep the breaker, feed it cause kinds |
| D18 | Breaker probe pass | `BREAKER_PROBE_H` = 3 (env `AUTODISPATCH_BREAKER_PROBE_H`) | `knobs.py:125`; `rig-autodispatch:291-294` | dispatch | 278 refusals over 14 h on 2026-10-21 (`839faf4ef`; not in the archive) | N: while the breaker exists |
| D19 | Plan or split step that failed is not repeated | `SPLIT_RETRY_H` = 6 (env `AUTODISPATCH_SPLIT_RETRY_H`) | `knobs.py:36`; `picking.py:140`; `scouting.py:137,253,349` | dispatch (scout, split) | a plan step that made no stages (`88bf3b6fd` 2026-10-04) | L partly: a failed plan step is an infra cause with a return time, not a 6 h clock; U: its cause name in `cause.py` |
| D20 | Base does not load its suite: recheck | `BASE_BROKEN_RECHECK_S` = 600 | `R/dispatcher/eligibility.py:196` | dispatch into a project | a broken base is measured, announced, held (`f67e36ad7` 2026-10-12) | D: G-family "ask again after a measurement failed" (section 5, cluster 2) |
| D21 | Base-red note expires | `BASE_RED_TTL_S` = 172800 | `parked.py:360`, `:378` | dispatch | a note nobody clears expires (`0d1f267df` 2026-10-06) | D: `gate/basered.py:216` lifts by base head, no clock; S: task state |
| D22 | Lane-pause file unreadable | `UNKNOWN_PAUSE_S` = 60 | `R/common/lanepause.py:12` | dispatch | starting into dead lanes is the costly mistake (`5fb74ff36` 2026-10-07) | N: infra |
| D23 | Lane and budget gate | `SNAPSHOT_MAX_MIN` = 60, `PURSE_MAX_PCT` = 95, `SHORT_HOLD_S` = 180, `LANE_GATE_TRIES` = 4 | `knobs.py:164,168,160,81`; `R/dispatcher/laneread.py:232-297`; `picking.py:263` | dispatch | free lanes carry the work; a link held longer than a request waits is not free (`98dd50830`; `002f1f18b` 2026-10-04) | N: but D: three age cuts for one 15-minute push: `lanes.py:37` `USAGE_STALE_AFTER` 35 min, `SNAPSHOT_MAX_MIN` 60, `canvas-lane-follow:93` `STALE_MINUTES` 90 |
| D24 | Finishing reviewed work comes before a new room | no constant: `places.admit(waiting=...)`, `awaiting_fix_round` | `rig-autodispatch:401-416,622-628`; `parked.py:563` | dispatch | 30 fix rounds skipped for full lanes (2026-10-10) | N: ordering, no clock (its place bound is F01) |
| D25 | Eligibility predicates without a clock | no constant: room on it, owner hold, audit `unknown`, overlap, boxes ticked, `MAX_WORDS` = 6000, severity, front matter, `file_hold`, acceptance, `person_hold`, `depends_on`, check verdict, project denied/held/limit/troubled/broken base/canon dirty/no git/`level=off` | `R/dispatcher/eligibility.py:68-258,285-352`; `knobs.py:150-170` | dispatch | state tests, not clocks | N: kept for completeness; the state model's `next_actor` should publish them (design B3) |
| D26 | A pass starts at the event, not at the timer | `DEBOUNCE_S` = 10, `SPACING_S` = 30, `BUSY_RECHECK_S` = 5, `MAX_WAIT_S` = 300, `STALE_S` = 900; timer 3 min | `R/common/dispatchnudge.py:40-46`; `S/rig-autodispatch.timer` | dispatch | a freed seat waited 0-180 s (`d04bbf881` 2026-10-18) | N: only shortens a wait, never adds one |

### 3.2 Fix rounds, heirs, resumes, mid-run recovery

| ID | Rule | Constant = value (override) | file:line | Gates | Why (commit) | Verdict |
|---|---|---|---|---|---|---|
| F01 | A verdict that asked for changes keeps its project for the round | `FIX_HOLD_S` = 10800 | `R/common/parked.py:47`, `:573` | place, dispatch | 880cacb2 waited 1h24m behind two new rooms (`6af1b816d` 2026-10-10) | D: D05 (same 3 h); S: `holds_place` |
| F02 | An heir sent a fix round and never started | `UNSTARTED_ROUND_GRACE_S` = 900, `UNSTARTED_ROUND_MAX_CALLS` = 4, `FIX_ROUNDS_CHECK_SECONDS` = 300 | `R/review/sweeps.py:264-266` | heir, fix round, resume | two heirs sat paused 10-13 h (`5c78af75e` 2026-10-11) | S: "room is dead" is `room_dead` (H09); the resume-once action stays |
| F03 | Hourly sweep of stale `changes` verdicts | `STALE_CHANGES_SWEEP_SECONDS` = 3600 | `R/common/config.py:548`; `sweeps.py:344-352` | fix round | owner pressed "fix" by hand on three rooms (`c2aef09be` 2026-09-27) | L: `decide_end` answers FIX_ROUND / NEXT_RUNG; the poll is only a trigger |
| F04 | A room that gave up early gets one push on the stronger lane | `GAVE_UP_EARLY_CALLS_MAX` = 30, sweep `GAVE_UP_EARLY_SWEEP_SECONDS` = 3600 | `config.py:567-568`; `sweeps.py:389-419,483-490` | resume, fix round | three rooms said "done" in 30 calls with nothing committed (`96573fa3e` 2026-09-29) | L: an `empty` end is `RETRY_RUNG` since 2026-10-15; D: `H/room-failures` `EARLY_CALLS` = 60 is another number for the same idea |
| F05 | One escalated fix round when the budget is spent | no constant (flag `escalated`) | `R/review/escalate.py:44-120` | fix round | the implementer could not fix its own test (`4d40878f4` 2026-09-28) | L: `NEXT_RUNG if fix_spent` (`cause.py:171`) |
| F06 | Same findings are not sent again when no higher rung exists | no constant (`review_repeats`) | `R/review/fixround.py` ~267 | fix round | `b6b5aa300` 2026-10-10 | L: `attempts` park on a finding that survived the strong lane |
| F07 | Fix-round budgets | `AUTO_FIX_ROUNDS_MAX` = 2; `SIDE_CAP` = 2 for each of six side kinds (hygiene, regression, prereview, check, done_refused, build); a round that did not move the head is refunded at most `SIDE_CAP` times | `config.py:541`; `R/common/fixbudget.py:20-22,67-75`; `review/fixround.py:194-240` | fix round | one counter was spent by every kind (`0bc43477f` 2026-09-27, `3690fd842` 2026-10-04) | N: counts, the ladder's `fix_spent` input (up to 2 + 6x2 = 14 rounds in one room is worth a measurement) |
| F08 | The same red verdict twice blocks the room for the owner | `RED_GATE_SAME_VERDICTS` = 2 | `R/review/redgate.py:55`, `:81`, `:88` | fix round, park | 3f81a39d looped 8 audits (`05c4f4ad6` 2026-10-18) | N: by failure identity; overlaps D09 |
| F09 | Red-gate round once per measured state | no constant (`red_gate_key`) | `redgate.py:69,141`; `sweeps.py:174` | fix round | without it the dispatcher held the task as FIX_FIRST for hours (`c6f2b1d95` 2026-10-17) | N: keyed by state |
| F10 | Handover by size | `HANDOVER_EVENTS` = 1200, `CLEAN_ROUND_EVENTS` = 600 | `config.py:458,460`; `R/handover.py:639,1233` | heir, clean round | a step costs 90k+ tokens past ~1200 events (baseline; `90b5b3648` 2026-09-30) | N: a state fact |
| F11 | Second ceiling by calls | `SECOND_CEILING_CALLS` = 600, derived: `callceiling.FACTOR` 6.0 x median of merged chains, `FLOOR` 200, `MIN_TASKS` 8 | `config.py:486`; `R/common/callceiling.py:14-17`; `handover.py:276-282,313` | heir (a running room is cut) | af4b7d15 ran 65 h (`0f1423740` 2026-09-27; `f17930531` 2026-10-13) | N: a state fact; D: F12, F28 ask the same question on other axes |
| F12 | Second ceiling by wall clock since last commit | `SECOND_CEILING_HOURS` = 24 | `config.py:487`; `handover.py:345` | heir | the comment says the 24 h was a "conservative floor", not measured (`0f1423740`) | D: F11, F28; U: delete candidate |
| F13 | A failed handover is retried later, then held | `RETRY_SECONDS` = 600, `HOLD_AFTER` = 2, `FAILS_KEPT` = 6 | `R/common/handover_hold.py:22-26` | heir, clean round, need-tools heir | a room that cannot hand over was replaced every hour (`d2753a985` 2026-10-04) | N: infra; a fixed 600 where `common/backoff.Backoff` exists (F14) |
| F14 | Five waiting curves for "a room nothing moves" | `handover._ERROR_WAIT` Backoff 30 to 3600; `stall._REDRIVE_WAIT` Backoff 60 to 600; `decide._REVIEW_WAIT` Backoff 30 to 3600; `loop.settled_gap` = half the quiet time, 15 to 180 s; `lanes._lane_backoff` 30/60/120/240/480 | `R/handover.py:167`; `R/supervise/stall.py:623`; `R/decide.py:587`; `R/loop.py:193-225`; `R/lanes.py:177,264`; `common/backoff.py:12-13` | resume, heir, fix round, read cadence | 8,354 and 1,720 identical log lines (`5ee4f3b0e` 2026-10-06); 9,877 lines (`ce4afc5fe` 2026-10-21) | D: five curves, three on one helper with three parameter sets |
| F15 | Refusal streak moves the room to another lane | `REFUSAL_STREAK_NEED` = 4, `REFUSAL_SWITCH_LIMIT` = 2 | `config.py:585,588`; `handover.py:1156,1163` | lane switch mid-room | a refusal streak switches lanes (`92ffa7094` 2026-09-27) | D: F16; the rung is the ladder's (`lanes.rotate_worker`), the count is separate |
| F16 | "N tries, then a person" counters | `RECOVERY_LIMIT` = 4; `STALL_REVIVE_TRIES` = 2; `stuck_recover` 2; `NUDGE_LIMIT` = 3; `push_unfinished` 3; `GOAL_REDRIVES` = 6; `REFUSAL_SWITCH_LIMIT` = 2 (F15); `RESUME_ITERATION_LIMIT` = 3 (F21); `RESUME_LIMIT` = 3 (F17) | `R/supervise/stall.py:601,141`; `config.py:299,263,449`; `R/supervise/nudges.py:1077` | resume, nudge | each from its own incident, all "bounded, not infinite" | D: nine counters for one idea, no table |
| F17 | Transient resume cap, audit | `RESUME_LIMIT` = 3 per `RESUME_WINDOW` = 3600 | `R/audit/resume.py:18-19`, `:96-97` | resume of `error`/`stuck` rooms | baseline | D: F18, F19 (same 3, windows 1 h, 24 h, 60 min); L partly: `decide_end` + `infraend` classify the end |
| F18 | Infra resume cap, lane-follow | `INFRA_RESUME_LIMIT` = 3 per `INFRA_RESUME_WINDOW` = 24 h | `H/canvas-lane-follow:253-254` | resume | `a7ef9256f` 2026-09-28 | D: F17, F19 |
| F19 | Transient room is first in line for a lane | `TRANSIENT_FIRST_MIN` = 60, `TRANSIENT_RESUMES` = 3 | `R/common/stale.py:44-45`; `rig-autodispatch:520-537` | resume, dispatch order | a timed-out room's next action came a median 59 min later (`e307c645d` 2026-10-13) | D: F17, F18; L partly |
| F20 | A room on a dead lane is held, not resumed | `HOLD_LIMIT` = 20, `HOLD_MAX_AGE` = 21600 | `R/audit/hold.py:23-24`, `:157` | resume | `9f1c1cec2` 2026-09-15 | D: F25 `LANE_WAIT_MAX` 3600 and `rig-stale-holds` `LANE_WAIT_MAX_S` 3600 (two waits for a dead lane: 1 h and 6 h); panel copies the two numbers at `H/review-server:1273-1274` |
| F21 | Resumes of an empty-branch room | `RESUME_ITERATION_LIMIT` = 3 | `audit/hold.py:40`, `:205` | resume | each `/run` resets a 300-step budget (`8842d4fea` 2026-09-16) | L: `EMPTIES_PER_SIG` = 2 counts empty rooms by cause |
| F22 | Replace a stranded room once; retry a finished-empty room once | state marks `replaced[task]`, `retried[task]` | `R/audit/stranded.py:158`; `R/audit/finished.py:88,133,144` | dispatch | baseline; `22161d410` | L for stranded; N for `finished.py` (the ladder's front end) |
| F23 | Watcher heartbeat age stops the unread clock | `WATCHER_STALE_S` = 3600 | `R/audit/config.py:29` | audit verdicts | `c64db5ffd` 2026-10-15 | N |
| F24 | A room's 404 counts after three answers five minutes apart | `GONE_404_LIMIT` = 3, `GONE_404_SPACING_SECONDS` = 300 | `config.py:200,204`; `R/records.py:87,93` | retire a goal record | `6cbe95b79` 2026-09-21, `b6a387ad3` 2026-09-22 | U: the model's "unreadable is unknown" may cover it; record retirement is not in the design |
| F25 | A room waits for a lane missing from the router | `LANE_WAIT_STEPS` = (30, 60, 120, 240, 480), `LANE_WAIT_MAX` = 3600, `LANE_WAIT_CAP` = 600; reaper clears rows over the bound | `R/lanes.py:177,243-266`; `config.py:611-612` | resume | `b6a387ad3` 2026-09-22 | D: `C/lane_wait.py:91` `BACKOFF` (2,4,8,15,30 s) and `rig-stale-holds` copy; N: the lane-missing case is infra |
| F26 | Unexplained pause: wait, resume once, close | `UNEXPLAINED_MIN` = 15, `REPEAT_H` = 1.0, `CLOSE_H` = 24, `PAUSE_SWEEP_DRY_RUN` | `R/unexplained.py:22-24`; `H/rig.conf:76` | resume, close | a quick pause in the canvas page is not undone at once (`800f20048` 2026-10-19) | N for wait and resume-once; D for `CLOSE_H` (H13, H14, H19 close the same rooms at 24 h and 6 h) |
| F27 | Stall rungs (a running room that stops) | `STALL_SILENT_SECONDS` = 2700, `STALL_TOOL_SECONDS` = 5400, `STALL_ERROR_SECONDS` = 600, `STALL_PROOF_SECONDS` = 600, `STALL_SETTLE_SECONDS` = 12 | `config.py:289-304`; `stall.py:447-455` | resume (revive) | `65487ebef` 2026-09-21; `f9f75c577` 2026-10-11 | N: mid-run liveness; the ladder acts on ended attempts; D: H09 (silence figures, cluster 1) |
| F28 | No-commit rungs | `NO_COMMIT_RUNG1/2/3` = 50 / 100 / 150 calls | `config.py:279-281`; `stall.py:227-231` | nudge, condense, stop | room a82e6190 made 315 calls with 0 commits (`8842d4fea` 2026-09-16) | N: mid-run; D: F11, F12, D17 `FAILURE_MIN_CALLS` = 50 (the dispatcher says it reuses this number) |
| F29 | Two spacings for pushing into a room | `INJECT_COOLDOWN` = 120; `GOAL_COOLDOWN` = 300 | `config.py:259,451`; `R/room.py:115-120`; `stall.py:659-660` | nudge, goal redrive | baseline | D: each other |
| F30 | Out-of-steps credit, once per room | stamp `steps_out` / `steps_out_skipped` | `R/handover.py:133-163`; `R/common/ladder.py:158-161` | heir, ladder input | owner 2026-10-21 | N: the ladder's own input (and the one cause the dispatcher cool-off does not see, section 1) |
| F31 | An unanswered owner question | `CONFIRM_WAIT_S` = 900; `ASK_DEFAULT_WAIT` = 10 (min) | `R/canvas.py:830,869`; `config.py:359`; `R/telegram/ask.py:412,449` | resume | pie-js-40 waited a day on one command (`b4235fad4` 2026-10-17) | D: each other (15 vs 10 min for "the owner did not answer"; also V05, M06) |
| F32 | Room create retries | `CREATE_ATTEMPTS` = 3, `CREATE_BACKOFF` = 5 | `config.py:580-581`; `R/dispatch.py:931,946-949` | dispatch | a slow filesystem timing out the worktree (`15b9ecdba` 2026-09-21) | N: infra |
| F33 | A parked task pauses its running rooms | `PARKED_SWEEP_SECONDS` = 300 | `R/review/parkhold.py:27`, `:106-112` | resume (stops spend) | a park closed the doors but a running room went on for hours (`d2990a32f` 2026-10-18) | N: also P-side |
| F34 | Task parked or waiting for a person: no heir, no re-evaluation | no constant (`task_parked`, `waits_for_merge`) | `R/common/handover_hold.py:36`; `handover.py:248-263` | heir | `d2753a985` | S: reads "task state / next actor" |
| F35 | Operator stop and pause records | `operator_stopped`, `paused_by` (no clock) | `R/records.py:880-928`; `common/places.py:55,105` | resume, heir | `800f20048` | S: "who holds the room" (design never-closed list) |
| F36 | Out-of-steps owner card and notice | `OUTOFSTEPS_SWEEP_EVERY` = 300 | `R/panel/roomstops.py:35,264,324`; `H/review-server:1215` | owner card, resume | a room that runs out of steps can be continued, requeued or deleted (`6045abd2d` 2026-09-27) | U: the ladder now climbs these rooms by itself; the card may be stale (card actions not read) |

### 3.3 Review

| ID | Rule | Constant = value (override) | file:line | Gates | Why (commit) | Verdict |
|---|---|---|---|---|---|---|
| V01 | No second reviewer while one started and is still due | `REVIEW_RESTART_S` = 10800 | `R/review/start.py:37`, `:102`, `:558` | review | four reviewers on one room on 2026-10-15 (`a80e5d1cb`) | D: V02, V03, V04 (reviewer-not-answering, cluster); S: "is it dead" |
| V02 | Reviewers started with no verdict, per branch | `REVIEW_MAX_VOID` = 3 (setting); literal `void >= 2` stops reviewing the head | `config.py:532`; `start.py:155`; `R/review/landing.py:348-352` | review | eight reviewers on one dead room (`ed76e4f7c` 2026-09-22) | D: two counters (3 and 2) for the same void |
| V03 | A reviewer with no event for 10 min is hung | `REVIEW_STALE_MINUTES` = 10 | `config.py:533`; `R/review/watch.py:69-87` | review | origin unknown (baseline) | D: V01, V04; S: `room_dead` |
| V04 | Reviewer idle/error/stuck: 15 min, one retry, 15 more, then retire | `REVIEWER_STUCK_GRACE_MINUTES` = 15 | `config.py:575`; `R/review/watchdog.py:73-82`; `lifecycle.py:60-74` | review | a gateway hiccup left a reviewer in `error` (`489bc9f17` 2026-09-27) | D: V01, V03; S |
| V05 | A reviewer that "finished" in under 30 s is no verdict | `REVIEW_MIN_SECONDS` = 30 | `config.py:539`; `R/review/verdict.py:230` | review | two empty reviewers (`b325241cd` 2026-09-13) | N |
| V06 | Second review of a weak approval: ask again, then the owner | `SECOND_RETRY_S` = 300, `SECOND_PENDING_MAX_S` = 21600 | `R/review/start.py:419-420`, `:511`, `:556` | review | `d7e281aa0` 2026-10-21 | U: not a failed attempt, so the ladder does not decide it; why 6 h is not stated; D: M06 (6 h) |
| V07 | A head the reviewer could not start for stays unreviewed | no constant (`review_no_place`) | `start.py:348` | review | `4ea6b5f05` 2026-10-12 | N: waits on state |
| V08 | Rejudge a weak-approval refusal under the new tolerance, once per head | no constant (`review_rejudged_head`) | `start.py:517-543` | review, merge | author tolerance (2026-10-22, not in the archive) | U: looks transitional |
| V09 | Three distinct red heads make a reviewer look anyway | `RED_HEADS_BEFORE_REVIEW` = 3 | `R/gate/check.py:482`, `:499` | review | a check that can never pass would get no rung (`f1a993915` 2026-10-13) | N: feeds the ladder |
| V10 | Reviewer pass cadence | `REVIEWER_WATCH_EVERY` = 180, `REVIEWER_PACE_EVERY` = 20 | `config.py:326,328`; `stall.py:518`; `R/supervise/reviewpace.py:51` | review pacing | `2753d1bcd` 2026-09-27; `291b762bd` 2026-10-18 | N: read cadence |
| V11 | A repeated verdict on a landed head is not a round | no constant | `R/review/lifecycle.py:41` | review | three side-by-side reviewers (2026-10) | N |
| V12 | Re-open a head settled without review | none (manual `H/review-unsettle --apply`) | `H/review-unsettle` | review | a bug fixed 2026-10-12 | U: delete when nothing needs it |

### 3.4 Gate and measurement: "ask again later"

| ID | Rule | Constant = value | file:line | Gates | Why (commit) | Verdict |
|---|---|---|---|---|---|---|
| G01 | A refused tree is answered from the record for 10 min | `RETRY_SECONDS` = 600 | `R/gate/tree.py:29`, `:100` | fix round, resume, place | `c0b13fb07` 2026-09-26 | D: the retry family (cluster 2) |
| G02 | Failed-closed room is not stopped again; working_dir probe pacing | `FAILED_CLOSED_AGAIN_S` = 3600, `WORKING_DIR_EVERY_S` = 120, `WORKING_DIR_CONFIRM_MAX_S` = 600, `WORKING_DIR_BACKOFF_S` = 900 | `gate/tree.py:133-136` | resume | `a9f3c6f37`, `8711fc5e6` 2026-10-14 | N |
| G03 | A tree that did not come back is re-added; a runner that could not start is not asked again | `RESTORE_RETRY_S` = 900, `UNMEASURED_RETRY_S` = 600 | `R/gate/check.py:47-48`, `:222`, `:324-330` | merge (measurement) | `9d069de8d` 2026-10-10; `88bf3b6fd` | D: cluster 2 |
| G04 | A library project's "not measured" is kept per head for an hour | literal 3600 | `R/gate/tests.py:189` | merge | `6467fc910` 2026-09-24 | D: cluster 2 |
| G05 | A base run that gave no verdict is asked again | `RETRY_S` = 600 | `R/onbase.py:37` (+ `gate/basered.py:97`) | dispatch, fix round | the rig's own fault is asked again | D: cluster 2 |
| G06 | A measurement that said "unknown" is not repeated more often than | `MEASURE_RETRY_S` = 1800 | `R/merge/policy.py:857`, `:880` | merge | `4a7b4813c` 2026-10-11 | D: cluster 2 |
| G07 | Breaker measuring attempt: repeated, dropped | `BREAKER_SETTLE_RETRY_S` = 600, `BREAKER_SETTLE_MAX_S` = 5400 | `R/merge/breaker.py:40-41`, `:222`, `:341` | merge | `26ad37445` 2026-10-18 | N; D: the 600 (cluster 2) |
| G08 | Refresh a stale branch | `RETRY_S` = 300, `BASE_REFRESH_BEHIND` = 25 | `R/gate/refresh.py:42,64,153,176` | fix round, resume, merge | a stale branch kept a base-repaired file for six days (`afb3b5c8c` 2026-10-18) | N |
| G09 | Hygiene clean-up the room skipped | `CLEAN_TRIES` = 3 | `R/gate/hygiene.py:555` | merge | `c650acf84` 2026-10-10 | N |
| G10 | Measure job lost, launched at most twice, pruned | `JOB_MAX_AGE_S` = 2700, `JOB_MAX_ATTEMPTS` = 2, `JOB_KEEP_S` = 172800 | `R/common/measurejob.py:25-27` | dispatch (measurement hold) | `448e17bee` 2026-10-14 | N |
| G11 | Rig step stamps (they hold the place while a step runs) | `STEP_FLIGHT_S` = 7200; check ttl 6400; validate/lint/autofix 600; merge and conflict 1800; gate full run `len(apps)*4*1600+300` | `R/common/places.py:216`; `gate/check.py:335`; `gate/validate.py:195,319,388`; `merge/finish.py:461,885`; `merge/conflicts.py:469`; `gate/tests.py:193,672` | place | a dead process's stamp must expire | S: "step in flight holds the place" (`places.step_in_flight` is already named in the design) |
| G12 | Hygiene, regression, pre-review, validate: once per head | no constant, `SIDE_CAP` = 2 | `gate/hygiene.py:640-669`; `gate/rounds.py:334,422-453`; `gate/validate.py:162-250` | fix round, merge | `faddf7e02` 2026-09-30; `5e96d09cb` 2026-10-04 | N |
| G13 | Base-red park lifts when the base head moves and the check no longer dies the same way | no constant | `R/gate/basered.py:216` | dispatch, fix round | six days stuck on a base-caused red | N: by cause; D: D21 is a clock beside it |

### 3.5 Merge

| ID | Rule | Constant = value (override) | file:line | Gates | Why (commit) | Verdict |
|---|---|---|---|---|---|---|
| M01 | Auto-merge happens after a delay; "stop" cancels | `AUTOMERGE_DELAY_MINUTES` = 30 | `config.py:434`; `R/decide.py:325,334` | merge | the owner's veto window (`1f39c9318` 2026-09-27) | N |
| M02 | Auto-merge pass cadence and budget | `AUTOMERGE_EVERY` = 300, `AUTOMERGE_PASS_BUDGET` = 120 | `R/loop.py:370,386`; `decide.py:81,279` | merge | cadence raised 2026-11-13 after live passes probed 15 projects every ~68 s without acting; earlier origins `2bbf9ebff` 2026-10-05; `3a2a25346` 2026-10-15 | N |
| M03 | A failing automerge condition for 30 min is a standing block, the owner is asked | `AUTOMERGE_BLOCK_AFTER_S` = 1800 | `R/merge/policy.py:237`, `:255` | merge, owner card | a preview that could never build held a green room two days (`ad301f59e` 2026-10-18) | U: a state change done by clock; "waiting for preview" needs some bound, not necessarily this one |
| M04 | `stopped` and `refused` holds last until head or gate moves | `AUTOMERGE_STICKY_HOLDS` | `policy.py:269`, `:284` | merge | repeating cards every 34 min (`1ca290d8f` 2026-10-18) | N: keyed by state |
| M05 | Automerge daily cap | `AUTOMERGE_DAILY_CAP` = 0 (off) | `config.py:437`; `policy.py:175-180` | merge | owner 2026-10-18: a count slows good merges as much as bad; the breaker replaced it | U: dead at 0; delete |
| M06 | Merge card re-raised after owner silence | `RERAISE_MERGE_AFTER_S` = 21600 | `R/decide.py:868`, `:882` | merge, notification | "the only way left to move a task the dispatcher holds" (`34e8bb1a8`) | N; D: V06 (6 h), F31 (owner did not answer) |
| M07 | The merge question is asked once per head and gate | no constant (`merge_asked_key`, `nomerge_told_key`) | `decide.py:895-950` | merge, notification | `c7449d91a` 2026-09-12 | N |
| M08 | "Is this room merged?": caches of the answer | `NO_TTL_S` = 120; `CHECK_EVERY_S` = 1800; nightly `merge-crosscheck --days 3` | `R/common/mergetruth.py:141`; `R/merge/seen.py:20`; `H/merge-crosscheck:142` | merge, dispatch | `1537881ea` 2026-10-19 | D: three caches and a nightly job for one fact; S: role `done` derives merged from refs |
| M09 | Wait before the dependency refresh after a manifest merge | `REFRESH_DELAY_S` = 30 | `R/merge/finish.py:375`, `:417` | merge | the app host reads the tree over a mount (`de0e6dd71` 2026-10-13) | N: mount-lag workaround |
| M10 | One resolver outstanding per conflict state | no constant | `R/merge/conflicts.py:134` | merge | mirrors `merge_ask_key` | N |
| M11 | Unattributed file in a main tree | `UNKNOWN_DAYS` = 3, `SLACK_S` = 600 (and `mergetruth.SLACK_S` = 120), sweep `UNKNOWN_DIRT_SWEEP_SECONDS` = 21600 | `R/merge/dirt.py:50,53`; `sweeps.py:359` | notification | `818ae0968` 2026-10-11 | N |
| M12 | An heir's approval counts only for its own head | no constant | `R/merge/heirok.py` | merge | pie-js-40 merged a head with a predecessor blocker | U: overlaps design B1(d) "eligible attempt"; the design does not name it |
| M13 | Card preview lifetime and rebuild backoff | `CARD_PREVIEW_MINUTES` = 240; `PREVIEW_RETRY_BACKOFF_S` = (300, 900, 2700, 3600); `remove_tries` 5 | `config.py:514`; `R/preview.py:27,59-72,394` | merge | `6467fc910`; `0e51c3209` 2026-10-18 | N; D: the build-retry backoff is a third curve (F14) |
| M14 | Park closes with its task | `GONE_CONFIRM_S` = 1800, `KEEP_CLOSED_S` = 2592000 | `R/common/parkclose.py:29-30` | dispatch, notification | `e91fba0ef` 2026-10-18 | N |
| M15 | A finished room's work is "pending" until the bridge records its look | `LEFT_WORK_GRACE` = 7200 | `R/records.py:1174,1177` | review, merge | `b0def0a97` 2026-10-12 | D: D06 `LOOK_GRACE_S` = 7200, one of the two goes |

### 3.6 Which room holds the place, and when a room is closed (they block the next attempt)

| ID | Rule | Constant = value (override) | file:line | Gates | Why (commit) | Verdict |
|---|---|---|---|---|---|---|
| H01 | A silent room keeps its place | `HOLD_SILENT_MIN` = 360 (env `AUTODISPATCH_PAUSED_HOLD_H`) | `R/common/places.py:215`, `stale()` `:272-288` | place, dispatch | a stale pause released its project (`72c6d8055` 2026-09-27, `1c03606d6` 2026-10-13) | S: design step 12 deletes it |
| H02 | An heir that sits silent holds its place | `HEIR_HOLD_H` = 1.0 | `places.py:214` | place | two clean-round heirs sat paused 10-13 h (`5c78af75e`) | S |
| H03 | Errored room holds its project | `ERROR_HOLD_H` = 6; `TRANSIENT_HOLD_MIN` = 20 | `R/common/stale.py:24-25` | place, dispatch | `af9a261a5` 2026-10-04; `96cfed09e` 2026-10-18 | S: not in the design's step 12 list (gap) |
| H04 | A dead task's claim stops holding a project | `CLAIM_STALE_HOURS` = 6 | `config.py:454`; `R/git.py:587` | place | baseline | S; D: H01 |
| H05 | A finished room is dropped from supervision | `ROOM_IDLE_DROP` = 21600 | `config.py:166`; `R/loop.py:122,126` | resume | `c0b13fb07` 2026-09-26 | S; D: H01 |
| H06 | An errored room is adopted only when fresh | `ROOM_ERROR_FRESH` = 900 | `config.py:165`; `loop.py:130-134` | resume | `c0b13fb07` | S |
| H07 | Pause record slack | `PAUSE_SLACK_S` = 1800 | `places.py:106` | place | `800f20048` | N |
| H08 | Grant for a start the canvas does not show yet | `PLACE_GRANT_S` = 600, `TASKLESS_GRANT_S` = 60, `GRANT_LOCK_WAIT_S` = 30 | `R/admission.py:28-30,352` | place | canvas lag (`b4d6ac81f` 2026-10-04) | N: canvas lag still exists; the model must account for a start not yet visible |
| H09 | "Is this room dead": the one rule the design keeps | `QUIET_MIN` = 2, `STUCK_MIN` = 15 (policy `room_quiet_min`, `room_stuck_min`, per-lane limits) | `R/panel/states.py:38-39,97-106,257-278` | place, state | design B1 table | N: the survivor; everything in cluster 1 should read it |
| H10 | Room-looks-wrong report (never acts) | `STALE_IDLE_MIN` = 60, `RUNAWAY_CALLS` = 1500, `RUNAWAY_HOURS` = 96 | `R/dispatcher/rooms.py:284,296`; `rig-autodispatch:488-497` | notification | `9ff765506` 2026-09-26 | D: H09; report only |
| H11 | A stuck room is counted as using a lane until a later tick shows it unchanged | one-tick proof | `rooms.py` `stuck_still_calling`; `rig-autodispatch:445-470` | place (fleet cap) | `9ff765506` | S |
| H12 | Superseded older attempt closes | `DEFAULT_HOURS` = 24 (setting `SUPERSEDED_CLOSE_HOURS`) | `R/superseded.py:21`; `H/room-superseded-close:276` | close | `9eb6cf0c0` 2026-10-10 | S; D: `closeplan.GRACE_H` = 6 |
| H13 | Stale room closes | `STALE_HOURS` = 24 (setting `STALE_SWEEP_HOURS`), `STALE_SWEEP_DRY_RUN` = 0 in `rig.conf` | `superseded.py:176`; `room-superseded-close:220`; `H/rig.conf:73` | close | baseline; `74035b838` 2026-10-18 | S; D: H12, H14, H19 |
| H14 | Room whose task is done closes | `DONE_HOURS` = 1.0 (setting `TASK_DONE_CLOSE_HOURS`) | `superseded.py:120`; `room-superseded-close:182` | close | `0166d40d6` 2026-10-11 | S; D: `closeplan.TASK_DONE_CLOSE_H` = 1.0 (same value, two constants today) |
| H15 | Sweep never ends a working room | no constant (`treekeep.keep_why`, `live`) | `superseded.py:23-25,56-62` | close | `9eb6cf0c0` | S: the design's "never closed" list |
| H16 | Conversation retire | `RETIRE_IDLE_HOURS` = 6, `RETIRE_ERROR_HOURS` = 24, `RETIRE_KEEP_LAST` = 6 | `S/conv-retire.service` (ExecStart) | close | `9a80083fd` 2026-10-05 | U: a fourth idle-room clock; not checked whether it touches the rooms `closeplan` does |
| H17 | Stale-holds sweep carries copies of other tools' bounds | `DEFAULT_GRACE_H` = 1, `DENY_RECHECK_GRACE_H` = 30, `PIN_DAYS` = 1, `PAUSED_HOLD_H` = 6, `LANE_WAIT_MAX_S` = 3600, `NOTIFY_REPEAT_S` = 24 h | `H/rig-stale-holds:133-138` | resume (lifts a hold past its expiry) | `8a550b42b` 2026-09-27 | D: `places.HOLD_SILENT_MIN` and `config.LANE_WAIT_MAX` copied by value; a backstop for clocks this inventory wants removed |
| H18 | New state-model clocks | `closeplan.GRACE_H` = 6.0, `TASK_DONE_CLOSE_H` = 1.0; `invariants.INPUT_STALE_S` = 300, `LEFTOVER_S` = 86400, `MERGED_OPEN_S` = 7200, `TOLD_BUILDS` = 2; `roles.CANVAS_FRESH_S` = 120, `ORPHAN_BUILDS` = 3 | `R/state/closeplan.py:18-19`; `invariants.py:26-29`; `roles.py:30-31`; `model.py:237` | close, alarms | `bdb8960b2` 2026-10-22 | N for the state model; D: `GRACE_H` vs H12-H14 and F26; `INPUT_STALE_S` 300 vs `CANVAS_FRESH_S` 120; `MERGED_OPEN_S` 2 h vs `DONE_HOURS` 1 h; `close_grace_h` unwired |
| H19 | Orphan scan | `ORPHAN_SCAN_SECONDS` = 180, `ORPHAN_GRACE_SECONDS` = 180, `ORPHAN_FRESH_HOURS` = 24 | `config.py:613-617`; `R/telegram/poller.py:145,195,204` | other (Telegram topics) | baseline | U: not mapped to a state-model role |
| H20 | Preview and test slot life | `PREVIEW_FINISHED_HOURS` = 6, `PREVIEW_MAX` = 6, `tests.slot_ttl_hours` = 2 vs `SLOT_IDLE_HOURS` = 24 | `config.py:518-519`; `R/previewgc.py:18-19`; `settings.py:132`; `H/rig.conf.example:97` | close | `4b7cadd3c` 2026-10-11 | N; D: the two slot figures |

## 4. Group B: rules that protect resources

| ID | Rule | Constant = value | file:line | Gates | Why (commit) | Verdict |
|---|---|---|---|---|---|---|
| P01 | Fleet cap and project limits | `rooms.max_running` = 2 (1-4), `rooms.count_reviewers`, `project.parallel_rooms` = 1 (1-3) | `R/common/settings.py:125,140,185`; `R/common/places.py:39` | dispatch, place | the agent server's API goes from 0.04 s to 60 s per read at 3-4 rooms | N |
| P02 | One request's wall clock through the lane chain | `CHAIN_SECONDS` = 240, `MIN_LINK_SECONDS` = 20, `LEAD_SECONDS` = 900 | `C/chain_deadline.py:65-67`; `C/lane_wait.py:85-86` | request walk | room patience 300 s less margins (`b529159f8` 2026-09-26; `a3942beef` 2026-10-04) | N; D: the first two are defined in two files |
| P03 | Waiting for a lane or link inside a request | `LANE_WAIT_STAGGER` = 1, `LANE_WAIT_JITTER` = 1, `BACKOFF` = (2,4,8,15,30), `MAX_WALKS` = 8, `NO_WAIT_LANES` = review-static, arbiter; client class waits 20 s | `C/lane_wait.py:88-95`; `C/caller_classes.py:36-39` | request walk | 45 sleepers must not wake together (`99119a9ca` 2026-10-04) | N |
| P04 | Hold a model after its 429 | `HOLD_FIRST` = 60, `HOLD_MAX` = 900, `HOLD_DAY_MAX` = 25 h, `KEY_WAIT` = 5, `REPAIR_EVERY` = 900 | `C/quota_gate.py:140-142,394,492` | place (a link returns) | `884ea3a5a`, `46c95f2db` 2026-10-04 | N |
| P05 | Re-ask a spent provider | `RECHECK_HOURS` = 6, `MONTHLY_RECHECK_HOURS` = 24, `OWNER_RECHECK_HOURS` = 1, `CREDIT_RECHECK_HOURS` = 6; quota-replan `GRACE` 20 min, `RETRY` 15 min, `OWNER_RECHECK` / `OTHER_RECHECK` 3600 | `C/quota_gate.py:129-130,279`; `C/quota_state.py:515`; `C/quota-replan:63-66` | place | `38dae5b46` 2026-10-04; `c7ee28872` 2026-10-06; `b8c96ebb4` 2026-10-06 | N; D: 6 h defined in two files, 1 h in two files |
| P06 | Learned limits lapse; cooldowns are bounded | `LAPSE` = 12 h, `SAMPLE_TTL` = 48 h, `MIN_SAMPLES` = 5; `CEILING` = 900; plan dwell 24 h; key episode 30 min / 3 fails / 6 h; `KIND_BELIEVED` = 90 d; per-day pacing of long windows (`quota-watch:538-571`) | `C/model_throttle.py:27-34`; `C/cooldown_bound.py:58`; `C/plan_gate.py:25`; `C/key_health.py:32-36`; `C/quota_state.py:611` | place | `452a95a33` 2026-09-21; `1b6efc93d` 2026-09-22; `4267bb0a1` 2026-10-11; `31677970d` 2026-10-17 | N |
| P07 | Probe and sweep budgets | `PROBES_PER_MONTH` = 5; sweep reserve `DEFAULT_RESERVE` = 0.5, `UNKNOWN_GRACE` = 20; `NOT_SERVED_BACKOFF_DAYS` = (2, 7, 21, 60) | `C/copilot_quota.py:31-32`; `core/lib/budget_gate.py:60,66`; `core/lib/tool_probe.py:694` | place | idle probing spent 29% of a day (`db5bfb8e7` 2026-09-21) | N; U: the backoff days (does the planner read them?) |
| P08 | Stream cut at the row timeout; access gates | row `timeout` 120 s on agent lanes; last-chance and lead by key alias (no clock) | `C/stream_deadline.py:49-100`; `C/last_chance_gate.py`; `C/lead_gate.py:47-51` | request walk | `a3942beef` | N |
| P09 | Lane gate on the rig side | `LANE_GATE_TRIES` = 4; lane-pause `until`; follow script pause 3600 (literal) | `knobs.py:81`; `H/canvas-lane-follow:606` | dispatch | `df790dd09` 2026-10-07 | N; U: the literal 3600 has no name |
| P10 | Canvas restarts only when idle | `IDLE_MINUTES` = 30, `MAX_UPTIME_HOURS` = 24, `HANG_MINUTES` = 120, `API_DOWN_*` 3 / 10 min, `MIN_RESTART_GAP_HOURS` = 6; `CANVAS_RESTART_WINDOW` = 15 min | `H/canvas-watch:39-57`; `H/canvas-lane-follow:400` | resume | `4d41ce935` 2026-10-03; `f5f2e17d9` 2026-09-29 | N |
| P11 | goal-watch concurrency and time boxes | `GOAL_WATCH_JOBS` = 2, `FILL_MAX` = 240, job timeout 10500, quiesce `WAIT` 900 / `JOBS_WAIT` 90 / `STALE_S` 1890 | `H/goal-watch-run:53-67`; `H/goal-watch-quiesce:45-46` | review, merge | `d89a074bf`, `e4a99e65b`, `cfaffcd70` 2026-10-13 | N |
| P12 | Step limit and checkpoints | `TASK_ITERATIONS` = 300; `CHECKPOINT_SECONDS` = 600 | `config.py:578,287`; `R/git.py:524` | room | `25a45797f` 2026-10-03 | N: the step limit is the unit the ladder's "out of steps" counts |
| P13 | Arbiter and scout time boxes | `ARBITER_DAILY_CAP` = 5; `plan_timeout_s` = 600, `plan_deadline_s` = 900 | `config.py:571`; `R/review/arbiter.py:212`; `R/scout.py:81-82` | review, dispatch | `4d40878f4` 2026-09-28 | N |
| P14 | Reviewer-floor and route-rating windows (do not delay a review) | `LANE_FLOORS_FRESH_S` = 86400, `WINDOW_DAYS` = 30, `MIN_ROUNDS` = 10, `MIN_ROOMS` = 6, `UPPER_MAX` = 0.35, `FRESH_HOURS` = 48 | `R/review/independence.py:126`; `R/review/routerating.py:28-33` | review (choice) | `f91411f49` 2026-10-21; `c98175c0c` 2026-10-18 | N; U: the demotion guard is inert while mode is `shadow` (live mode not read) |
| P15 | Rating settle | `SETTLE_HOURS` = 6, `SINCE_DAYS_DEFAULT` = 30 | `H/model-outcomes:77-78` | rating | `c45b29060` 2026-10-19 | N |
| P16 | Lane-wait rows reaper | rows over `LANE_WAIT_MAX` cleared | `R/lanes.py:243-258` | resume | `b6a387ad3` | U: whether `rig-state` carries lane waits |
| P17 | Test and slot caps | `RIG_TEST_MAX_PARALLEL` = 2, `RIG_TEST_TIMEOUT` = 2700, `SLOTS_MAX_GB` = 8, `DOCKER_BUILD_CACHE_GB` = 3 | `H/rig.conf.example:76-78,98,102` | test runs | memory: "max 2 slots" | N |
| P18 | App-host guard bounds | `STOPPED_CONFIRM` = 2, `DEAD_PROBES` = 5, `BOOT_GRACE_S` = 300, `BACKOFF_BASE_S` = 600, `BACKOFF_MAX_S` = 14400, `MAX_PER_DAY` = 4; vendor loop 5 per 10 min | `H/rig.conf.example:106-121` | VM 105 restarts | bounds `qm` actions | N |
| P19 | Bridge-side budget read | `BUDGET_CHECK_SECONDS` = 600; `HOST_WATCH_SECONDS` = 300 | `config.py:361,619`; `R/lanes.py:78-100`; `stall.py:776` | read cadence | baseline | N |
| P20 | Rooms' own LLM retries | `SDK_LLM_RETRIES` = 6, wait 8-30 s, multiplier 8 | `config.py:341-345` | inside a room | `5ee4f3b0e` 2026-10-06 | N |
| P21 | Tree and workdir cache | `HOME_GONE_TTL_S` = 600; `TOMBSTONE_TTL` = 600 | `R/git.py:1322`; `config.py:112` | read cadence | baseline | N |
| P22 | Overnight and weekly planner timers | see section 7 | | place | | N |

## 5. Group C: UX and notification pacing

| ID | Rule | Constant = value | file:line | Gates | Why (commit) | Verdict |
|---|---|---|---|---|---|---|
| U01 | The dispatcher's `tell()` throttles per kind | `every_h` default 6; 1 (`breaker-cleared`), 6 (`refused`), 12 (`lane`, `budget`, `audit`), 24 (`released_pauses`), 8760 (`stale-<cid>`, `scout-blocked`, `scout-assumed`, `rig-gap-*`, `split-*`), 876000 (`breaker`, once per trip) | `R/dispatcher/explain.py:112`; `H/rig-autodispatch:319,363,370,378,387,432,483,505,644,687`; `scouting.py:220,284,289`; `eligibility.py:258`; `picking.py:187` | notification | the same situation worded differently each run | D: U02, U03 |
| U02 | Same message folded for N hours | `merge_s` = 6 h (`card_note`, `say_conv`, `send_card`), 2 h (`announce_orphans`) | `R/common/noticerules.py:44-47` | notification | owner rule 2026-10-20 (`39c3e0180`) | D: U01, U03 |
| U03 | rig-notify folds a repeat for 24 h; per-script "seen today" sets | 24 h (rig-notify), `NOTIFY_REPEAT_S` = 24 h (`rig-stale-holds`), model-watch-notify `STALE_MINUTES` = 180 | `H/rig-stale-holds:138`; `H/model-watch-notify:40` | notification | | D: U01, U02 (four dedupe layers) |
| U04 | Quiet hours and digest | `quiet_hours` off, 23:00-08:00 Europe/Kyiv; held list capped 300 | `R/common/settings.py:212-216`; `R/notify.py:138-154,253-300,369-373` | notification | `d6a382a8e` 2026-09-24 | N |
| U05 | Spool of room notices from host scripts | `SPOOL_PER_PASS` = 10, `SPOOL_RETRY` = 60, `SPOOL_STALE` = 3600; rig topic retry 600; receipt row per 600 | `R/notify.py:710-712,197,210,382,406` | notification | `bf034de6a`, `15cd23bc2` 2026-10-11 | N |
| U06 | Telegram send pacing | `TG_PER_MIN` = 18; 429 retried twice if `retry_after` <= 60 s; stream edits 2.5 / 30 / 20 s, stale 90 s | `config.py:160,232-237`; `R/telegram/transport.py:36-83` | notification | baseline | N |
| U07 | The "not eligible" table prints on change or hourly | `SKIP_TABLE_EVERY_S` = 3600 | `R/dispatcher/explain.py:87,106` | journal | 36k journal lines in 3 days (`4d41ce935`) | N |
| U08 | A nudge is not told twice | `STUCK_QUIET` = 60, `STUCK_WINDOW` = 900, `INJECT_COOLDOWN` = 120, `REPEAT_TEST_AT` = 3, `RE_READ_AT` = 8, `BATCH_WINDOW` = 12 / `BATCH_HINT_AT` = 9, `HEAVY_STEP_TOKENS` = 80000, `NOTES_MIN_CALLS` = 15 | `config.py:254-265,330`; `R/supervise/nudges.py:65-70,114-140,244,293,550`; `testloop.py:25-45` | nudge | baseline; `291b762bd` | N |
| U09 | Step-budget notes | `BUDGET_RUNGS` = 0.5, 0.75, 0.9; `BUDGET_PROBE_STEPS` = 20 | `config.py:286`; `nudges.py:586,626-651` | nudge (log only to the owner since `ae268382f`) | `d7151ee70` 2026-10-18 | N |
| U10 | "Waiting for a person" log line; watchdog wake debounce | `DONE_QUIET` = 3600; `WATCH_DEBOUNCE` = 45 | `config.py:463`; `R/handover.py:260,1341`; `R/common/due.py:64` | log, a file mtime | baseline | U: both throttle only a log line or a file touch; delete candidates |
| U11 | Silent-finish report ask | literal 120 s; once per task | `R/loop.py:806`; `nudges.py:417-445` | nudge | baseline | N |
| U12 | Basebroken announce once per (head, failure) | no constant | `R/basebroken.py:73-88` | notification | `f67e36ad7` | N |
| U13 | Task hold refusals told once | `HOLD_REFUSALS` file keyed by signature | `R/admission.py:186,247` | notification | | N |
| U14 | Inbox "closed" note once per room | `INBOX_CLOSED_TOLD` | `R/panel/pageactions.py:106-121` | notification | `903edb69d` 2026-10-14 | N |
| U15 | Panel mirrors the audit's hold limits | `HOLD_LIMIT_DISPLAY` = 20, `HOLD_MAX_AGE_H_DISPLAY` = 6 | `H/review-server:1273-1274` | display | `9f1c1cec2` | D: `audit/hold.py:23-24` (a copy that can drift) |
| U16 | Idle alarm | `RIG_IDLE_HOURS` = 24, `REMIND` = 12 h | `H/rig-idle-alarm:31-33` | notification | `9fc19f6c6` 2026-09-21 | N |
| U17 | Overseer | `WINDOW_HOURS` = 24, `MAX_DRAFTS` = 3, `ESCALATE_AFTER` = 3, `AGED_DAYS` = 7 | `H/rig-overseer:144,157,771,819,836` | notification | `04b268f59` 2026-09-21; `9a45332d4` 2026-10-19 | N |
| U18 | Room-failure digest and early threshold | `DAYS` = 14, `EARLY_MINUTES` = 20, `EARLY_CALLS` = 60; weekly digest | `H/room-failures:56,84,590` | measurement | | D: F04 (30 calls) |
| U19 | Dispatcher nudge failure told once per 5 min | 300 | `R/common/dispatchnudge.py:221-224` | notification | `d04bbf881` | N |
| U20 | Panel notices fold by key; unread counts distinct subjects | no timer | `R/panel/notices.py:166-226` | display | | N |
| U21 | Out-of-steps and card notices | see F36 | | | | U |
| U22 | Host memory and idle alarms repeat | `HOST_REPEAT_SECONDS` = 3600 | `config.py:620` | notification | baseline | N |
| U23 | Telegram topic liveness caches | `TOPIC_ALIVE_TTL` = 600; `is_forum` 1 h | `R/telegram/topics.py:144,37` | notification | | N |
| U24 | Room preview card expiry says "expired" | `CARD_PREVIEW_MINUTES` = 240 | see M13 | | | N |

## 6. Where the same question has many rules (the clusters)

1. **"Is this room dead or silent"** has at least 25 constants over 10 distinct figures: 2 min (`QUIET_MIN`), 10 min (`REVIEW_STALE_MINUTES`), 15 min (`STUCK_MIN`, `UNEXPLAINED_MIN`, `REVIEWER_STUCK_GRACE_MINUTES`, `UNSTARTED_ROUND_GRACE_S`, `ROOM_ERROR_FRESH`), 20 min (`TRANSIENT_HOLD_MIN`), 45 min (`STALL_SILENT_SECONDS`), 60 min (`STALE_IDLE_MIN`, `HEIR_HOLD_H`, `TRANSIENT_FIRST_MIN`), 90 min (`STALL_TOOL_SECONDS`), 3 h (`REVIEW_RESTART_S`), 6 h (`HOLD_SILENT_MIN`, `ERROR_HOLD_H`, `CLAIM_STALE_HOURS`, `ROOM_IDLE_DROP`, `HOLD_MAX_AGE`, `closeplan.GRACE_H`, `rig-stale-holds` copy), 24 h (`superseded.DEFAULT_HOURS`, `STALE_HOURS`, `unexplained.CLOSE_H`, `SECOND_CEILING_HOURS`, `conv-retire` error, `LEFTOVER_S`). The design names two of them.
2. **"A measurement could not be made: ask again later"** has nine clocks: `gate/tree.RETRY_SECONDS` 600, `gate/check.UNMEASURED_RETRY_S` 600, `gate/check.RESTORE_RETRY_S` 900, `gate/tests.py:189` 3600, `onbase.RETRY_S` 600, `eligibility.BASE_BROKEN_RECHECK_S` 600, `merge/policy.MEASURE_RETRY_S` 1800, `merge/breaker.BREAKER_SETTLE_RETRY_S` 600, `gate/refresh.RETRY_S` 300.
3. **"N tries, then a person"** has nine counters (F16).
4. **"Resume at most 3 times"** is defined three times with three windows: 1 h (`audit/resume.py:18-19`), 60 min (`stale.py:45`), 24 h (`canvas-lane-follow:253-254`).
5. **"A room that nothing moves is looked at again later"** has five curves (F14).
6. **"Stop trying on a rejected task"** has the ladder's own end plus `MAX_REJECTED` 3, `MAX_FAILED` 3, `rooms.decide_after` 2, `ATTEMPTS_PER_SIG` 6, `ATTEMPTS_PER_DAY` 4, `MAX_HEIRS` 3.
7. **"Close an idle room"** has `superseded` 24 h, `stale` 24 h, `done` 1 h, `unexplained` 24 h, `conv-retire` 6 h / 24 h, and, new, `closeplan` 6 h / 1 h (H12-H18).
8. **"Is it merged"** has a 120 s cache, a 30 min cache, a nightly crosscheck, and the state model's role `done` (M08).
9. **"The look at a finished room's tree"** has `LOOK_GRACE_S` and `LEFT_WORK_GRACE`, both 7200, in two modules (D06, M15).
10. **"The usage snapshot is too old"** has 35, 60 and 90 minute cuts for one 15-minute push (D23).
11. **"The fix round holds the place for 3 h"** is two constants, `FIX_HOLD_S` and `FIX_FIRST_MAX_H`, one from each side (D05, F01).
12. **"The owner did not answer"** has 10 min (`ASK_DEFAULT_WAIT`), 15 min (`CONFIRM_WAIT_S`), 30 min (`AUTOMERGE_BLOCK_AFTER_S`), 6 h (`SECOND_PENDING_MAX_S`, `RERAISE_MERGE_AFTER_S`).
13. **"Tell the owner once"** has four dedupe layers (U01-U03).
14. **Constants defined twice by value**: `CHAIN_SECONDS`, `MIN_LINK_SECONDS` (P02), `OWNER_RECHECK_HOURS` (P05), `holds.default_hours` (D12), `HOLD_LIMIT` (U15), `PAUSED_HOLD_H`, `LANE_WAIT_MAX_S` (H17).

## 7. Timers that start or close rig work

Cadence is from the timer files read by the agent that counted them (`OnBootSec`, `OnUnitActiveSec`, `OnCalendar`). Only the first 14 gate when rig work starts or ends; the rest feed them.

| Timer | Cadence | What it does | Verdict |
|---|---|---|---|
| `S/rig-autodispatch.timer` | boot 15 min, every 3 min (events start a pass earlier) | opens one room | N |
| `S/goal-watch.timer` | boot 2 min, 1 min active, 30 s after each run | serves rooms' endings: gate, review, merge | N |
| `S/room-outcome-audit.timer` | boot 8 min, every 15 min | compares a finished room with its task, resumes transient errors | S partly: the model carries the same goal-record fields; `audit/resume.py` stays |
| `H/room-superseded-close.timer` | boot 20 min, hourly | closes superseded, done, stale, paused rooms | S: design C makes it one pass over `close.due_at` |
| `S/rig-stale-holds.timer` | boot 10 min, hourly | lifts a hold past its own expiry | U (H17) |
| `S/canvas-lane-follow.timer` | boot 5 min, every 10 min | points profiles at the working lane, writes lane pause, resumes held rooms | N |
| `S/canvas-watch.timer` | boot 12 min, every 15 min | restarts a hung or old canvas | N |
| `S/oh-pending-flush.timer` | boot 3 min, every 3 min | delivers messages to a stopped sandbox's conversation | N |
| `S/conv-retire.timer` | boot 30 min, every 2 h | retires finished conversations | U (H16) |
| `H/merge-crosscheck.timer` | daily 03:40 | compares merges with the ledger | D (M08) |
| `S/rig-overseer.timer` | daily 20:40 | advisory pass | N |
| `H/room-failures.timer` | boot 12 min, hourly | records rooms that ended badly | N |
| `S/litellm-usage-push.timer` | boot 5 min, every 15 min | carries the usage snapshot the budget gate reads | N |
| `S/rig-state.service` | `WatchdogSec` 90; builds every 20 s, poke min gap 5 s | publishes the one snapshot | N |
| `S/rig-idle-alarm.timer`, `S/oh-conversation-monitor.timer`, `S/oh-sandbox-reap.timer`, `H/rig-worktree-gc.timer` | hourly, 5 min, 15 min, hourly | alarms, reaps | N |
| `core/litellm/quota-replan.timer`, `core/systemd/quota-watch.timer` | every 5 min | quota state and re-plan when a provider is due | N |
| `core/systemd/model-guard.timer`, `model-health`, `model-daily-cap`, `model-refusals`, `model-repair`, `litellm-reload-recheck`, `last-chance-scrub` | 45 min, 10 min, 30 min, 10 min, 2 h, 5 min, 10 min | lane health | N |
| `H/model-outcomes.timer`, `S/model-bench-refresh.timer`, `core/systemd/measured-rating.timer` and nightly planner timers | 3 h, daily 04:40, hourly, nightly | evidence for the planner | N |

Infra timers that gate no rig work: `rig-apphost-guard` (1 min), `rig-backup` family, `rig-guest-trim`, `rig-storage-guard`, `rig-health*`, `rig-update-status`, `room-failures-digest`, `sk-worktree-rooms`, `sk-follow-demos`, `sk-serve-expire`, the app-host guards, `canvas-workspace-guard`, `container-limits`, `env-backup`, `stacks-backup`, `state-backup`, `shadow-snap`, `shadow-mirror`, `mcp-health`, `ollama-watchdog`, `mega-revert-watch` and the remaining watchdogs and map jobs.

Rig knobs read at run time, `H/rig.conf`: `STALE_SWEEP_DRY_RUN=0`, `PAUSE_SWEEP_DRY_RUN` (rig.conf:76, 0 per the agent that read it; the script default is 1); the rest of the timing is in `settings.py` (`dispatch.mode` default "dry", `rooms.max_running` 2, `holds.default_hours` 4, `rooms.decide_after` 2, `rooms.auto_confirm_up_to` "medium").

Plumbing, not rules (read caches, HTTP timeouts, page limits, text caps), listed so nobody has to re-check them: `POLL_*`, `QUIET_SECONDS`, `ROOMS_EVERY` 30, `GOAL_LOCK_WAIT` 60, `ROOM_STEP_*`, `PAGE_TOLD_TTL_S`, `AGENT_PROFILES_TTL`, `PROXY_PROBE_*`, `ROOM_KEY_WAIT` 20, `CARRY_NAMES_TTL_S` 30, `gateway.TIMEOUT_CACHE_S` 60, `SERVED_STALE_AFTER` 6 h, `STEP_TIMEOUT_S`, `SUITE_TIMEOUT_S`, the review packet caps, `DASH_TTL`, `CACHE_TTL`.

## 8. Verdict totals

Counted with `awk` over the last cell of the 168 rows of sections 3-5 (IDs `D01`..`U24`); a row has one primary verdict (its first letter) and may name a second in its text.

| Primary verdict | Rows |
|---|---|
| N, still needed | 92 |
| D, duplicates another rule (named in the row) | 36 |
| S, superseded by the state model | 15 |
| L, superseded by the ladder | 11 |
| U, unclear (what is missing is in the row) | 14 |
| **Total** | **168** |

Rows that are superseded or duplicated, by primary verdict: 62 (D + S + L). Rows that name a superseded or duplicate relation anywhere in the verdict cell, including the N rows that say "but D: ...": 78.

## 9. The proposal: one owner for "the next attempt: lane and when"

### 9.1 What exists today

"Which lane" has one owner: `common/ladder.py` (`next_step`, `first_rung`, `build_ladder`) and its stateful half `lanes.rotate_worker`, with `panel/attemptlane.py` reading it for a new room.

"When" has no owner. It is decided by, at least, `cause.decide_end` (what to do, by cause), `cooloff.cooloff_hold` (a clock, only where the cause is silent), `parked.owner_hold_detail` (parks and caps), the bridge's fix-round sweeps (`review/sweeps.py`), `handover.maybe_auto_handover` (heirs), the audit's resume loops, `places.admit` (is there a place), the dispatcher's own `run()` gates, and the clocks in groups A-C above. The ladder's `ladder_state` record says `{rung, lane, why, rejections, at}`: the next lane, no actor, no time.

### 9.2 The owner

A single pure function in `rigcore/common/` (HOST_SAFE, no I/O, like `ladder.py` and `cause.py`), `next_attempt(facts) -> {actor, lane, rung, due_at, code, waits_for}`, built by composing the three pure rules that already exist (`cause.decide_end`, `ladder.next_step`, the caps in `parked._cap_hold`), and published per task in the state model's snapshot next to `dispatch`. Fields:

- `actor`: `fix_round`, `heir`, `new_room`, `review`, `merge`, `owner`, `none`.
- `lane` / `rung`: the ladder's answer.
- `waits_for`: exactly one of `nothing`, `place` (a room holds it; read from `holds_place`), `lane_back` (with `due_at` from the gateway's own return time: lane-pause `until`, quota `retry_after`), `measurement` (with `due_at`), `look` (with `due_at`: the bridge's look), `owner_veto` (the auto-merge delay), `owner` (a park, a cap, a hold), `spacing` (nudge debounce).
- `code`: a stable reason code the panel prints.

The rule that keeps it one owner: **a time may appear in `due_at` only for `lane_back`, `measurement`, `look`, `owner_veto` and `spacing`. Everything else is `due_at = now` (the cause decides) or `owner` (a state decides).** A table `common/waits.py` holds those five clocks, one name, one value, one reason each. Every other `*_H` / `*_S` / `*_MIN` constant is either read from that table or is plumbing.

Consumers read the record and decide nothing about when: the dispatcher (`actor == new_room` and `due_at <= now`), the bridge's sweeps (`fix_round`, `heir`), the audit's resume, the panel's cards. The state model design already has the slot (`dispatch: {verdict, code, category}` and B3's "dispatcher: candidates are `next_actor == rig`"); the change is to fill it from one function and to remove "cool-off" from B3's list of what the dispatcher keeps.

### 9.3 Which rules fold into it, which are deleted, which stay

Fold (their logic becomes a branch of `next_attempt`, their constant is removed or read from `waits.py`):

- D01-D05 (the cool-off, its exemption list, the fail-closed default, the fix-first hold); F01 (`FIX_HOLD_S`), F02 (`UNSTARTED_ROUND_*`, also to `room_dead`), F03, F04, F05, F06, F21; D09 and D10 (one "attempt budget" table with D08); F15, F16 (one "mid-run recovery budget"); F17-F20 (one resume budget: count and window in one place); D19 (a failed plan step is a `measurement`-kind wait or a cause); the nine measurement-retry clocks (cluster 2) into one `measurement` due time; V01-V04 (a reviewer is not answering = `room_dead` on the reviewer's room, one rule); M03, M08, M15, D06 (one look grace, one merged answer).
- Place and silence (H01-H06, H10-H14, H17, F26 `CLOSE_H`) fold into the state model's `holds_place` and `close.due_at`, which are already in the design; what is missing is that the design's step 12 deletes only `HOLD_SILENT_MIN`. It must list all of them.

Delete (no replacement needed):

- D16 `MIN_GAP_MIN` (0), M05 `AUTOMERGE_DAILY_CAP` (0), U10 `DONE_QUIET` and `WATCH_DEBOUNCE` (they throttle a log line and a file touch), F12 `SECOND_CEILING_HOURS` (the comment says it was never measured; F11 and F28 cover the same case), H17 the copies in `rig-stale-holds`, U15 the panel's copies of the audit's limits, V12 `review-unsettle` once nothing needs it, V08 once old cards are rejudged, F36 the out-of-steps owner card once the ladder climbs it (after reading the card's actions).

Stay (with the reason):

- Gateway waits, quotas and cooldowns (P02-P08): they protect providers and answer requests; the ladder works per task, not per request. Cross-check only the double definitions (P02, P05).
- The fleet cap and project limits (P01), preview and slot caps (P17, H20), arbiter cap, goal-watch concurrency, canvas restarts: resource protection.
- The owner's levers: holds (D12), the auto-merge delay (M01), `RERAISE_MERGE_AFTER_S` (M06), parks.
- Counts that bound cost: D08, D11, D15 (`MAX_PER_DAY` as the global backstop), F07, F08, F10, F11, D17-D18 (the breaker, fed by cause kinds instead of its own "ended badly").
- Mid-run liveness (F27, F28, F33): the ladder acts on an ended attempt; these keep a running room alive.
- Infra retries with a real return time (F13, F25, F32, G01-G10): they are `measurement` or `lane_back` waits and move into `waits.py`.
- UX pacing (U01-U24): they decide when the owner is told, never when work happens. Collapse the four dedupe layers to one, later.

### 9.4 The order, in small steps (each one commit, `--affected` tests, no live risk until step 4)

1. **The guard first (no behaviour change).** `tests/test_waits_registry.py`: a table-driven test that (a) lists every cause the ladder or `decide_end` can produce for a finished room (`steps_out`, `ceiling_cut`, `empty`, `rejected`, red gate, unknown, merged, parked, infra end) and asserts the dispatcher's `same_task_cooloff` answers "" or a named state for it, and (b) fails when a new `*_H`, `*_S`, `*_MIN` or `*_SECONDS` constant appears in `rigcore/` or `host-scripts/` that is not on an allowlist of the rows marked N in this document. Expect step (a) to go red on `steps_out`: that red is the incident, reproduced offline. This is the step that makes the next owner of "what next" unable to leave a clock behind.
2. **Delete D01-D04, D05 and F01's 3 h pair.** `cooloff_hold` returns "" for everything except "a room still holds the place", "the look is pending" and the owner's states, which `judge_task` already checks before it (`room_still_holds`, the deferred look, `task_owner_hold`). The loops D01 guarded are bounded by D08 (`ATTEMPTS_PER_DAY` 4, `ATTEMPTS_PER_SIG` 6, `EMPTIES_PER_SIG` 2), D15 and the breaker (D17), which exist because the 2026-10-15 design replaced the clock with counts. Prove it on a copy of the live goal records with the dispatcher's `--dry-run` (the pool line shows `held` falling), in a 109 slot, not locally. Remove `TASK_COOLOFF_*` from `knobs.py`, `rig-autodispatch:553` and `recently_dispatched_tasks`' window.
3. **Delete the dead and the copies** (the Delete list above): one commit, no behaviour change; the registry test's allowlist shrinks.
4. **Delete the pre-ladder retry rules the ladder already decides**: F03's poll becomes event-driven or stays only as the trigger, F04, F05, F06, F21. One commit each, each with the cause that replaced it named in the message.
5. **One table `common/waits.py`** for the clocks that stay (`lane_back`, `measurement`, `look`, `owner_veto`, `spacing`), and one `common/budgets.py` (or a section of `ladder.py`) for the counts (D08-D11, F07, F16-F17): move values, change no number. The nine measurement clocks read one value; the three resume windows become one; `LEFT_WORK_GRACE` and `LOOK_GRACE_S` become one.
6. **Fix the state model's own duplicates before step 4 of the design ships**: decide one close grace (pick 6 h or 24 h, then delete the other constants in the same commit), wire `close_grace_h` or drop the setting from the design, and list in the design's step 12 every H-row marked S. Amend B3: the dispatcher does not keep a cool-off.
7. **`next_attempt` as the published record**: compute it in `rigcore/state` from the same facts, write it into the snapshot (shadow only, like design step 3), and compare with what the dispatcher, the sweeps and the audit actually do for 24 h; classify every difference.
8. **Switch the consumers** (design step 8): dispatcher, bridge sweeps, audit resume read `next_attempt`; delete their private "when" branches (`judge_task`'s whose-move block, F02, V01-V04, F17-F20).
9. **Remove the last duplicates the records show**: the five backoff curves onto one (F14), the nine counters onto the budget table (F16), the reviewer clocks onto `room_dead` (V01-V04), the notification dedupe onto one layer (U01-U03).

A rule for every later change: a change that adds or moves a cause of "what next" (a new ladder rung, a new end kind) names, in its task file, which clocks it retires or states "none", and the registry test (step 1) is what checks it.

### 9.5 Risks

- Step 2 lets a task be re-sent right after a bad end. The bound is the count caps, not the clock; the 2026-10-12 task already asked for "no time-based cool-off" for rejected rooms and the 10-15 design for none at all. The one end the clock was said to guard, "no commit or barely started" (task of 2026-10-12, row 5), is also bounded by `EMPTIES_PER_SIG` 2 and the breaker.
- `holds_place` and `room_dead` must exist before the V/H rows are folded; that is the state model's own order (steps 5-8). Do steps 1-5 first: they need none of it.
- The agents that read the three slices could not see live state. Whether `RIG_ROUTE_DEMOTE` is `enforce`, whether any old card still needs `review_rejudged_head`, and what `PAUSE_SWEEP_DRY_RUN` is on CT 109 are not known from the repo.

## 10. What was not verified

- The incident itself (which record, which path held it) was not read; section 1 point 2 is from code.
- Introducing commits for names first seen in `b32c6fbc2` (baseline) are "origin unknown"; some `-S` hits were false and were replaced by the nearest true one by the agents that counted them; I re-ran the `-S` search myself only for the dispatcher, place, cause and ladder constants.
- Row counts are of rows, not of constants; families (F16, F27, P05, P06) name many constants in one row.
