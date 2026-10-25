---
id: rig-panel-2026-10-19-a-new-project-is-not-ready-for-rooms-until-three-more-things-are-done
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "`rigcore/panel/projectnew.NOT_DONE` names what a project made from the panel still lacks: `hooks` (`.openhands/hooks.json`, which `worktrees.room_preflight` only warns about - \"a room there runs with no pre_tool_use guard (run oh-hooks-apply)\"), `suite` (no test command: the merge gate has nothing to run) and `stack` (a VM 105 application stack through `sk-run`, for projects that serve something)."
  - "`dispatch_task` refuses a room with no guard (`_dispatch.canvas_hooks() is None`) and `room_preflight` warns on a drifted `hooks.json`, so the first room on a new project works only after `oh-hooks-apply` ran."
acceptance: "After `create`, one more control (or the same dialog's second step) applies the guard hooks to the new project, and the preview names the test suite and the stack as still to do with the command that does each; a new project's first dispatched room starts without a preflight warning about hooks. Proven live on a scratch project, then removed."
generated_by: owner
proposed_on: 2026-10-19
---

# What a new project still needs before its first room

The panel's new project (`rig-panel-2026-10-19-the-owner-cannot-make-a-project-from-the-panel`) makes the folder, the minimal files and the first commit, and says in its preview what it does not do. This is that remainder: the hooks are a copy the host already knows how to make (`oh-hooks-apply`), the suite and the stack are per-project decisions that need the owner or an agent.

Out of scope: choosing a suite for the owner.
