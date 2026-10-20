---
id: rig-panel-2026-10-15-changing-actions-are-offered-while-a-room-works
project: free-llm
source: owner-report
severity: high
status: done
resolved_on: 2026-10-15
outcome: "one predicate (rigcore.panel.working.room_active) and one action table; while a room works on a task every changing action is off in the pages and answers 409 'a room is working on this task' from the endpoints; stop, abandon, the room's own questions and all reads stay"
evidence:
  - "Owner, 2026-10-15: on the task page, review actions are available while the room is working. That is not safe. Remove the buttons that make changes and could break something. Viewing files is fine."
  - "The task page's four decisions were on whenever the task had a room (taskpage.decide_of), the card menu offered continue/requeue/abandon/preview, the hero offered split/close/clear, and the endpoints refused only a few cases (delete of a running room, a second decision)."
acceptance: "(a) while a room of the task is running, starting, waiting for a yes/no, or a fix round or review round runs for it, every action that changes the room's work, branch, verdict or task file is off on the task page, the inbox cards and the rooms table, with the reason. (b) every such endpoint answers 409 with the same reason, whatever the page says. (c) stop and abandon stay on, with a confirm; the answer to the room's own question and every view stay on. (d) i18n en/uk."
---

# Inventory (rigcore.panel.working.ACTION_INVENTORY, PANEL_KEY_ACTION)

- Read, always on: open the task file, files, diff, comments, logs and canvas links (GET), `/api/comment`, `/api/comment/drop`, `/api/viewed` (the owner's own draft), `/api/dash/room admit` (a probe).
- Answer, on: `/api/ask` (answer a room's question), `/api/confirm` (allow or refuse the sandbox's yes/no). The room waits for exactly this.
- Brake, on, with a confirm: `/api/dash/room stop`, `/api/dash/room abandon`.
- Changing, off while the task works: `/api/decide` merge, park, overrule, fix, skip, task, minors, reviewer, preview, automerge_stop, revert, buildfix; `/api/dash/room` run, continue, requeue, delete, review; `/api/dash/task` dispatch (also from a clean base), split, whole, note, assume; `/api/dash/task-hold` clear, close; `/api/send`. An action nobody listed is changing.

# What changed

- `rigcore.panel.working`: `room_active(row)` (running, starting, waiting_for_confirmation), `working_tasks(rows)` (a reviewer row takes its parent's task), the table, `working_refusal` (endpoints) and `working_key_off` (pages).
- `rigcore.panel.inbox`: every card says `working`; a changing action is `off: "working"` with the reason. `rigcore.panel.taskpage`: `working`, `working_why`, the four decisions off, the card menu's `off` map for every key, `stop` and `abandon` added to the menu while the room works.
- review-server: `working_refusal` (a fresh canvas read, not the 30 s rooms cache) in front of `/api/dash/task`, `/api/dash/task-hold`, `/api/dash/room`, `/api/decide`, `/api/send`; the rooms rows carry `working`.
- Panel (static files): `offWorking` and `off_working` (en/uk) in panel.js; task.html hero and assumption buttons; review.js decisions, menu and a stop entry; dash.html run, delete, continue, requeue and the review button.

# Proof

Tier 1: tests/test_panel_no_actions_while_a_room_works_2026_10_15.py walks the table, the inbox card, the task page and every changing endpoint over HTTP.
