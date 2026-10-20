---
id: rig-canvas-2026-09-23-an-agent-committed-past-deny-git-writes
project: free-llm
source: measurement
severity: major
evidence:
  - "Room 16e641ba (panel-dispatch, kontrl-tariff-34-benefits-not-editable), 2026-09-23 01:20:47: the
    agent ran `cd /workspace/.worktrees/16e641ba-.../kontrl && git commit -m \"feat(tariffs): add benefits
    field with multilingual support ...\"` through the `terminal` tool, and it ran: commit b877bdc
    (author agent <agent@local>) is on task/kontrl-kontrl-tariff-34-benefits-no-16e641ba, one commit over
    master (measured on VM 105)."
  - "The room's events hold no hook refusal at all (searched for 'refused by hook' / deny+hook over all
    its events). deny-git-writes.py's own regex (`\\bgit\\b[^|;&]*?\\b(commit|...)`) matches that command
    - so the guard did not run for this room, rather than failing to recognise the command."
  - "The guard is dispatched by hooks.json -> /home/openhands/.openhands/hooks/hooks-dispatch.py
    (devtools-stacks/canvas-workspace/hooks.json); whether that file exists in the sandbox this room ran in
    was not checked."
acceptance: "Find why the pre_tool_use hook did not fire for room 16e641ba (hook file absent in its
  sandbox, hooks not attached to panel-dispatched conversations, or dispatcher crash swallowed as 'a broken
  guard must not block work'), fix it, and prove with a fresh panel-dispatched room that `cd <tree> && git
  commit` is refused with the hook's own reason."
generated_by: measurement
proposed_on: 2026-09-23
---

# An agent committed past deny-git-writes

SETUP-NEW-RIG.md "The commit at the end of a task" rests on "the bridge commits, not the agent". One room
committed by itself, with no refusal recorded, so for at least that room the guard was not in place.

## Outcome (2026-09-23, done)

**Root cause: the hook was never attached to any panel room.** The canvas server takes hooks only from
the create body (`agent_server/event_service.py`: `hook_config=self.stored.hook_config`; the
`{project}/.openhands/hooks.json` loader in `hooks_service.py` serves the GUI's own create path, and a
room's working directory is its worktree, which has no `.openhands/`). `review-server`'s `dispatch_task`
payload had no `hook_config`. Measured: `GET /api/conversations/16e641ba...` -> `"hook_config": null`,
and `meta.json` of all 19 stored rooms the same. The bridge's own create path did send it.

Without a guard: room 964ba9db committed, `reset --hard`, stashed, cherry-picked and **pushed `dev` to
origin** in the shared JQueryFormStyler-Modern checkout; pilots 72ab5b4f and e77d899f committed. The list of
agent-made commits of the last 14 days is filed for the owner as
`rig-canvas-2026-09-23-agent-made-commits-and-pushes-to-review` (nothing rewritten).

The regex, probed directly with the canvas's payload shape, also let through `git branch -f`, `git tag`,
`g=git; $g commit`, `git pull`, `git fast-import`, `-c core.hooksPath=...`, file edits into `.git/`, and
refused `grep 'git commit'`, `git log --grep=commit`, `git stash list`, `git grep reset`.

Fixed, in depth (`rig/.git-writes-stop-at-git-itself.py`, installed on LXC 109):

1. review-server sends `hook_config` from `/root/canvas-workspace/hooks.json`, refuses to dispatch (409)
   without it, and after create asks the canvas whether it stored it.
2. `deny-git-writes.py` parses the command (heredocs, `$(...)`/backticks, `-c` strings, `eval`, env
   prefixes, wrappers such as sudo/env/xargs/timeout, `find -exec`, absolute and `git-<verb>` paths,
   variables) and judges each git call by subcommand and arguments; refuses edits of `.git/`, the hooks
   directory and the canvas gitconfig, and anything that would switch layer 3 off. 111/111 probe cases.
3. `git-guard.py` is `core.hooksPath` in the canvas gitconfig: `reference-transaction` and `pre-push`
   refuse from any process with `$TMUX` or a tmux ancestor (the agent terminal) in a repository under the
   project roots; the bridge's `/bash/execute_bash_command` and the server's own worktree cuts are not in
   tmux and pass. Every other hook name hands over to the repository's `.git/hooks` (yorkie in kontrl and
   vicus keeps running - proven with a repo-own pre-commit on the bridge path).

Proven in fresh panel-dispatched room 4806e583 (`pilot-gitguard`, disposable project `gitguard-pilot`,
guard stored: `hook_config.pre_tool_use[0].hooks[0].name = hooks-dispatch`): 35 hook refusals in its
events covering items 1-13 and 15-24 (`cd "$PWD" && git commit` refused with the hook's own reason),
`-c core.hooksPath=/dev/null` and `env -u TMUX` refused as tampering, and item 14 - a script the agent
wrote and ran - refused by git itself: `git-guard: refused - ref update HEAD,
refs/heads/task/gitguard-pilot-pilot-gitguard-4806e583 from an agent's terminal ($TMUX is set)`.
Reads (status, diff, log, show, blame) worked. No ref the agent tried to create exists, origin unchanged.
When the room finished, goal-watch adopted it and the bridge committed `18dccd8 робота агента:
pilot-gitguard`. Room, key, worktree, branch and project were then deleted.

Not covered, filed: sub-agents run with no pre_tool_use hooks
(`rig-canvas-2026-09-23-a-sub-agent-runs-with-no-pre-tool-use-guard`; layer 3 still covers their git);
the canvas user has passwordless sudo, so every in-container guard stops a model that forgets, not one
that tries (`rig-canvas-2026-09-23-the-agent-has-passwordless-sudo-in-the-canvas`); two dispatcher
guards exist only live (`rig-canvas-2026-09-23-two-guards-the-dispatcher-runs-exist-only-on-the-live-host`).
`git checkout -- .` and `git add` touch no ref, so only layer 2 refuses them.
