---
id: rig-overseer-2026-10-16-investigate-why-no-task-files-were-touched-in-the-window-whi
project: free-llm
source: rig-overseer
severity: minor
evidence:
  - "TASK FILES TOUCHED IN THE WINDOW: 0 open, 0 in done/"
  - "ROOMS: 100 on the canvas (error 5, finished 81, paused 10, running 3, stuck 1)"
acceptance: Confirm whether running and finished rooms in the window have corresponding task files in open/ or done/, and if not, identify where the handoff from room state to task file broke.
generated_by: rig-overseer
proposed_on: 2026-10-16
status: rejected
closed_on: 2026-10-18
triage: "Noise. The digest's 'task files touched' counts only the rig repo's own docs/TASKS and done/ by mtime (rig-overseer task_movement); rooms work tasks of other projects whose files live in those trees (vicus/docs/TASKS/done/vicus-e2e-60-twenty-eight-red-after-yesterdays-work.md exists), and a checkout, merge or MEGA sync rewrites mtime for every file it touches. Fix of the digest: rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults. (2026-10-18)"
---

# Investigate why no task files were touched in the window while rooms keep running

Zero task files were opened or closed in the window, yet rooms are running, erroring, and finishing. That suggests task-file creation is not keeping pace with room activity, or the panel's task-card view is not reflecting closed work.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-10-16; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Closed 2026-10-18 (triage): noise: the digest metric is blind to other projects

Noise. The digest's 'task files touched' counts only the rig repo's own docs/TASKS and done/ by mtime (rig-overseer task_movement); rooms work tasks of other projects whose files live in those trees (vicus/docs/TASKS/done/vicus-e2e-60-twenty-eight-red-after-yesterdays-work.md exists), and a checkout, merge or MEGA sync rewrites mtime for every file it touches. Fix of the digest: rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults.
