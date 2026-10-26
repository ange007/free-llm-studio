---
id: rig-room-2026-10-27-the-rooms-own-memory-file-is-loaded-whole-into-every-room
project: free-llm-studio
source: measurement
severity: moderate
depends_on: []
evidence:
  - "2026-10-27, room 5c3ef7b1 (worker-lib, rig/prefix-measure.py): `MEMORY_CONTEXT` is 5,865 chars, 1,601 o200k tokens of a 14,699-token first call (11%), the largest single block the rig can still shrink. The file is `/home/openhands/.openhands/memory/MEMORY.md` on the canvas, 8,203 bytes, last appended 2026-10-26 21:24 by a room (a new `## efi-validation-required-multilang-empty` section)."
  - "It holds the specifics of kontrl, vue-edit-form-inputs and pie-js in every room of every project, and grows with each room that adds a section; the pointer pass (7b42b345) shrank the workspace skill and dynamic_context still rose (pie-js 10.8k -> 12.9k chars) because of it."
  - "SDK 1.49.3: `AgentContext.load_memory` / `openhands.sdk.context.memory.load_memory(working_dir)` reads the whole file at conversation start into `<MEMORY_CONTEXT>`."
acceptance: "A room's MEMORY_CONTEXT is an index, at most about 600 tokens however large the file grows (heading, one line, the file path to read when it applies), built by one rule for every project with no project named; the text is identical for every call of a room (cache prefix intact). Simulated before shipping against the measured rooms (docs/TASKS rig-room-2026-10-13-shrink-the-fixed-prompt-prefix, Measurement 2026-10-27: 1,600 tokens is -3.7% of uncached tokens, up to -5.3%). First-round ok-rate over about 20 rooms not lower."
generated_by: rig-room-2026-10-13-shrink-the-fixed-prefix
priority: P2
estimate_h: 4
---

# The rooms' own memory file is loaded whole into every room

Wrap or replace the SDK's `load_memory` in the canvas launch patches (canvas_ui_tool.py, beside `_apply_on_demand_sections`) so a memory file
over the cap is shown as an index, and keep the safety rule of on_demand_sections.py (a section about secrets or destructive commands is not moved).
Decide with the owner whether the memory should be per project instead (a room of one project reading only its own section).
