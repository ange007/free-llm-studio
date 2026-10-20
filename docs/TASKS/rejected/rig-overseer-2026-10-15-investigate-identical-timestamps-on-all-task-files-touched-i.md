---
id: rig-overseer-2026-10-15-investigate-identical-timestamps-on-all-task-files-touched-i
project: free-llm
source: rig-overseer
severity: minor
evidence:
  - "TASK FILES TOUCHED IN THE WINDOW: 3 open, 7 in done/ ... 4h 56m ago (repeated 10 times)"
acceptance: Each task file shows a distinct last-touched time reflecting its actual modification history.
generated_by: rig-overseer
proposed_on: 2026-10-15
status: rejected
closed_on: 2026-10-18
triage: "Noise. Ten files with one stamp is one operation (a checkout, merge or MEGA sync) rewriting mtime, which task_movement reads on purpose ('mtime, not git'). The digest's 'task files touched' counts only the rig repo's own docs/TASKS and done/ by mtime (rig-overseer task_movement); rooms work tasks of other projects whose files live in those trees (vicus/docs/TASKS/done/vicus-e2e-60-twenty-eight-red-after-yesterdays-work.md exists), and a checkout, merge or MEGA sync rewrites mtime for every file it touches. Fix of the digest: rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults. (2026-10-18)"
---

# Investigate identical timestamps on all task files touched in window

All 10 task files (3 open, 7 done) listed under 'TASK FILES TOUCHED IN THE WINDOW' show the exact same timestamp '4h 56m ago', which is statistically implausible for independent activity and suggests a bulk operation or timestamp bug that erases per-file traceability.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-10-15; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Closed 2026-10-18 (triage): noise: mtime is rewritten by one operation

Noise. Ten files with one stamp is one operation (a checkout, merge or MEGA sync) rewriting mtime, which task_movement reads on purpose ('mtime, not git'). The digest's 'task files touched' counts only the rig repo's own docs/TASKS and done/ by mtime (rig-overseer task_movement); rooms work tasks of other projects whose files live in those trees (vicus/docs/TASKS/done/vicus-e2e-60-twenty-eight-red-after-yesterdays-work.md exists), and a checkout, merge or MEGA sync rewrites mtime for every file it touches. Fix of the digest: rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults.
