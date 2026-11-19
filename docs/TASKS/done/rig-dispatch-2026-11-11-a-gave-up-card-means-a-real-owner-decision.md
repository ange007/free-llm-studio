---
id: rig-dispatch-2026-11-11-a-gave-up-card-means-a-real-owner-decision
project: free-llm-studio
status: done
severity: major
source: owner
estimate_h: 6
files: devtools-stacks/rig-core/rigcore/common/parked.py, devtools-stacks/rig-core/rigcore/common/parkclose.py, devtools-stacks/rig-core/rigcore/onbase.py, devtools-stacks/rig-core/rigcore/lanes.py, devtools-stacks/rig-core/rigcore/panel/attemptlane.py, devtools-stacks/rig-core/rigcore/panel/dispatching.py, devtools-stacks/rig-core/rigcore/panel/roomstops.py, devtools-stacks/host-scripts/rig-stale-holds, devtools-stacks/host-scripts/review-server, tests/test_a_park_ends_with_its_cause_2026_11_11.py
check: rig/slot-test <slot> tests/test_a_park_ends_with_its_cause_2026_11_11.py
evidence:
  - "2026-11-11 (owner): 'again 10 tasks the rig gave up - can this be fixed for good?' - panel /api/inbox on CT 109, group gaveup = 10."
  - "pie-js-67 (empty park, room 6088833b) landed by hand as future 6505d918 'pie-js-67: the project gets a linter with the size rules'; its file stayed open."
  - "pie-js-text-on-phone s2-s4 (empty park, room b1402884): its new_files tool-panel-thumb-keep.test.ts added on future by 9c3553bf after the park."
  - "vbb-ux-locked s5-s3 (ladder, room 9f95f30f) and pie-js-30 s4-s3 (ladder, room 54116a8c) requeued 2026-11-09 20:55 (actions.log 'room requeue'); review-server's requeue (host-scripts/review-server:3017) never lifted the park."
  - "vbb-api-emits s3-s1 (red_gate_same, room 6f011d31): its red test src/__tests__/unit/docs-project-map.spec.ts deleted on vbb master (948ca8e)."
  - "pie-js-70/72/73 (check_unmeasurable): onbase.red_on_base ran the e2e step with no worktree; sk-run-e2e.sh:127 denies it ('pass --in=<tree id>'); onbase read the refusal as unmeasured and eligibility.proved_nothing parked it for the owner."
  - "pie-js multi-page s8-s4 (8bdfd638) and touch s1-s4 (32349185): depth-2 stages ended by the action budget (handover._end_burned -> lanes.end_ladder rung park) after their parent's one re-cut (parent-recuts.json), with strong/last-chance never tried; lanes.end_ladder parked them for the owner."
acceptance: "tests/test_a_park_ends_with_its_cause_2026_11_11.py passes in a CT 109 slot; live, the inbox gaveup count drops by the stale cards (closed by the new rules, each with its closed_why) and the e2e and ladder tasks take the rig's own next move."
generated_by: operator
proposed_on: 2026-11-11
---

# A gave-up card means a real owner decision

## Every rule that decided "this task waits for the owner" (found first)

- `common/parked.py` `owner_hold_detail` - THE reading (dispatcher `dispatcher/taskstate.task_owner_hold`, bridge `admission.task_hold_refusal`/`parked_hold`,
  panel `panel/rooms.py:416`, state model `state/inputs.py:480`); before this change a stored park was lifted only by `cleared_on`, a file version (SIG/FILE
  kinds), an owner edit (ladder only), `approved_after`, `cut_state`, `recut_state`.
- `common/parkclose.py` `close_dead_parks`/`list_parks` - closed a park only when the task file was done, rejected or gone.
- writers of parks: `lanes.end_ladder` (ladder), `handover._park_task` (same_red, same_blocker, heir_cap), `review/redgate.py` (red_gate_same, base_moves),
  `review/start.py` (review_rounds), `gate/basered.py` (base_red), `gate/check.py`, `audit/judge.py`, `dispatcher/taskstate.py` (cause.decide_end kinds),
  `dispatcher/eligibility.py` (check_unmeasurable, check_green_on_base), `dispatcher/picking.py` (split_person), `panel/worktrees.py` (carry_conflict).
- `panel/roomstops._release_stuck_room` / review-server's requeue - removed the room, left the park.
- `onbase.red_on_base`/`run_steps` - ran a component's e2e with no tree; a refusal was `unmeasured`.
- `lanes.end_ladder` + `parked.burn_hold` - a depth-2 stage whose parent re-cut was used went straight to the owner.

## What changed

1. `parked.park_over` (one rule) + `PARK_ENDS` (every park kind and the rules that end it; ratchet test). Record rules read on every `owner_hold_detail`:
   a merged room, a newer attempt, an owner edit (all kinds), a refusal for want of a tree. With the base's git (`parkclose.BaseFacts`, hourly
   `rig-stale-holds --lift`): a base commit naming the task, an empty task's `new_files` added since, a red test gone or changed. A LANDED close also moves
   the task file to `done/` (`split.close_measured`).
2. The requeue closes the task's park (`roomstops.requeue_lifts_park`).
3. `onbase`: a component's e2e readiness check runs in a scratch tree (`run_in_scratch_tree`, as a measure job `RED_JOB`); "pass --in=" / "room retired" is
   `unreachable`; a kept refusal is measured again. (The filed task rig-dispatch-2026-11-09-the-readiness-e2e-check-runs-in-a-tree-and-a-refusal-is-retried.)
4. The final attempt (`lifecycle.final_attempt`): after the re-cut, ONE room on the strongest free agent lane whose head clears the floor of the task's size
   (`attemptlane.final_lane`), once per file version (`final-attempts.json`), then the card with what was tried.

## Out of scope

Running a red test on the base to see it pass (the next room measures it after the base changed it); the money (`last-chance`) rung for a final attempt.

## Outcome (2026-11-11)

Shipped ebda1bc9 and 693ae1f2 (installed). Tests: the new file plus the 13 updated ones green in slot gaveup1111; the affected run left only failures that are
in the baseline or another change's (test_polling_budget, test_room_status_sets_live_in_places, test_waits_registry NOW_MAX_AGE_S of panel/pageactions.py,
tier2 test_proposed_api).
Inbox gaveup: 10 before, 3 right after install (the record rules), 0 after one `rig-stale-holds --lift`:
- pie-js-67: closed `named_on_base` (6505d918), task file moved to done (74f38c09);
- pie-js-text-on-phone s2-s4: closed `files_on_base` (9c3553bf), task file moved to done (546c76cb);
- vbb-api-emits s3-s1: closed `red_test_gone` (docs-project-map.spec.ts gone from vbb master);
- pie-js-70/72/73: closed `rig_refusal`; the readiness check now runs in a tree (pie-js-70 measured GREEN on the base: its spec already passes);
- vbb-ux-locked s5-s3 and pie-js-30 s4-s3: requeued 2026-11-09 20:55 (actions.log), closed `requeued` with that evidence; their records were deleted by the requeue,
  so they take a fresh ladder;
- pie-js multi-page s8-s4 and touch s1-s4: the final attempt is due (parent re-cut used): `/api/dash/lane` answers "final attempt: ... reasoning" and
  "final attempt: ... strong" (Qwen3.8-27B 78.2 over the agentic floor 70.0). Dispatch was held by the load governor (host pressure) from 23:28 UTC, so the
  rooms open on its release.
Also closed by the sweep (not cards): split_person parks of vbb-perf-history, efi-a11y s6, efi-tests-vue2 (owner edited the file after the park).
