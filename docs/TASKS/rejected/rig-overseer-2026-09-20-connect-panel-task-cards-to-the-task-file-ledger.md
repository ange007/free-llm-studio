---
id: rig-overseer-2026-09-20-connect-panel-task-cards-to-the-task-file-ledger
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "TASK CARDS ON THE PANEL: 4 (gone 4)"
  - "TASK FILES TOUCHED IN THE WINDOW: 0 open, 0 in done/"
acceptance: "Each panel card transition creates or updates a corresponding task file so the ledger matches the panel count."
generated_by: rig-overseer
proposed_on: 2026-09-20
priority: P2
estimate_h: 2
triage: "no code links panel card transitions to task files; evidence is one digest line (2026-10-13)"
---

# Connect panel task cards to the task-file ledger

Four task cards moved on the panel (gone 4) yet the task-file system records zero opens and zero closes in the same window. Work is visible on the panel but leaves no auditable file trace.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-09-20; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Folded in on 2026-09-21: 3 earlier drafts of the same fault

`rig-overseer` reported the panel and the task-file ledger disagree about what happened on 4 separate nightly passes and, because its dedupe keyed on the title it had just written, filed a new file each time. Those files are merged here and raised to major; their evidence follows so nothing is lost with them.

**rig-overseer-2026-09-17-persist-task-panel-activity-to-task-files** - Persist task panel activity to task files
  - TASK CARDS ON THE PANEL: 4 (gone 4)
  - TASK FILES TOUCHED IN THE WINDOW: 0 open, 0 in done/
**rig-overseer-2026-09-18-investigate-missing-task-file-audit-trail** - Investigate missing task file audit trail
  - TASK CARDS ON THE PANEL: 4 (gone 4)
  - TASK FILES TOUCHED IN THE WINDOW: 0 open, 0 in done/
**rig-overseer-2026-09-19-align-task-panel-with-task-file-ledger** - Align task panel with task file ledger
  - TASK CARDS ON THE PANEL: 4 (gone 4)
  - TASK FILES TOUCHED IN THE WINDOW: 0 open, 0 in done/

> Merged by hand 2026-09-21. The dedupe itself is fixed in `rig-overseer` as of the same
> day: the prompt now carries what is already filed and a recurrence appends a dated line
> instead of a new file.

> Seen again on 2026-09-24 - this is pass 1 that has reported the same fault.

> Seen again on 2026-09-26 - this is pass 2 that has reported the same fault.

> Seen again on 2026-09-28 - this is pass 3 that has reported the same fault.

> Seen again on 2026-09-29 - this is pass 4 that has reported the same fault.

> Seen again on 2026-09-30 - this is pass 5 that has reported the same fault.
