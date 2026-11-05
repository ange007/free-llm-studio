# Room efficiency: the plan after two independent reviews (2026-11-03)

Inputs: 2026-11-03-room-efficiency-independent-review.md (Opus) and a second-level review (Fable, read-only, checked live on CT 109 / LXC
104). Operator-verified: `tasks.queue_check` is `shadow` live (/var/lib/rig/settings.json), default `off`
(rigcore/common/settings.py:175, section operator).

## What the second review changed

1. The "one door before any room" exists: `tasks.queue_check` (rigcore.common.taskready rules via dispatcher.eligibility.judge_task) runs
   in shadow. Since 10-27 it would have held 13 tasks; 3 of them then took 9 rooms, 1,366 actions, 0 merges (10 % of task-room actions).
2. dispatch_verdict works (9 of 12 check_green_on_base parks had zero rooms first); the leak is the splitter: `split.validate_plan`
   exempts specs whose basename is in `known_specs` (split.py:793-809, meant for stage-0 carries) although another task already landed a
   file of that name; plus the two definitions of done.
3. ~25 stages sit in `check_base_unmeasured` holds for days (2,227 of 2,234 "held before dispatch" lines; onbase.py:386; re-measured every
   MEASURE_AGAIN_S 600 s, each tick spends a base run on a dead stage before reaching a live one); no owner card.
4. "Finish refused until green" exists (review/claim.py:59, 52 refused rounds) and a gate tool in rooms would run full suites per call on
   flaky / base-red suites; make the refusal terminal instead (one refusal -> partial -> cause.decide_end).
5. Continuity/clean_round has no base: 4 clean rounds since 10-27, all lane_switch. Merged tasks need one room 91 of 105 times.
6. room_start weighting by calls-per-merge has selection bias and belongs to the routing plan (S3/S6) - dropped here.
7. Observations are 80 % of history (file_editor 55.7 %, terminal 31.7 % of observation bytes): a read-size cap beats tool trimming.

## Steps

| # | change | metric (7-day window) | rollback |
|---|---|---|---|
| 0 | `tasks.queue_check: on` | rooms on tasks the check refuses 9 -> 0; their actions 1,366 -> 0 | `shadow` |
| 1 | a check that proves nothing twice on one base head becomes a park (check_unmeasurable, owner card, no re-run until file or head changes) | "proved nothing" holds ~25 -> 0; base runs on dead stages -> 0 | revert onbase/parked |
| 2 | the splitter runs the taskready rules per stage; the basename exemption only for a declared stage-0 carry | stages later held/parked for check reasons; split_person count | revert split.validate_plan |
| 3 | terminal done-refusal: one refusal -> the room ends `partial` -> cause.decide_end | done-over-red rooms 40 -> < 10 | setting |
| 4 | one stop meter (actionbudget + no-progress); delete budget rungs and the call ceiling as room-enders; backstops stay | unmerged actions -10-20 %; merged rooms cut <= 2/week | ACTION_BUDGET_* |
| 5 | file-view range cap + dedupe, after simulating observation bytes on events | input tokens/call 32 k -> <= 28 k | hook setting |
| 6 | tool trimming per profile | uncached tokens -3 % | revert profiles |

Not here: room_start weighting (routing S3/S6); clean_round default (no measured base).
Open: why 15 rooms said done with the suite green but the task check red (room tree vs the gate's landing tree?).

## Status 2026-11-03 20:5x

- Step 0 live (tasks.queue_check: on).
- Steps 1-2 built on branch fix/efficiency-steps-1-2 (eaefc292, f1e92a72) and HELD: step 1 parks for the owner (16-18 new owner cards within ~20 min by its own count) and step 2 sends more splits to a person - both contradict the task-lifecycle review (rig/env causes go to waiting_rig, not owner cards). Re-target them onto the lifecycle plan before shipping.

## Status 2026-11-04

- Step 5 measured and dropped: simulated on 40 rooms / 3,951 calls, the best view cap (100 lines) cuts uncached tokens/call 2.8 % (target >= 5 %) and would force ~350 extra re-reads; repeat ranged views are 9 in 3,951 calls (big-read-guard and dedupe-reads already cover whole-file reads). The input bulk is the ~35 k prompt (system prompt, tool schemas, summaries) and terminal/test output: step 6 and the condenser threshold are where tokens are.
- Step 6 measured and dropped (2026-11-05): 251 worker-lib rooms / 7,002 calls; the only trim under 1 % of rooms (vision + phpunit) cuts uncached tokens/call 0.9 %; trims reaching -3 % remove tools 9-46 % of rooms use, and need_tools_v1 was never called. Tool schemas are not the bulk: the ~35 k history and the 17 k-char dynamic context are.
- Condenser threshold measured and kept (2026-11-05): 195 rooms; every threshold that cuts uncached tokens >= 5 % (30-35 k) adds ~2 calls per room; a higher one adds 3-11 % uncached. Uncached bulk by call type: steady same-model 39 % (~2.5 k cache lag per call), cold calls 26 % (7 % of calls, ~31 k each), calls after a model switch 24 % (12 % of calls, ~16 k each), condensations 9 %. The next levers are cold calls and switches: keep a room on its model while its cache is warm.
