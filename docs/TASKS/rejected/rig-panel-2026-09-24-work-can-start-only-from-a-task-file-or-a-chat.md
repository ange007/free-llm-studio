---
id: rig-panel-2026-09-24-work-can-start-only-from-a-task-file-or-a-chat
project: free-llm
source: audit
severity: minor
evidence:
  - "review-server `POST /api/dash/task` at 6467fc9 (archive: «fix: a room ends with a card the owner can open») accepts only `action=dispatch` with a `task` and a
    `project`, i.e. an existing `docs/TASKS/<task>.md`. There is no free-form 'new room with this brief'."
  - "Telegram `/new <text>` (and the project picker `np:`/`nn:`) is the other way to start work. For a user
    without Telegram, the remaining way is the canvas web UI, which the panel links to (`CANVAS_UI`)."
  - "A room created in the canvas UI gets no goal record and no supervision: `goal-watch.py
    adopt_panel_rooms()` adopts only rooms tagged `source=panel-dispatch` with a `branch`, and the bridge's
    `announce_orphans()` (Telegram-only, `events_loop`) is the only thing that notices such a room at all."
acceptance: "From the panel's Rooms or Tasks tab, a person can start a room with a free-text brief and a
  project (optionally no project), without writing a task file first. The room is tagged
  `source=panel-dispatch` with its own branch and key exactly like a task dispatch, `goal-watch` adopts it
  on its next pass, and it reaches the same ending (review, gate, merge card on the panel). A room that
  exists on the canvas and that neither the panel nor the bridge created is listed on the panel as
  'unsupervised', with an 'adopt' action."
generated_by: claude-opus-5.5
proposed_on: 2026-09-24
---

# Work can start only from a task file, or from a chat

The panel dispatches task files, and that is its designed path. The quick "do this" path is Telegram's
`/new`. Without Telegram it becomes the canvas UI, where a room silently falls outside everything that
supervises and finishes work.

## Shape

- A "new room" box on the Rooms tab: brief, project picker (the list `dash_tasks()` already knows), tier.
  It calls `dispatch_task()` with an inline brief in place of a file. Record the brief as the room's goal
  so `goal-watch` can redrive it.
- Orphans: `dash_rooms()` already lists every canvas room. Mark the ones with no `source` tag and no goal
  record, and offer "adopt", which writes the goal record from the room's tags the way `adopt_panel_rooms()`
  does.

Related: `docs/telegram-dependency-audit.md` (gap 8).

## Closed 2026-10-13 (triage): obsolete

Reason: `/api/dash/add-task` (review-server:8047, projects.html:321) writes a task file the panel dispatches; policy is task-file-only
