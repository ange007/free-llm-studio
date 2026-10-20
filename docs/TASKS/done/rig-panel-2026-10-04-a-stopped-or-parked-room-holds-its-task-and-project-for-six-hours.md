---
id: rig-panel-2026-10-04-a-stopped-or-parked-room-holds-its-task-and-project-for-six-hours
project: free-llm
source: measurement
severity: moderate
evidence:
  - "Room a8aba80b (vicus, throttled by a 429 storm, 189 calls, no finish) was stopped with the panel's `stop` at 04:27
    UTC and then given the owner decision `park` (04:30, 'проект відпущено'). Both leave the canvas status `paused`;
    `dispatch_room_holds()` treats a `paused` room as holding the task and the project until
    AUTODISPATCH_PAUSED_HOLD_H (6 h) has passed, so every later dispatch on that task or any other vicus task was
    refused: 'room a8aba80b is already on it (paused)'."
  - "`park` says the project is released and the card says so, but the dispatch guard does not read the park."
acceptance: "a room the owner parked (or stopped for good) holds neither its task nor its project: the guard reads the
  `parked` marker, or `park` moves the room out of `paused`; a refused-dispatch test pins the case."
generated_by: owner
proposed_on: 2026-10-04
---

# `park` releases the project on the card and not in the guard

## Note 2026-10-04, panel batch 5 (the queue hold line)

The line «у проєкті вже працює 2 з 1 кімнат» for vicus was two **paused** attempts (a8aba80b, 7d1ab530) of one task, each counted against a limit of 1,
while the dispatch endpoint's guard counts a task's older attempts as one. rig-autodispatch now counts places (one per task) and the line says
«зайнято місць: N при ліміті L (кімната в паузі теж тримає місце)». The other group, libs/@foundation, was two running rooms on two tasks at a limit of 1:
the limit really was exceeded there. Reviewer rooms have no project and were never counted. Whether a paused room should hold its place for six hours is
this task's question, and is still open.

## Closed 2026-10-13 (triage): done

Evidence: 3f22bde9 (archive: «rig: only a working room holds its project») + bd592181 (archive: «rig: fix the review's defects in 'only a working room holds its…») only a working room holds its project (places.stale, test_only_a_working_room_holds_its_project)
