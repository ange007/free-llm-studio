---
id: rig-dispatch-2026-11-01-a-task-later-split-into-stages-was-first-tried-whole
project: free-llm-studio
status: proposed
priority: P2
severity: moderate
source: measurement
estimate_h: 4
evidence:
  - "docs/research/2026-11-01-calls-per-merge.md section 5 cause 4: 51 rooms on parent tasks that were later split into stages cost 5,415 calls (15 %) and 175 M input tokens in 7 days; e.g. pie-js-text-on-phone-sheet-preview-tile took 10 rooms and 1,170 calls before its stages"
  - "the dispatcher already asks the scout before a room (rig-autodispatch journal: 'asks the scout first'); the split happens only after whole-task rooms failed"
acceptance: "A research note docs/research/<date>-split-before-first-room.md measures, over the tasks split in the last 14 days, which signals known at intake (estimate_h, files count, acceptance size, scout's size verdict) would have split them before the first room, and the false-split rate on tasks that merged whole; the task closes with a go/no-go and, on go, a follow-up task with a check naming the threshold."
---

# A task later split into stages was first tried whole

Tasks that end up split cost 15 % of all calls in whole-task rooms before the split (evidence 1). Measure which intake signals
would have split them first, and at what false-split cost, before changing the dispatcher.

## What changes

1. From goal records and task files, list the split tasks of 14 days and the merged-whole tasks; compare the intake signals.
2. Write the note with the threshold and its cost.

## Out of scope

Changing the scout or the dispatcher in this task.
