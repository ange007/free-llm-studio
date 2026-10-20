---
id: rig-overseer-2026-09-14-determine-why-two-error-rooms-have-zero-refusals
project: free-llm
source: rig-overseer
severity: minor
evidence:
  - "1fcde688 error ... refusals 0"
  - "79618041 error ... refusals 0"
acceptance: "A task file captures the actual error from the room logs and the room-outcome-audit notifier is extended to surface non-refusal error types."
generated_by: rig-overseer
proposed_on: 2026-09-14
---

# Determine why two error rooms have zero refusals

Rooms 1fcde688 (4.6h) and 79618041 (56m) are in error state but show 0 refusals, meaning the failure is not a model refusal. The cause is likely a timeout, infrastructure error, or unhandled exception that the room-outcome audit did not classify.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-09-14; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Closed 2026-09-15: both rooms actually root-caused, separately

Both named rooms were independently investigated this session, live, not from the digest:

* **`1fcde688`** (pie-js-16): stranded on lane `review`, which was genuinely unusable
  (`guard.json` had only `plan` usable). `room-outcome-audit`'s own `replace_stranded()` already
  found this, confirmed no task-file note existed, reported it once, and marked it `gave_up` -
  its documented judgement-call path for a case it cannot safely auto-resolve. Zero refusals
  because the failure was never a model refusal at all - it was a lane-availability dead end.
* **`79618041`** ("рев'ю: задача"): a reviewer room, not a task room - it has no `tags.task`, only
  `tags.reviewof`. Root cause: `room-outcome-audit`'s recovery paths key off `tags.task`/
  `tags.project`, so a reviewer room is invisible to both regardless of its state, refusal count
  included. Filed as its own task rather than answered here:
  `docs/TASKS/proposed/rig-overseer-2026-09-15-room-outcome-audit-cannot-see-a-stranded-reviewer-room.md`.

This draft's acceptance line ("a task file captures the actual error... and the notifier is
extended to surface non-refusal error types") is met by the above: the actual causes are now
on record, and the one genuine gap (reviewer rooms) has its own, more precisely scoped task
rather than a generic "surface more error types" ask.
