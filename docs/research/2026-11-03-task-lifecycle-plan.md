# Task lifecycle: the plan after two independent reviews (2026-11-03)

Inputs: 2026-11-03-task-lifecycle-independent-review.md (Opus) and a second-level review (Fable, read-only, checked live on CT 109).
Note at review time: `dispatch.mode = off` since 2026-11-03 18:30 UTC (Home Assistant's outage lever, grid off), so dispatcher-side counts
are frozen; bridge-side steps can be measured meanwhile.

## What the second review changed

1. The conflict path is the biggest hidden rig cause. `gate/landing.py:158-170` writes `conflicts[project] = {state: "unstarted"}` and
   dispatches nothing; a conflicting branch never gets a measured run, so `merge/finish._conflict_result` (the only resolver dispatcher) is
   never reached. All 24 conflict entries are `unstarted`, none has an rcid; one resolver ran in 7 days (empty diff -> blocked). The live
   mechanism is the reconcile round (cause.red_gate_reason source `base` -> review/redgate.py), whose "same failure" signature for `base`
   is a hash of the file list (redgate.py:85-86), so a base moving twice on one hot file reads as "the same failure". 12 of 24 conflict
   entries include docs/TASKS/<task>.md, 8 are only the task file, 3 name docs/TASKS/done/<task>.md (already done on the base).
2. The budget cut fires on an unmeasured head: handover.end_over_action_budget asks outcome.gate_green(row, head), which reads the record
   (check_head == head) and does not measure; 3 of 9 live ladder parks now have check_green True; is_base_red reads base-red.json (absent).
3. Caps (attempts, attempts_day) are counters shown as owner verdicts.
4. Nearly every stored park duplicates a record field (ladder_state, red_gate_blocked, base_red, editsig empties, audit marks,
   missing_heads_of, the file's blocked_on); owner_hold_detail already recomputes ladder/rejected/caps. Delete the store as a hold (keep it
   as a journal) rather than build a state machine.
5. "Proved nothing" stages are rig-written checks: neither an owner card nor an open-ended wait - the splitter re-cuts the stage once per
   (file sig, base head). Owner-written defects held silently at the queue door are the one case where a card should appear and does not.
6. Re-deciding from evidence is stable for evidence keys (they only move forward); time-based inputs flap. Waits carry keys and an age;
   older than 7 days -> operator digest, never an owner card. A flaky suite (same head, different ids) is a wait on (project, test id).

## Outputs (not states)

room / wait(key) / owner(question) / done, from one function (owner_hold_detail grown into cause.next_step); the park store becomes a journal;
a who-fixes map per hold code (owner / splitter re-cut / wait key / close as done) from stored evidence (check author, base-failures ids,
runner facts, conflict key). One owner per conflict: the room's reconcile round; the resolver (merge/conflicts.py) goes after A proves the
round suffices.

## Steps (bridge-side first)

| # | change | metric (7 d) | rollback |
|---|---|---|---|
| A | task-file-only and done/ conflicts never reach a round (auto-resolve: take the base's task file; done/ closes the branch as done); the `base` signature = the conflict key; 3 rounds per branch then one owner card "the base moves faster than the branch" | conflicts naming only docs/TASKS 8 -> 0; red_gate_same on green approved branches 4 -> 0 | revert 2 files |
| B | caps and rig-keyed waits are `waiting` (next actor rig, one digest line per cause); list_parks closes inactive entries; a wait key > 7 d -> digest | gave-up cards 16 -> <= 12; dead entries 33 -> 0 | setting |
| C | at the budget edge run check_gate_run once before _end_burned (green check = reporting, no cut); is_base_red reads base-failures.json (delete BASE_FILE) | ladder parks with a green check 3/9 -> 0; ladder parks/week 10 -> <= 5 | revert handover, parked |
| D1 | who-fixes map in shadow for bridge-side holds; journal line + panel count | >= 90 % agreement with the 65 parks; then on: cards <= 5 | setting |
| D2 | (with dispatch on) green on base for a rig-written file -> close as done; "proved nothing" -> measure once per (sig, base head) and re-cut; splitter refusals -> mend then re-cut, never a person for form; owner-written defects at the door -> one owner card | check_green_on_base cards 13 -> 0; "proved nothing" base runs 2,238 -> <= 25 | setting |
| E | delete the 10 park writers, FILE_KINDS/SIG_KINDS/NO_CLEAR; store = journal | writers 10 -> 1 | revert |
| F | delete the resolver path once A holds two weeks | conflicts closed by the room's round >= 90 % | revert |

Efficiency plan: its step 1 becomes D2's "measure once and re-cut" (the held branch fix/efficiency-steps-1-2 is re-targeted), its step 2
fits D2's "splitter refusals -> mend then re-cut", its step 4 carries C. Lifecycle review step 7 (one more room on the next rung) is dropped.
Owner policy question: a burned depth-2 stage (CUT_DEPTH_MAX = 2, 8 of 16 cards) - owner card or a parent re-cut?

## Status 2026-11-03 18:5x UTC

- Owner: start A+B+C now (branch fix/lifecycle-abc from installed); D after their metrics.
- Owner policy: a burned depth-2 stage re-cuts its parent once (with what is done); only a failed re-cut becomes one owner card.
