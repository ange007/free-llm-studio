---
name: free-llm-rig-ops
description: Use when offloading to free-llm rig or shipping rig.
---

# Free-LLM Rig Operations

## Access

The rig has a panel API and an MCP server. Use whichever is available:

- **MCP `rig_ops` tools** (preferred): `task_propose`, `task_queue`, `task_dispatch`, `room_wait`, `room_result`, `room_download`, `room_message`, `temporary_project_create`, `task_upload`
- **Panel HTTP API**: `http://<panel-host>:8099/api/dash/*` with `X-Panel-Token` header for writes
- **SSH**: direct access to the panel host and gateway host for process/service inspection

When MCP is unavailable, use the panel HTTP API directly. The panel token is at
`/var/lib/review-server/panel-token` on the panel host.

## Task offloading workflow

### When to offload

Long, well-scoped implementation that can continue independently. Not vague, high-risk,
credential-bearing, or personally sensitive work.

### Capacity check first

Check live capacity and room status before dispatch. Prefer an existing ready slot.
If full, list the project, task, and status of work occupying slots and ask the user
which task, if any, to pause. Never pause without explicit user choice.

### Registered project path

1. `task_propose` — submit the task to the project's task queue.
2. `task_queue` — move it through the readiness gate (runs checks, not owner override).
3. `task_dispatch` — start the task on an available slot (normal admission gates).
4. `room_wait` — bounded polling (max 240s, min 5s interval). Returns completion,
   owner-attention, or timeout. Not a push trigger.
5. `room_result` — outcome, last agent message, and changed-file list.
6. `room_download` — checksum-verified files, messages, and git history.
7. `room_message` — send corrections to a running room.

### Unregistered project path (no existing repo)

1. `temporary_project_create(name_hint)` — creates an isolated `agent-*` git project.
   Preview + create via the panel's two-step `new-project` action.
2. `task_upload(project, files)` — transfer selected local files into the temporary
   project before proposing the task. Verify returned checksums.
   - Uploads go into `inputs/` subdirectory.
   - Cannot upload to `docs/TASKS/*` or `.rig/*` — those use their own APIs.
   - No automatic transfer of local dirty files; ordinary projects use their Git workflow.
3. Same task flow as registered projects (propose → queue → dispatch → wait → retrieve).
4. Temporary projects are archived and auto-removed after 45 min (configurable 30–60)
   once all associated rooms end. Resumption resets the countdown. Failed preservation
   prevents deletion. Saved results remain retrievable for 30 days (configurable).
   Other projects are NOT automatically removed.

### Key constraints

- `task_dispatch` asks for a slot for a specific task; it does NOT alter project-wide priority.
- The `priority` field on a task is a label only — it does not change dispatch order.
- Keep the rig's normal reviewer and admission checks enabled.
- After completion, inspect the returned diff and checks, and bring only intended files
  into the current project. Do not merge/deploy/publish without authorization.

## rig-ship deployment

### Prerequisites

- Run inside the environment where the rig checkout lives.
- Must run from a worktree outside any sync-managed directory.
  Use `git worktree add --detach <tmpdir>/<name> <sha>`.

### Procedure

1. Ensure the commit is on top of `installed` (rebase if needed).
   `rig-ship` refuses if `installed` is not an ancestor of the target commit.
2. Dry-run first: `python3 rig/rig-ship <sha> --from <base> --dry-run --yes`
3. Ship: `python3 rig/rig-ship <sha> --from <base> --yes`
4. Verify: panel HTTP 200, gateway alive, no new tracebacks in logs.
   After ANY failed or interrupted run, verify the worktree branch SHA and
   `git status` before retrying.

### Key pitfalls

- A partially-applied ship on the live server blocks new ships. Resolve first.
- Live-owned state files with uncommitted changes block the installer. Back up and
  restore to committed version before shipping.
- `rig-ship` must run from an environment with Docker and the expected checkout paths.
- The `installed` branch is updated automatically by rig-ship (record step).
  Do NOT manually move it.

## Room result retrieval pitfalls

- `room_result` returns the outcome, last agent message, and changed-file list.
- `room_download` returns checksum-verified files + git history. Verify SHA256.
- Git repos without an initial commit break archival — ensure the project has at
  least one commit before dispatching.
- MCP responses can be truncated for large JSON. For large archives, download in
  chunks or use the file directly.
- The rig's reviewer may remove files that violate project conventions.
  Check the actual changed-file list, not just the outcome text.

## Cleanup lifecycle

- Completed rooms on the base branch: cleaned after 1 hour.
- Stale attempts / unneeded reviewers: cleaned after 24 hours of inactivity.
- Sweep runs hourly.
- Before deletion, uncommitted work is backed up; backups retained 30 days;
  git branches are preserved.
- Temporary `agent-*` projects: auto-removed 45 min (configurable 30-60) after
  all associated rooms end. Resumption resets countdown. Failed preservation
  prevents deletion.
