# Task lifecycle and parks: independent review (Opus, 2026-11-03; 14 days)

Operator-verified: common/parked.py:420 `BASE_FILE = "base-red.json"` is read by `is_base_red`, and that file does not exist on CT 109;
the real per-head base failures are /opt/stacks/studio-bridge/data/base-failures.json (gate.basered).

## Summary

Most "gave up" cards are failures of the rig or its environment, not of the task; a park is never re-checked against newer evidence; and
one rule sends a stage-of-a-stage to the owner after a single room. Inbox at review time: 20 cards, 16 "gave up" (8 ladder, 3 attempts,
3 empty, 1 red_gate_same, 1 unread).

## 1. Lifecycle (compact)

filed -> queued (dispatcher/eligibility.not_ready_hold, taskready) -> planning (picking.pick_after_split -> scout / split.run_split;
person -> park split_person) -> measured on base (onbase.dispatch_verdict: holds/closed, check_green_on_base park, check_base_unmeasured
hold, base_broken hold) -> room (dispatch.record_new_room; judge_task ~20 reasons, project_usable ~10) -> working
(handover.maybe_auto_handover, end_over_action_budget -> _end_burned; parked.should_park) -> ended (cause.classify_end -> decide_end:
empty, unread, check_unmeasurable, attempts parks) -> gating (gate/*, review/*, lanes.rotate_worker -> end_ladder: ladder, red_gate_same,
base_red, gate/check parks) -> merge -> done. "Another room?" = parked.owner_hold_detail (parks + _cap_hold + attempt_decision +
ladder_end + rejected_hold). 10 places write parks; lifting rules differ per kind (FILE_KINDS, SIG_KINDS, NO_CLEAR); parked.py had ~15
case-by-case commits 10-21..11-01.

## 2. Measurements (14 days: 456 rooms, 135 merged, 46,497 ok_calls; parked tasks ~16,300 calls = 35 %)

| kind | parks | rooms | calls | holding | task/rig/env/unclear | evidence |
|---|---|---|---|---|---|---|
| ladder | 10 | 21 | 3,367 | 8 | 6/3/0/1 | all one action-budget cut on a depth-2 stage (end_rung = park); 3 now measure the task check green on the room's head; suite reds include known base failures |
| split_person | 22 | 0-7 | 5,737 | 1 | 0/21/1/0 | the planner's answer refused by the rig's own validators (slug, 1-6 step lines, last-stage check, new paths, cut JSON); 18 dead |
| check_green_on_base | 13 | 0-6 | 1,303 | 0 | 0/13/0/0 | all rig-written files (6 improvements, 7 splitter stages); 5 later closed "task done" |
| empty | 8 | 24 | 2,692 | 4 | 0/3/2/3 | some green with notes "already implemented"; one where code and strong resolve to the same links |
| red_gate_same | 4 | 10 | 989 | 1 | 0/4/0/0 | all review ok + check green; the "same failure" is a merge conflict with a moved base, conflict entry `unstarted` (resolver never ran) |
| check_unmeasurable | 3 | 12 | 1,511 | 0 | 3/0/0/0 | test not collected by the runner |
| unread | 2 | 6 | 676 | 1 | 0/2/0/0 | the bridge never recorded its look |
| attempts (counted) | 3 | 19 | - | 3 | 1/1/1/0 | dead rooms counted against the caps; a test-writing stage judged fail-to-pass |

65 parks: ~10 task (15 %), ~47 rig (72 %), ~4 env, 4 unclear (strict bound, counting rig-written files as the task: rig/env 26 %).
18 parks closed after a median 89 h, 17 because the task finished anyway; 33 of 48 open park entries no longer hold but are still listed.
Only base_red and ladder look at new evidence by themselves.

## 3. Root causes

1. Nobody decides blame: every stop path writes the same owner park; the inbox shows all as gave-up.
2. Parks are snapshots, not verdicts: tied to file hash / cleared_on / brief, never to the evidence (base head, branch-head gate, rig version, lane map).
3. A depth-2 stage parks on its first action-budget cut (handover._end_burned, ladder.end_rung); the budget ignores e2e stages, red base suites, and a check measured green on the same head afterwards (8 of 16 cards, 3,367 calls).
4. A merge conflict reads as "red again" (cause.red_gate_reason lists a base conflict as a `base` source; review/redgate parks on the repeat while the resolver stays unstarted).
5. Rig-written task files are judged like owner files (green on base, overlap, uncollected test -> owner park; the right answer was close as done).
6. A refused splitter plan goes to a person (22 parks; mostly mechanical refusals).
7. Dead rooms count against the attempts caps (editsig.note_room counts every opening; attempts.worked exists but _cap_hold does not use it).
8. "Base is red" lives in four stores; parked.is_base_red reads a missing file, so same-red parks and budget cuts never subtract base failures.

## 4. Target design

Seven states (queued, planning, working, gating, done, waiting_rig(cause, key), owner(question)); one decider cause.next_step(task,
evidence) re-deciding every tick from current evidence (only owner decisions and per-brief worked-room counts are stored); one blame table
cause.blame (env / rig / task); task -> one owner card with the repeated finding, rooms and calls spent, one question; rig/env ->
waiting_rig keyed on what would change the answer, one operator digest per cause class; done on base closes the task; a budget cut is one
failed attempt, not the end.

## 5. Steps

| # | change | metric | rollback |
|---|---|---|---|
| 1 | cause.blame in shadow (journal line per park/card, panel count) | >= 90 % agreement with the 65 above | none |
| 2 | inbox: gave-up cards only when blame=task; rig/env to the rig list + digest | gave-up cards 16 -> <= 5 | setting |
| 3 | every park stores its evidence key; owner_hold_detail drops a park whose key changed; parkclose closes parks that no longer hold | dead entries 33 -> 0; holds over a green check 3 -> 0 | setting |
| 4 | redgate ignores base-source lines; an unstarted resolver -> waiting_rig | red_gate_same on approved green branches 4 -> 0 | revert |
| 5 | green on base for a rig-written file -> close; empty room with a green check -> done | check_green_on_base owner parks 13 -> 0 | revert |
| 6 | _cap_hold counts only rooms that attempts.worked | caps driven by dead rooms -> 0 | revert |
| 7 | depth-2 stage: first cut -> one more room on the next rung; second cut parks only when blame=task (base failures subtracted) | ladder parks 10/wk -> <= 3; calls per merge not up | revert end_rung |
| 8 | splitter: rules fix mechanical refusals; failure -> waiting_rig keyed on the rig version | split_person owner cards -> 0 | revert |
| 9 | replace the 10 park writers with cause.next_step; delete FILE_KINDS/SIG_KINDS/NO_CLEAR branches | park writers 10 -> 1 | revert |

Note: the room-efficiency plan's step 1 (check_base_unmeasured -> check_unmeasurable owner park) would add owner cards; it should use
waiting_rig instead.

## Unsure

ok_calls are successful requests, not tokens; "rig-written = rig" is a judgement (strict bound 26 %); 3 ladder greens measured after the
cut; why the resolver stays unstarted is not traced; 20 cards seen vs the 24 reported.
