---
id: rig-overseer-2026-10-12-reconcile-task-file-inactivity-with-room-state-changes
project: free-llm
source: rig-overseer
severity: minor
evidence:
  - "TASK FILES TOUCHED IN THE WINDOW: 0 open, 0 in done/"
  - "ROOMS: 40 on the canvas (error 1, finished 32, paused 6, running 1)"
acceptance: At least one task file is created or updated in done/ when a room transitions to finished or paused state, verifiable by checking the done/ directory after a room state change.
generated_by: rig-overseer
proposed_on: 2026-10-12
status: rejected
closed_on: 2026-10-18
triage: "Noise. The digest's 'task files touched' counts only the rig repo's own docs/TASKS and done/ by mtime (rig-overseer task_movement); rooms work tasks of other projects whose files live in those trees (vicus/docs/TASKS/done/vicus-e2e-60-twenty-eight-red-after-yesterdays-work.md exists), and a checkout, merge or MEGA sync rewrites mtime for every file it touches. Fix of the digest: rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults. (2026-10-18)"
---

# Reconcile task file inactivity with room state changes

Despite 1 running room, 6 paused, and 32 finished rooms in the canvas, no task files were touched in the window (0 open, 0 in done/), indicating a breakdown in the task card-to-task-file synchronization mechanism that could hide work completion or failure states.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-10-12; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Closed 2026-10-18 (triage): noise: the digest metric is blind to other projects

Noise. The digest's 'task files touched' counts only the rig repo's own docs/TASKS and done/ by mtime (rig-overseer task_movement); rooms work tasks of other projects whose files live in those trees (vicus/docs/TASKS/done/vicus-e2e-60-twenty-eight-red-after-yesterdays-work.md exists), and a checkout, merge or MEGA sync rewrites mtime for every file it touches. Fix of the digest: rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults.
