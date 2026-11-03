---
status: done
closed: 2026-11-03
id: rig-model-2026-09-23-the-plan-lane-answers-empty-and-a-room-finishes-having-edited-nothing
project: free-llm-studio
source: measurement
severity: major
evidence:
  - "pie-js-17 (room 00fee4fc, litellm_proxy/plan, 2026-09-23 05:16-08:23): 567 events, 190 actions (58
    think, 74 terminal, 58 file_editor - every one of them `view`), 0 edits, 81 environment messages 'Your
    last response did not include a function call or a message', last agent message `}`. Status
    finished, branch and tree clean."
  - "pie-js-18 (room f7d54b0f, litellm_proxy/plan, 08:40-12:26): 343 events, 7 file_editor calls all
    `view`, 0 edits, 50 of the same nudges, last agent message `ld}`. Status finished, branch and tree
    clean."
  - "For contrast, kontrl-e2e-61 (ae2ee82f) on the same lane the same night: 12 nudges, one edit, a
    submit_task_outcome_v1 call - the lane can finish a small task."
acceptance: "Name which deployment(s) served the plan lane for those two rooms (spend log by room key
  room-00fee4fc-*/room-f7d54b0f-*), show whether empty/garbled completions are that deployment's
  signature, and either take it out of agent-facing lanes or make a room that has produced N consecutive
  empty replies stop as `error` with that reason instead of `finished`."
generated_by: measurement
proposed_on: 2026-09-23
priority: P2
estimate_h: 2
triage: "No code stops a room after N consecutive empty replies, no done twin; evidence = two 09-23 rooms; re-check against current rooms (unverified) (2026-10-13)"
---

# The plan lane answers empty, and a room finishes having edited nothing

pie-js-17 and pie-js-18 did not strand work - they never did any. Seven hours of wall clock between them,
no edit, and a `finished` that reads exactly like the rooms that did work.

## Re-measured 2026-10-13: not reproducing

56 rooms in 7 days. The longest run of empty replies is 2 (the original runs were 81 and 50). Every room that got empty replies kept editing, so the existing nudge recovers. The guard is still missing; if it is built, use N of about 8 to 10 through `rotate_worker`. Downgraded to P2.

## Outcome (2026-11-03)

Closed as stale: not reproducing. The file's own re-measure of 2026-10-13 (56 rooms in 7 days) found the longest run of empty replies at 2 against the original 81 and 50, and every room that got empty replies kept editing, so the existing nudge recovers. That measurement was not repeated today.

- Left: the guard (stop a room as `error` after N consecutive empty replies, N 8 to 10, through `rotate_worker`) was never built. It is not filed again; if rooms finish with no edit and a run of empty replies, file a new task with the room ids and the serving deployment (spend log by room key).
