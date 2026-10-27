---
name: rig-architecture
description: Map of the free-llm rig - hosts, components, data flows, where every config and record lives - and how to review its architecture. Use before any rig diagnosis or change when you do not already know which host and file own the behaviour, and when asked to analyse or redesign part of the rig.
---

# The free-llm rig: what runs where

free-llm is one person's self-hosted AI dev rig on a Proxmox box.
- The **gateway** (LiteLLM) turns many free and cheap providers into named **lanes**.
- **Rooms** are OpenHands canvas conversations, each working one task on its own git worktree.
- A **bridge** supervises every room and ends it with a **card**.
- A **panel** is the owner's primary surface. Telegram only mirrors it and is optional.

## Hosts

| host | id | address | owns |
|---|---|---|---|
| hypervisor `serv1` | - | 192.168.1.152 | Proxmox 9; `rig-update`; the backup job `rig-nightly`; NFS client of VM 105; guards `rig-vhost-nfs-guard`, `rig-mega-mount-guard` |
| gateway | LXC 104 | 192.168.1.162 | LiteLLM (`:4000`, systemd `litellm`), Postgres, `/etc/litellm/config.yaml`, callbacks `/etc/litellm/*.py`, `model-plan`, `model-reliability`, `model-guard` |
| devtools | LXC 109 | 192.168.1.232 | canvas (`agent-canvas` container), bridge (`studio-bridge` container), panel `review-server` (`:8099` http, `:8100` https), `rig-autodispatch`, serverkit-mcp `:8933`, other MCP containers |
| app host | VM 105 | 192.168.1.247 | NFS **server** of the project tree, MEGA sync, apps (kontrl, vicus in `/opt/stacks/<app>`), ServerKit, `sk-run` (runs tests and demos for rooms) |
| local model | LXC 110 | 192.168.1.112 | Ollama on `:11435` behind `ollama-floor` on `:11434` (memory floor); model granite4:tiny-h |

**Reaching them from the owner's PC:**
- Prefer the `rig-ops` MCP (`rig/mcp/`).
- Without it, use ssh from WSL: `root@192.168.1.232`, `.162`, `.247`, `.112`.
- The hypervisor is reachable **only** through the Windows OpenSSH binary, `/mnt/c/Windows/System32/OpenSSH/ssh.exe root@192.168.1.152`, or `ssh` from Git Bash.
- Never nest quoting through `wsl bash -lc 'ssh ... "..."'`. Pipe a script on stdin: `ssh host bash -s < script`.

## The project tree (the single most important fact)
- All projects live in the MEGA-synced tree. On VM 105 its path is `/opt/data/cloud/mega/Domains`, and VM 105 **exports it over NFS**.
- `serv1` mounts that export at `/mnt/pve/mega-domains`: `vers=3,soft` since 2026-09-27.
- `serv1` bind-mounts it into LXC 109 as `/mnt/mega` (mp0) and into LXC 101. Inside 109, `/workspace`, `/projects` and `/opt/data/cloud/mega/Domains` all point at it.
- Room worktrees are `<tree>/.worktrees/<cid>/<project>`.
- The owner's Windows machine syncs the same tree through MEGA at `D:\Domains`, with its **own unrelated git histories** and `core.autocrlf=true`.

Consequences, all of them bitten before:
- VM 105 slow means NFS stalls. A soft mount then returns EIO, and mmapped node modules die with SIGBUS ("Bus error (core dumped)").
- VM 105 dead with a hard mount wedges the whole hypervisor (see `nfs-hard-deadlock` in memory).
- CR-only dirt appears in main checkouts, written by Windows git and carried by MEGA.
- Anything a container writes into its cwd lands on MEGA. Core dumps were disabled by `kernel.core_pattern=|/bin/false` on serv1.

## Room lifecycle
1. **Dispatch.** `rig-autodispatch` on 109 runs every 20 min, in the mode set by the settings registry key `dispatch.mode` (off/dry/on; `/settings`, store `/var/lib/rig/settings.json`).
   - It picks the next ready task from the panel's task list.
   - The project lock: one room per project in BUSY_STATES (running, idle, paused, stuck) or in `error`.
   - The fleet cap: `MAX_ACTIVE` counts only `running` rooms.
   - There is a 45-minute gap between dispatches.
   - A person can dispatch from the panel.
   - **One branch per task** (owner rule, 2026-09-27): the branch name is chosen once, at a task's
     first dispatch, and every later room for that task - a re-dispatch, a fix round, a hand-over -
     continues that same branch in a fresh worktree instead of minting a new one. A broken worktree
     salvages its uncommitted files first; it is never a reason to branch again.
2. **Room.** The canvas creates the conversation and the worktree is cut from the project's working branch. `.freellm/branch` in the project overrides the base and target.
   - The room works through lane models.
   - A `deny-git-writes` hook stops it from writing git; the bridge commits for it.
   - It stops at `max_iterations` (300) with `MaxIterationsReached`.
3. **Ending.** Goal-watch in the bridge notices the room is done and does four things:
   - commits the tree;
   - runs the **gate** (`gate_run`: the project's suite via `sk-run run_tests`; for a library with no test script, a build or syntax check);
   - starts an independent **reviewer** room;
   - writes the **card**.
4. **Decision.** Every path to a merge is gated by `merge_allowed()`:
   - the owner in the panel (`/api/decide`), the same code path as Telegram;
   - the automatic review-to-fix loop;
   - per-project auto-merge (panel setting).
5. **Merge.** `git_finish_branch()` merges into the target:
   - it refuses when the main tree is dirty, unless the dirt is CR-only;
   - it deletes the branch, releases the project and tears down the worktree.

## Records (on 109 unless noted)

| what | where |
|---|---|
| goal record per room | `/opt/stacks/studio-bridge/data/run-snapshots/<cid>.goal.json` (test_*, review_*, branch, worktree, rounds) |
| card per room | `/opt/stacks/studio-bridge/data/run-snapshots/cards/<cid>.json` |
| decisions | `/opt/stacks/studio-bridge/data/reviews/<cid>.decision.json` and `.decision.result` |
| conversation events | `/root/.openhands-canvas/agent-canvas/conversations/<cid-no-dashes>/events/` |
| Telegram off switch | `/opt/stacks/studio-bridge/data/telegram.off` |
| panel token | `/var/lib/review-server/panel-token` (header `X-Panel-Token`; never print it) |
| panel API | `/api/dash/rooms`, `/api/dash/room` (run/stop/delete/review/continue/requeue/abandon), `/api/decide` + `/api/decide/result` (result under `result`), `/api/card`, `/api/dash/tasks`, `/api/dash/notices` |
| tasks | `<project>/docs/TASKS/*.md`, done in `docs/TASKS/done/` |
| gateway usage and guard | 104: `usage.json`, `guard.json` (contract v1, `docs/contract.md`) |

## Repositories
There are two, split on 2026-09-15; the seam is `docs/contract.md` v1.
- **Rig:** `~/Domains/free-llm-studio`, bare mirror `/srv/git/free-llm-studio.git` on the app host. This repo: canvas, bridge, panel, host scripts, the task pipeline.
- **Core:** `~/Domains/free-llm`, mirror `/srv/git/free-llm.git`. The gateway tools, `install.sh` for a fresh gateway, publishable.
  - The rig carries the core as a dependency: `core/` is a read-only copy of it pinned to one commit (`core.pin`, written by `rig/core-pin`), and the rig has no other copy of a gateway file (design `docs/research/2026-10-18-core-as-a-dependency-design.md`, step 2). A gateway change is made in `free-llm` and arrives by re-pinning (`docs/OPERATOR.md`, "Changing a gateway file"). `devtools-stacks/litellm/` keeps only the rig's own: live records, `rig-*` tools, `hooks.env`, the drop-ins.

**The local rig checkout is dozens of commits behind origin and carries mode-only noise.** So:
- read and compare against `origin/main` (`git show origin/main:<path>`);
- commit through a temporary worktree on `origin/main`;
- never trust the working files as current.

## Source → live map
In the rig repo, `devtools-stacks/` mirrors what is deployed:
- `devtools-stacks/rig-core/rigcore/` → 109 `/usr/local/lib/free-llm/rigcore` (a relative symlink to
  `.rigcore-releases/<sha12>/rigcore`, release built by `devtools-stacks/rig-core/install`). The
  `studio-bridge` container bind-mounts `/usr/local/lib/free-llm` read-only and sets
  `PYTHONPATH=/usr/local/lib/free-llm`, so `bridge.py`, `goal-watch.py` (in the container) and every
  host script that already does `sys.path.insert(0, "/usr/local/lib/free-llm")` all import the same
  package. This is the package the orchestrator split (`docs/research/2026-09-29-rig-core-module-
  design.md`) moves `bridge.py`/`review-server` code into, module by module; never hand-edit a module
  on 109 - only `install` writes there.
- `devtools-stacks/studio-bridge/bridge.py` → 109 `/opt/stacks/studio-bridge/bridge.py`. It is a **single-file bind mount**: write in place, never replace the inode.
- `devtools-stacks/studio-bridge/goal-watch.py` → 109 `/opt/stacks/studio-bridge/data/tools/goal-watch.py`
  (run every 5 minutes as `docker exec studio-bridge python3 -u /data/tools/goal-watch.py`; loads
  `/app/bridge.py` by path with `SourceFileLoader`, unregistered in `sys.modules`).
- `devtools-stacks/host-scripts/*` → 109 `/usr/local/bin/*` (review-server, rig-autodispatch, ...) or serv1.
- `core/litellm/*`, `core/lib/*`, `core/systemd/*` (the pinned core) and `devtools-stacks/litellm/*` (the rig's own: `rig-*` tools, `hooks.env`, live records) → 104 (`/usr/local/bin/model-*`, `/etc/litellm/*.py`, `config.yaml`, which is **generated by `model-plan --apply --write`**, so do not hand-edit it). `rig-ship` maps a `core/` path onto the targets of the old `devtools-stacks/` path it replaced (`CORE_TO_OLD`).
- `devtools-stacks/local-model/*` → 110.
- `rig/.<slug>.py` → idempotent patch scripts that produced the live state.

`rig-ops deploy_parity` compares the two sides.

## Reviewing the architecture
When asked to analyse or redesign a part of the rig:
1. **Measure first.** Read live records, logs and counts (rooms, events, dmesg, journal), not only code. Earlier readings of controllers described flows that were dead in the browser.
2. **Name the seam.** For every behaviour, name which host, process and file owns it, and who reads its output. Most failures here were two components disagreeing about a state: a room `error` that holds a project lock, an `error` reviewer read as "still speaking", a task merged but still open.
3. **Check the shared-tree consequences above.** Every new writer on NFS or MEGA is a new failure path.
4. **Prefer a measured, reversible lever** over a redesign. Write the finding as a task: `docs/TASKS/proposed/`, the format described in the `rig-change` skill.

## Shadow modes

What runs in shadow now (settings with a `shadow` option, policy `*_shadow` keys, manual compare tools such as `identity-shadow`), since when, how to read
it and when it is decided: `docs/OPERATOR.md` section 8, the register. Read it before switching any mode; a new shadow adds its row there
(`tests/test_shadow_register_2026_10_27.py` refuses a shadow setting without one).
