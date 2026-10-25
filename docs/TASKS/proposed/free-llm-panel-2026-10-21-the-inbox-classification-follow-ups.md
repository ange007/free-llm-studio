---
id: free-llm-panel-2026-10-21-the-inbox-classification-follow-ups
project: free-llm-studio
source: measurement
severity: low
generated_by: the agent that made the inbox say who acts (cards / rig / stopped)
---

# The inbox's classification: what it still calls the rig's

`rigcore.panel.inbox` now puts a task of the rig's own repository, of a paused project and one taken by hand in `stopped` (state `paused`, next actor
`nobody`), and a park behind a dead room is the owner's card. Two kinds of task still sit in `rig` although the rig does nothing with them:

1. **DONE 2026-10-22 (audit F9, `common.projectmode.why_no_room`: the third code `project_off`, tier-2 fixtures list their projects by name).** **A project the owner never listed (`project.level` = `off`).** The dispatcher holds it (`project_off`, "automation is off for it"), the panel calls its
   open tasks `queued`. Not changed because the panel's test projects are unlisted too (every tier-2 and tier-3 fixture would become `stopped`), and
   because no project of the live rig is in that state today (2026-10-21: free-llm, kontrl, libs/@foundation are stopped by the rule above, pie-js is listed).
   `rooms.project_stop` is where a third code (`project_off`, from `settings.dispatch_level`) goes; the fixtures need a `projects` entry.
2. **A file that says `blocked_on:` something that is not a split.** `states.task_state` answers `waiting`/`blocked_on` and the dispatcher holds it
   (`blocked`, "the file says it is blocked"); only a person edits the file, so it is not "waiting on something the rig resolves". Whether it belongs in
   `stopped` (reason: the file) or in the owner's cards when the words name the owner (`OWNER_BLOCK` already does that) needs the owner's say.

Acceptance: `/api/inbox` `rig` holds only tasks the dispatcher or the bridge will move; `open.queued` equals the dispatcher's `pool.eligible` plus the tasks
that wait for a free lane.
