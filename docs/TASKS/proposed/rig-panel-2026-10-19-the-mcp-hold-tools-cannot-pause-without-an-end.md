---
id: rig-panel-2026-10-19-the-mcp-hold-tools-cannot-pause-without-an-end
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "`rig/mcp/rig_ops.py` `task_hold(project, task, who, hours=4, why)` and `project_hold(project, who, hours=4, why, pause_rooms)` post `hours` only; the panel's endpoints now also take `indefinite: true` (`rigcore.panel.pageactions._flag`), so an agent cannot ask for the pause the owner's panel offers."
acceptance: "`task_hold` and `project_hold` take `indefinite: bool = False`, post it, and say in their docstrings that it never touches `project.level`; `task_holds()` shows `indefinite` on an entry. Proven by an addition to `tests/test_mcp_project_hold_2026_10_18.py` / `tests/test_mcp_task_hold_2026_10_18.py`."
generated_by: owner
proposed_on: 2026-10-19
---

# MCP parity for the pause with no end

Left out of the panel change on purpose: the MCP tool tests pin the exact payloads, and the owner asked for the panel's buttons.
