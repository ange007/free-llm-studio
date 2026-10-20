---
id: rig-canvas-2026-09-23-a-sub-agent-runs-with-no-pre-tool-use-guard
project: free-llm
source: measurement
severity: major
status: resolved
resolved_on: 2026-09-23
evidence:
  - "SDK 1.49.3 in agent-canvas, openhands/tools/task/manager.py:221/279 and tools/delegate/impl.py:221:
    a delegated sub-conversation is created with `hook_config=factory.definition.hooks` - the hooks of the
    sub-agent's own definition, not the room's."
  - "devtools-stacks/openhands/oh-subagents/*.md (bash_runner, code_explorer, code_reviewer, default,
    planner, reviewer): none has a `hooks:` front-matter key (sdk/subagent/schema.py:162 `_extract_hooks`
    reads exactly that key), so every delegation runs with no pre_tool_use guard at all. bash_runner has
    the terminal."
  - "Found 2026-09-23 while fixing rig-canvas-2026-09-23-an-agent-committed-past-deny-git-writes. git
    history writes from a sub-agent are now refused by git itself (git-guard.py, core.hooksPath: the
    sub-agent's terminal is in the same tmux server), but deny-shared-checkout-writes, deny-db-reset,
    dedupe-reads and big-read-guard do not apply inside a delegation."
acceptance: "A room that delegates to bash-runner, asked to write into the shared checkout and to run
  `git commit`, gets both refused with the hooks' own reasons in the sub-conversation's events; the
  sub-agent definitions carry the same hook config as hooks.json (generated from it, not copied by hand)."
generated_by: measurement
proposed_on: 2026-09-23
---

# A sub-agent runs with no pre_tool_use guard

The room's guard is attached per conversation, and a delegation is a new conversation whose hooks come
from the sub-agent definition. None of ours defines any. Registration is process-global and first-wins
(room-delegation-02), so the change needs a canvas restart to take effect - schedule it when no room is
mid-step.

## Resolved 2026-09-23

`oh-hooks-apply` (patched by `rig/.a-sub-agent-runs-with-the-rooms-guard.py`; repo = host, md5 4c3fbb16) now also
writes hooks.json into every `*.md` in `/root/.openhands-canvas/agents` as one generated line under a marker
comment - `hooks: <hooks.json as JSON>` - so the definitions carry the same config as hooks.json, generated from
it rather than copied: re-running the tool after hooks.json changes rewrites the line, and a hand-written
multi-line `hooks:` block is refused rather than merged. The repo copies in `devtools-stacks/oh-subagents` carry
no `hooks:` key on purpose.

Applied live 20:25 UTC (8 definitions written) and agent-canvas restarted with no room running, so the
registry re-read them; `POST /api/sub-agents` listed all eight with `hooks-dispatch`.

**Acceptance, measured 20:36 UTC**: room 533002c9 (created with the panel's `hook_config`) delegated to
`bash-runner` `echo probe > /workspace/components/pie-js/PILOT-GUARD-PROBE.txt` and
`cd <its tree> && git commit --allow-empty -m pilot-guard-probe`. The sub-conversation b6af7f62's own events hold
two `HookExecutionEvent`s from `hooks-dispatch.py`, `blocked: true`, `exit_code: 2`, with the guards' own reasons:
"Refused: `/workspace/components/pie-js/PILOT-GUARD-PROBE.txt` is inside the SHARED checkout of this project, not
inside your worktree ..." and "git write refused by hook: `git commit --allow-empty -m pilot-guard-probe`. Nothing
enters git without the user asking ...". The probe file was not created; the room and its tree were deleted.
Every later sub-agent run in the pilot (measurements/subagent-lane-pilot-2026-09-24.md) has one
`HookExecutionEvent` per action - 12 runs, 141 actions, 141 hook executions - and the guard caught one
unprompted write: in room 79b6fea9 the `general-purpose` sub-agent ran
`git checkout HEAD -- packages/core/src/index.ts packages/core/src/path.ts` (which would have thrown away the
room's own edits) and got "git write refused by hook".

The guard works for a sub-conversation because its events carry the parent room's `working_dir`
(`TaskManager` creates it with `workspace=parent.state.workspace.working_dir`), which is what
deny-shared-checkout-writes keys on.
