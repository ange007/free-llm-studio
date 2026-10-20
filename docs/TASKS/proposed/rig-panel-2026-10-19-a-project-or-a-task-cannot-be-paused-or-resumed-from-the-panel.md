---
id: rig-panel-2026-10-19-a-project-or-a-task-cannot-be-paused-or-resumed-from-the-panel
project: free-llm
source: owner
severity: moderate
evidence:
  - "The owner, 2026-10-19: the API (`POST /api/dash/project` and `/api/dash/task` hold/release) and the MCP (`project_hold`, `project_release`, `task_hold`, `task_release`) can pause and resume, the panel cannot: `cards.js` calls `/api/dash/task-hold` for close/accept/clear only and `projects.html` called no hold action."
  - "A timed hold is capped at 72 h (`holds.MAX_HOURS`), so the owner had no way to pause a project for good except `project.level` = off, which also forgets the automation level the project had (kontrl and vicus were `auto-merge`, set to `off` as a stand-in). The owner, 2026-10-19: pausing must not change the automation level."
acceptance: "Every project row on /projects and every task row, and the task page, has Pause and Resume; Pause asks an optional reason and either hours or \"until I resume\" (`indefinite: true`: the same hold entry, flagged, `until` ten years away), the row shows the pause's kind, its end if it has one, who and why, the dispatcher skips a paused project or task with its reason (code `project_paused`), an indefinite pause survives the 72 h sweep, Resume clears it, and neither Pause nor Resume writes `project.level` (the settings store is byte-identical). Proven by `tests/tier2/test_panel_controls_api.py::test_an_indefinite_pause_is_its_own_state_survives_the_sweep_and_never_touches_the_automation_level`, `::test_a_task_hold_and_a_project_hold_show_on_the_project_list_and_the_task_page_and_resume_clears_them`, `::test_the_buttons_call_the_hold_endpoints_with_the_fields_the_api_takes` and `tests/test_panel_project_task_controls_2026_10_19.py` (the store, the dispatcher's sentence and code)."
generated_by: owner
proposed_on: 2026-10-19
---

# Pause and Resume in the panel

`holds.hold(..., indefinite=True)`, `holds.sentence`/`until_text` for the open case, `rigcore.panel.projects` (`held` on a project and on each task), `pageactions.hold_of` (the task page), `taskctl.js` (the dialog and the buttons).

After install the operator sets kontrl and vicus back to `auto-merge` and pauses them indefinitely; nothing here changes their level.

## Out of scope
- The MCP tools `project_hold` / `task_hold` still send timed holds only (`rig-panel-2026-10-19-the-mcp-hold-tools-cannot-pause-without-an-end`).
