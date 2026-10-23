---
id: rig-dispatch-2026-10-23-a-room-past-the-action-count-merged-rooms-need-hands-its-stage-back
project: free-llm
source: measurement
severity: major
status: done
resolved_on: 2026-10-24
outcome: "a task room past the budget (90th rank of the actions of the last 14 days of merged, not heir-assisted rooms, within 100 and the step limit; 141 on the data of 2026-10-24) with no green run of its head is stopped with the reason on the panel and its stage goes to the re-split (a stage to the owner); a room with a green run finishes; the number is read from the goal records' `actions`, so it takes effect when 8 merged rooms carry the stamp"
parent: rig-dispatch-2026-10-21-a-stage-that-burns-rooms-is-split-again-not-reopened
depends_on: []
evidence:
  - "docs/research/2026-10-23-room-productivity.md, 43 task rooms created 2026-10-18..23 (rig/room-steps --since 2026-10-18 on CT 109): the 13 merged rooms took 23, 35, 38, 40, 78, 82, 84, 101, 135, 159, 292, 341 and 495 actions; two of the three over 200 (6a431499, d362cf9b) were merged through an heir that started fresh."
  - "Rooms over 200 actions: 23 rooms, 3 merged, 216.8M prompt tokens (81% of the window's 267.2M). Rooms of 200 actions or fewer: 20 rooms, 10 merged, 50.4M tokens. 46% of all prompt tokens (121.8M) were spent after a room's 150th action."
  - "The step limit is `TASK_ITERATIONS` (devtools-stacks/rig-core/rigcore/common/config.py:554, 300); 9 rooms of the window ended `MaxIterationsReached`. The budget nudge (devtools-stacks/rig-core/rigcore/supervise/nudges.py `nudge_budget`) told ed73b1e6, 433bdfc1, 04b1243c, 47b80640, 1270df07 'Stop exploring and wrap up now' at 150 steps; each ran on to the limit."
  - "pie-js-30 s3 and s4 took 6 and 5 rooms; ed73b1e6 alone ran 733 actions with 49 condensations and 17 edits."
check: "rig/slot-test <slot> tests/test_a_room_past_the_merged_rooms_budget_hands_its_stage_back.py"
acceptance: "The new test tests/test_a_room_past_the_merged_rooms_budget_hands_its_stage_back.py shows that a task room whose action count passes the budget read from data (the share of merged rooms that needed fewer actions) with no green DONE WHEN run is ended with a reason the panel shows and its stage is handed to the re-split of rig-dispatch-2026-10-21-a-stage-that-burns-rooms-is-split-again-not-reopened, and that a room with a green run past the same count is left to finish."
estimate_h: 4
files: devtools-stacks/rig-core/rigcore/supervise/nudges.py, devtools-stacks/rig-core/rigcore/common/budget.py, devtools-stacks/rig-core/rigcore/common/config.py, rig/room-steps
generated_by: agent
proposed_on: 2026-10-23
---

# A room past the action count merged rooms need hands its stage back

A room that has not reached a green check by the point where nearly every merged room had finished almost never merges, yet it is
left to run to 300 steps (evidence 1-3). Those late steps are almost half of all room tokens.

## What changes

1. `rig/room-steps` (or a small reader beside it) publishes the budget as data: the action count by which 90% of the merged rooms of
   the last 14 days had finished, with a floor and a ceiling; no number is written into code.
2. `rigcore/supervise/nudges.py` `nudge_budget`: when a task room passes that count and its goal record has no green DONE WHEN run on
   its head, the room is stopped with a reason (`over the action budget merged rooms need`) instead of being told to wrap up.
3. The stage goes to the re-split of the parent task (`rig-dispatch-2026-10-21-...`), never to another room on the same brief.

## How to verify

The new test drives `nudge_budget` with a stub canvas: a room at the budget with no green run is stopped and its stage marked for a
re-split; a room with a green run is not. A week after shipping, `rig/room-steps` shows the tokens spent after action 150 fall from 46%.

## Out of scope

Reviewer rooms and fix rounds (their own budgets), the 300-step canvas limit itself, the lane ladder.

## For the owner

One merge of the 13 (9a6c51e2, 495 actions) came that late on its own. Ending such rooms trades it for about 100M tokens in five days;
the budget's percentile is the knob.
