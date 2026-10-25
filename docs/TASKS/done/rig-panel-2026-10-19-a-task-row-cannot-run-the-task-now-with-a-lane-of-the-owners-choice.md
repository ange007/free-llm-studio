---
id: rig-panel-2026-10-19-a-task-row-cannot-run-the-task-now-with-a-lane-of-the-owners-choice
project: free-llm
source: owner
severity: moderate
evidence:
  - "The owner, 2026-10-19: any task should be runnable now from the list, with an optional lane, and a refusal should say which gate refused. Today `dispatch` is a button on the task page's cards only (`cards.js` `SEND.dispatch` / `newroom`, `POST /api/dash/task` `dispatch`); the projects page's task rows have no run button, and no caller can pass a lane (`dispatching.dispatch_task(task, project, from_scratch)`)."
  - "`dispatch_task` returned a bare `{ok: False, error}` from every refusal (12 return sites), so a page could not say which question refused, and the one owner override it had (`from_scratch`) is a destructive branch reset, not a way past a park."
  - "The dispatcher's owner overrides, measured: `cleared_on:` lifts a park, a cap and an ended ladder (`parked.owner_hold_detail(cleared=...)`, the card's `clear`), and `places.admit(owner=True)` lets an owner's start pass the fix rounds waiting for a lane (`fix_first`) and a second room on the same task. Nothing lifts the lanes full, the project's room limit, a hold taken by hand, a blocked file or a check that cannot be measured. Quiet hours (`settings.quiet_window`) are notifications only (rig-autodispatch: \"No quiet hours here on purpose\", 2026-09-21); the same-task cool-off (`cooloff.cooloff_hold`) is the machine's alone."
acceptance: "Every open task row on /projects and the task page has a Run button; its dialog lists the gates `dispatch_task` asks and which refuse now (`GET /api/dash/run-options`), offers the lanes a room may be started on (`CANVAS_LANES` the gateway lists, never a paid one), and `POST /api/dash/task` `dispatch` with `lane` and `override` keeps every gate: a refusal names its `gate`, and \"start anyway\" is offered, and honoured, only for a park/cap (`clear`) and for waiting fix rounds (`owner`). Proven by `tests/tier2/test_panel_controls_api.py` (the gates and lanes listed, a park refused then started through `clear`, an unlisted lane refused, no override for ticked boxes / a paused gateway / the room limit / a hold by hand, 409 `working` still applies) and `tests/test_panel_project_task_controls_2026_10_19.py::test_start_anyway_is_offered_for_a_park_and_for_waiting_fix_rounds_and_for_nothing_else`."
generated_by: owner
proposed_on: 2026-10-19
---

# Run any task now, from the list, with a lane

`rigcore.panel.rungates` is the read-only list of gates (`gates`, `options`) and the click (`run_now`); `dispatching.dispatch_task` gained `lane_choice` and `owner` and tags every pre-room refusal with its `gate` (`refused_by`). The plain dispatch the autodispatcher posts is unchanged except for the extra keys in a refusal.

## Out of scope
- Showing the machine dispatcher's same-task cool-off in the dialog (it needs the dispatcher's own state, a layer the panel does not import).
- A paid lane from a click: money is spent only by an explicit switch (`provision_room(lane="last-chance")`), never by a dispatch.
