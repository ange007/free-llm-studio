---
id: rig-overseer-2026-10-01-create-task-files-for-the-four-error-state-rooms-with-high-r
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "6f0a390a error pie-js-24-s15-add-image-object ? 31919s refusals 3"
  - "50ab0d53 error vicus-e2e-60-twenty-eight-red-after-yesterday ? 43352s refusals 7"
  - "94b176d9 error pie-js-04-pie-path-event ? 13797s refusals 20"
  - "TASK FILES TOUCHED IN THE WINDOW: 0 open, 0 in done/"
acceptance: "Each of the four rooms has a corresponding task file in open/ with a clear hypothesis and next action."
generated_by: rig-overseer
proposed_on: 2026-10-01
status: rejected
closed_on: 2026-10-18
triage: "Noise. These are task rooms of other projects: the vicus-e2e-60 task file is vicus/docs/TASKS/done/vicus-e2e-60-twenty-eight-red-after-yesterdays-work.md, and no pie-js-24 or pie-js-04 task file is in this repo either. The digest's 'task files touched' counts only the rig repo's own docs/TASKS and done/ by mtime (rig-overseer task_movement); rooms work tasks of other projects whose files live in those trees (vicus/docs/TASKS/done/vicus-e2e-60-twenty-eight-red-after-yesterdays-work.md exists), and a checkout, merge or MEGA sync rewrites mtime for every file it touches. Fix of the digest: rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults. (2026-10-18)"
---

# Create task files for the four error-state rooms with high refusal counts

Rooms 6f0a390a, 50ab0d53, 94b176d9, and 0877cd56 show 3, 7, 20, and 0 refusals respectively while in error or paused state, yet no task files exist to track root cause or remediation. The ledger is silent while the canvas shows active failure.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-10-01; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

> Seen again on 2026-10-02 - this is pass 1 that has reported the same fault.

> Seen again on 2026-10-03 - this is pass 2 that has reported the same fault.

> Seen again on 2026-10-04 - this is pass 3 that has reported the same fault.

> Seen again on 2026-10-05 - this is pass 4 that has reported the same fault.

> Seen again on 2026-10-10 - this is pass 5 that has reported the same fault.

> Seen again on 2026-10-11 - this is pass 6 that has reported the same fault.

## Closed 2026-10-18 (triage): noise: the rooms' task files exist, in their own projects

Noise. These are task rooms of other projects: the vicus-e2e-60 task file is vicus/docs/TASKS/done/vicus-e2e-60-twenty-eight-red-after-yesterdays-work.md, and no pie-js-24 or pie-js-04 task file is in this repo either. The digest's 'task files touched' counts only the rig repo's own docs/TASKS and done/ by mtime (rig-overseer task_movement); rooms work tasks of other projects whose files live in those trees (vicus/docs/TASKS/done/vicus-e2e-60-twenty-eight-red-after-yesterdays-work.md exists), and a checkout, merge or MEGA sync rewrites mtime for every file it touches. Fix of the digest: rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults.
