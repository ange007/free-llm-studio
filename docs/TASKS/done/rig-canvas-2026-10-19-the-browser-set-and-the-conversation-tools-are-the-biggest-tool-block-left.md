---
status: superseded
superseded_by: "docs/research/2026-11-03-room-efficiency-plan.md step 6 (tool trimming per profile)"
id: rig-canvas-2026-10-19-the-browser-set-and-the-conversation-tools-are-the-biggest-tool-block-left
project: free-llm-studio
source: measurement
severity: minor
generated_by: rig room feat/tools-on-demand (rig-canvas-2026-10-06-tools-on-demand)
---

# What is left of the tool block after the proxy: the browser set and the conversation tools

After `find_tool`/`call_tool` (ServerKit) and `need_tools_v1` (worker rooms), the largest tool definitions every settings-built room still
carries, measured 2026-10-19 on CT 109 (serialised definitions, `room-tool-block`):

| block | tools | characters | calls in 80 retained rooms |
|---|---|---|---|
| `browser_tool_set` (full, dev+browser, frontend) | 14 | 5,312 | 4 (one room) |
| `conversation_*` MCP (all settings rooms) | 5 | 3,891 | 0 |
| `task_tracker` (full, dev+browser, frontend) | 1 | 5,234 | 34 in 5 of 7 settings rooms |
| `task` (every room with `task_tool_set`) | 1 | 5,276 | 107 in 16 of 33 lib rooms, 50 in 11 of 25 app rooms |

1. `need_tools_v1` is offered to worker profiles only (`offered_to`). A settings-built room is a person's room (it has `/tools`), but the
   browser set is the one block here that is both big and almost never called. Offer the tool to settings rooms too (the heir takes
   `tools_profile`, not `agent_profile`: a set maps to `{"tools_profile": "dev+browser"}`), then drop `browser_tool_set` from `frontend` and
   `dev`-class rooms when the task text names no page work (`pick_profile` already sends visual words to `full`).
2. The same pair for `conversation-mcp` (switch_model, clear_context, context_size, list_models, ai_command): the skills name them, they
   were never called. The proxy code in serverkit-mcp (`proxy_*` helpers) is pure; lift it into one shared module copied into both images
   rather than writing it twice.
3. After the install of the first slice: run `room-tool-block --since <install date>` for the first `full` rooms and compare the block and the
   failed-call rate with the baseline in the task file before doing 1 and 2.

Not `task`/`task_tracker`: both are called by a third to a half of the rooms that carry them.
