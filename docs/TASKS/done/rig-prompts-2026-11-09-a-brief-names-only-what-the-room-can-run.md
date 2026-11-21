---
id: rig-prompts-2026-11-09-a-brief-names-only-what-the-room-can-run
project: free-llm-studio
status: done
resolved_on: 2026-11-22
outcome: "Items 1-2: prompts.runnable_text rewrites a git checkout/restore from a ref and a foreign worktree key in the brief (2026-11-21). Item 3: the cap was the SDK, not serverkit - every MCP call cut at 300 s (151 calls in 50 of 196 rooms over 14 days); the canvas_ui_tool shim mcp_run_wait makes a tool with a timeout argument wait serverkit's own run budget plus 60 s. Item 4 dropped on measurement: 0 rooms with 3 identical blocked outcomes in 14 days."
severity: major
source: measurement
estimate_h: 4
files: devtools-stacks/rig-core/rigcore/panel/brief.py, devtools-stacks/rig-core/rigcore/common/prompts.py, devtools-stacks/rig-core/rigcore/outcome.py, devtools-stacks/rig-core/rigcore/supervise/nudges.py, tests/test_a_brief_names_only_what_the_room_can_run_2026_11_09.py
check: rig/slot-test <slot> tests/test_a_brief_names_only_what_the_room_can_run_2026_11_09.py
evidence:
  - "2026-11-09, room dc51da04 (pie-js multi-page s8 e2e flow): the brief's step `git checkout 794077f1 -- <spec>` was refused by the git-writes hook 4 times; the room kept trying it."
  - "2026-11-09, room 6088833b (pie-js-67): its DONE WHEN named the worktree of the retired room ff6e291b, so every call answered `DENIED: room retired` (devtools-stacks/app-host-scripts/sk-run:449) and the room could not prove its work."
  - "2026-11-09, room d48577a3: `npm test` through run_npm_script timed out 21 times at 60 s (the suite runs longer), and the room sent 111 `blocked` submissions without ending."
  - "devtools-stacks/canvas-workspace/deny-git-writes.py:40 and :112: `checkout` is in the list of git sub-commands the hook refuses, so a brief may not tell a room to run one; a read such as `git show <sha>:<path>` is not in the list."
  - "devtools-stacks/rig-core/rigcore/common/prompts.py:116 done_when and devtools-stacks/rig-core/rigcore/panel/brief.py:97 worker_brief (the worktree key comes from the room's own path, line 111) build the DONE WHEN and the steps from the task file text with no check that a named command or worktree is one the room has."
  - "devtools-stacks/rig-core/rigcore/outcome.py:77-83 documents state `blocked` for a refused command and devtools-stacks/rig-core/rigcore/supervise/nudges.py:37 repeated_action(evs, need=3) detects a repeated call, but nothing ends a room after identical `blocked` submissions."
  - "devtools-stacks/serverkit-mcp/server.py:677-684: run_npm_script takes timeout 60..1800 (default 960); the 60 s that cut the suite is a cap on the room's side of the tool call, not this default."
acceptance: "tests/test_a_brief_names_only_what_the_room_can_run_2026_11_09.py (new) fails before the change and passes after it: worker_brief/done_when for a task whose text names a git write the hook refuses (git checkout <sha> -- file) or a worktree key that is not the room's own tree gives a brief that does not contain them (the first is rewritten to git show <sha>:<path> > <path>, the second to the room's own key), a full-suite check is routed to a tool whose cap is at least the suite's measured duration, and the third consecutive `blocked` outcome of one room with the same note ends the room with one card; the rest of tests/test_brief_says_where_the_code_is.py stays green."
---

# A brief names only commands the hooks allow and the room's own worktree; blocked submissions end the room

Three rooms spent their budget on a step the brief gave them and the rig refused (evidence 1-3): a git write the hook denies, a retired worktree, and a
full suite sent through a tool that is cut at 60 s. The room cannot tell a defect of the task from a defect of its brief, so it repeats.

## What changes

1. `tests/test_a_brief_names_only_what_the_room_can_run_2026_11_09.py` (new, beside `tests/test_brief_says_where_the_code_is.py`): the cases in the acceptance.
2. `devtools-stacks/rig-core/rigcore/panel/brief.py` `worker_brief`: before the task text goes into the brief, rewrite `git checkout <sha> -- <path>` into
   `git show <sha>:<path> > <path>` (the sub-commands come from the hook's own list in `deny-git-writes.py`, read, not copied), and a worktree key that
   is not the room's own into the room's key (`key.group(1)`, line 111).
3. `devtools-stacks/rig-core/rigcore/common/prompts.py` `done_when`: a check that runs a whole suite names the tool and timeout whose cap covers the suite's measured duration;
   find first where the 60 s cap on `run_npm_script` sits (evidence 7) and name the call that is not cut (the runner's own suite call), never a longer timeout argument the cap overrides.
4. `devtools-stacks/rig-core/rigcore/supervise/nudges.py`: after 3 consecutive `blocked` outcomes of one room with the same note (`outcome.py` records them),
   end the room with one card saying the brief names a call the room cannot make; no more rooms are opened on that text until the file changes.

## How to verify

`rig/slot-test <slot> tests/test_a_brief_names_only_what_the_room_can_run_2026_11_09.py`, then `rig/slot-test <slot> tests/test_brief_says_where_the_code_is.py`.

## Out of scope

The hooks' own lists, the git-writes rules, how long a suite takes, the contents of any project's task file (the rewrite happens in the brief, not in the file).

## Progress 2026-11-21

Items 1 and 2 are done: `prompts.runnable_text` rewrites `git checkout <ref> -- <path>` and `git restore --source=<ref> <path>` into `git show <ref>:<path> > <path>`, and a ServerKit worktree key that is not the room own (`worktree="<8 hex>"`, `--in=<8 hex>`) into its own; applied to the task steps and the plan in `worker_brief` and to the steps of `task_block` (heirs, fix rounds). Test: tests/test_a_brief_names_only_what_the_room_can_run_2026_11_09.py (4 tests, red on the base). The rewrite covers the one git write a brief legitimately asks for (restoring a file from a commit); the other sub-commands of the hook have no read-only equivalent and are not rewritten.

Still open: item 3 (find where the 60 s cap on run_npm_script sits and route a whole-suite check to a call that is not cut) and item 4 (end a room after 3 consecutive `blocked` outcomes with the same note, one card). Item 4 needs the room-stop path of the bridge and is the larger part.

## Progress 2026-11-22 (closed)

Item 3, measured on 192.168.1.232 over 2026-11-08..22: no 60 s cut is left anywhere, but 151 MCP calls in 50 of 196 rooms ended with
"MCP tool '<name>' timed out after 300 seconds" (run_unit_spec 74, run_e2e 25, run_npm_script 23, run_suite 10, install_deps 8), several called
with `timeout: 900`. The cut is the SDK's: openhands-sdk 1.49.3 `MCP_TOOL_TIMEOUT_SECONDS = 300` (openhands/sdk/mcp/tool.py) and the transport's
httpx read (`mcp.shared._httpx_utils.MCP_DEFAULT_SSE_READ_TIMEOUT`, 300), neither a setting, while serverkit runs a call for up to 960 s by default
(1800 asked), the wait for a test seat on the application host included. The room got a generic timeout, called again, and the first run kept its
seat. `devtools-stacks/canvas-workspace/rig-tools/canvas_ui_tool.py` `_apply_mcp_run_wait` (shim `mcp_run_wait`): a tool whose schema declares
`timeout` waits, per call, serverkit's own budget for that call plus 60 s (`MCP_RUN_*`, kept equal to serverkit's rule by the test); every other
MCP tool keeps 300 s; the read timeout is raised to 1860 s. A room waiting on a tool is under the 90 min `STALL_TOOL_SECONDS` rung, so the longer
wait trips no stall guard. Checked live against SDK 1.49.3 in the agent-canvas container (a throwaway process). Test:
tests/test_an_mcp_run_waits_its_own_budget_2026_11_22.py. Effective after the ship and an agent-canvas restart.

Item 4, measured the same way: 0 rooms with 3 consecutive `blocked` outcomes with the same note in 14 days (1 room of 196 said `blocked` at
all); the 2026-11-09 room was the 60 s cut of item 3. Not built. What remains is repeated `done`: 15 rooms sent an outcome again with no user
message between, 44 of the 63 extra calls in one room (325b8f32, 2026-11-16), each answered only "Tool call dispatched to client."; small, not filed.
