---
id: rig-canvas-2026-09-29-a-room-can-write-into-the-live-project-tree
project: free-llm
source: owner
severity: major
evidence:
  - "Room 00bb4905 ran `cd /workspace/vicus && composer install --no-dev` at 2026-09-28T20:44:51Z -
    in the canonical checkout (`/workspace/vicus`, what `vicus-app-1` serves `/app` from), not its own
    worktree (`/workspace/.worktrees/00bb4905.../vicus`), rewriting the live `vendor/` and
    crash-looping `vicus-queue`."
  - "The panel's own notices already reported the same failure mode for two other rooms: 'A room
    wrote into a SHARED checkout' for 3fb8ede1 and 40b95573."
  - "`deny-shared-checkout-writes.py` (rig-canvas-2026-09-21) already refuses a write whose own path
    names the shared checkout - but `composer install`, `npm install`, `rm -rf vendor` and a plain
    `ls` all name no path at all once a room has already `cd`'d there, so the `cd` itself is what
    needed refusing, and nothing did."
  - "`deny-npm-install.py` (rig-autodispatch-2026-09-27) already refuses npm/yarn/pnpm install verbs,
    but only for a project marked parallel-safe writing into a *shared* `node_modules` - a different,
    narrower, already-measured problem; composer was not covered at all, and an ordinary (not
    parallel-safe) project's room could still run any of these in the canonical tree."
acceptance: "a room with its own worktree cannot `cd` (or `pushd`) into the canonical checkout of any
  project or another room's worktree from its terminal tool, and cannot run
  composer install/update/require or npm/yarn/pnpm install/ci/add anywhere (its own worktree included -
  dependencies go through `sk-run install`); the refusal names the room's own worktree and `sk-run`;
  rig-side calls (the bridge's own `execute_bash_command`) are unaffected, because pre_tool_use hooks
  only ever see an agent's own tool calls in the first place; proven with the hook's own test harness
  against the exact measured command."
generated_by: rig-change (Claude Opus 5.5)
proposed_on: 2026-09-29
---

# A room can write into the live project tree

## What changed

`devtools-stacks/canvas-workspace/deny-canonical-tree-writes.py`, a new `pre_tool_use` guard,
registered in `hooks-dispatch.py`'s own `ORDER` (right after `deny-shared-checkout-writes`, the guard
it is modelled on and works beside) and provisioned by `oh-provision` the same way every other guard
in that directory is.

For a room whose `working_dir` shows it has a worktree of its own (an ordinary conversation on the
shared checkout is untouched, same carve-out the sibling guard already makes):

1. **A `cd`/`pushd` into the canonical checkout of any project, or into another room's worktree, is
   refused** - even when nothing else in the command names a path. This is the actual gap: the
   existing write-target guard only ever looks at a command's own destination arguments, and
   `composer install` (or `npm install`, or a bare `ls`) names none once the room has already changed
   into the wrong directory.
2. **`composer install`/`update`/`require` and `npm`/`yarn`/`pnpm install`/`ci`/`add` are refused
   anywhere** - a room's own worktree included. Dependencies are installed by the rig (`sk-run
   install`), never by a room, in any of its own trees too - a room that can run an install once can
   run it in the canonical tree by mistake the same way 00bb4905 did. This does not replace
   `deny-npm-install.py`'s own, narrower parallel-safe rule; both guards run, either can refuse.

Also fixed, found while wiring the new guard in: `oh-provision`'s own install list for the hooks
directory was missing `deny-npm-install.py` and `obs-cap-guard.py` - both already in
`hooks-dispatch.py`'s `ORDER`, neither one provisioned onto a fresh rig, the identical gap
`deny-db-reset.py`/`skill-on-tool.py` had until 2026-09-23 (their own comment in that file says so).
A new regression test (`tests/test_hooks_dispatch_order_is_provisioned.py`) asserts the two lists stay
in sync, so this class of gap fails a test instead of waiting to be found live again.

## Why rig-side calls are unaffected

`pre_tool_use` hooks are the canvas SDK's own wrapper around an *agent's* tool call inside its
conversation loop. The bridge's own `execute_bash_command` calls
(`oh_post("/bash/execute_bash_command", ...)` in `bridge.py`) go straight to the canvas sandbox's HTTP
API - a different door, never through the SDK's tool-execution path a hook can see at all. Confirmed
by grep across `bridge.py`: every `execute_bash_command` call there is a direct `oh_post`, never a
`tool_name`-shaped event `deny-canonical-tree-writes.py`'s own `main()` would even be handed. This is
the same reason no existing guard (`deny-git-writes.py` included) special-cases the bridge's own
commits.

## Out of scope

- Changing the canvas mounts (`/workspace`, `/projects`, `/opt/data/cloud/mega/Domains` all pointing
  at the same tree) - the rig itself runs git in `/workspace/<project>` through the same canvas, and
  removing the mount would break that.
- A broader "no shell access to the canonical tree at all" rule - reading the canonical tree (to
  compare a branch against master, for one) is ordinary and stays free; only `cd` into it and the
  named install verbs are refused.

## Proof

`tests/test_deny_canonical_tree_writes_hook.py` (12 cases: the exact measured `cd .../vicus &&
composer install` shape; a bare `cd` with no install verb at all, proving the `cd`-detection is doing
real work and not just riding on the install-anywhere check; own-worktree cd/install allowed;
another room's worktree refused; another project's checkout refused; the `docs/TASKS` cross-project
exception preserved; non-shell tools and worktree-less rooms untouched) plus
`tests/test_hooks_dispatch_order_is_provisioned.py` (the provisioning-gap regression, shown failing
against the pre-fix `oh-provision` - confirmed missing `deny-canonical-tree-writes`, `deny-npm-install`
and `obs-cap-guard` there before this change). All run locally; the full tier-1 suite runs on Linux
(109) once, at the end of this session, alongside every other item done in it.

**Live proof (not a real room, per the acceptance's own instruction - the actual live dispatcher
instead):** deployed to 109 (`deny-canonical-tree-writes.py` at
`/root/.openhands-canvas/hooks/`, `hooks-dispatch.py`'s `ORDER` patched in place, both confirmed
readable inside the running `agent-canvas` container through its own directory bind mount - no
restart, per the rule never to restart it while a room runs) and fed the exact measured 00bb4905
payload through the real `hooks-dispatch.py`, live, inside the container:
`{"tool_name": "execute_bash", "working_dir": ".../00bb4905.../vicus", "tool_input": {"command": "cd
/workspace/vicus && composer install --no-dev"}}` -> `{"decision": "deny", ...}`, exit 2. A bare `cd
/workspace/vicus && ls -la` (no install verb at all) was refused the same way, proving the `cd`-
detection itself, not just the install-anywhere check riding along; an ordinary command
(`php artisan test`) in the room's own worktree passed through untouched (exit 0).
