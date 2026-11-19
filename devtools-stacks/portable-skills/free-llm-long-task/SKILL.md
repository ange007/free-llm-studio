---
name: free-llm-long-task
description: Delegate long, concrete coding or file tasks to free-llm server rooms; receive summaries and actual files, send corrections, and verify results while overlapping independent work.
---

# Free-LLM long tasks

Use for bounded work with a clear outcome, owned files and acceptance checks that a room can execute independently. Compare dispatch/context/verification overhead with doing it here. Keep ambiguous decisions and high-risk work with the supervising agent. Send minimal context; the gateway can use external model providers. Exclude secrets and confidential material.

Discover the installed rig_ops tool schemas before starting. The required tools may be newer than the connected server: if missing, report that and use only verified existing APIs. Never claim a dispatch, download or notification happened without its actual response.

## Prepare and launch

Write a compact brief: goal, input project and base revision, owned files, exclusions, acceptance criteria, check commands and deliverables. Ensure remote inputs match the intended local version; local uncommitted files are not automatically transferred.

For an existing project, read its rules and task-writing skill and use its normal Git workflow to supply changes. For a task with no project or selected uncommitted local inputs, call temporary_project_create(name_hint); this makes a uniquely named agent-* git project through the panel's create door. It is explicitly marked temporary, unlike an ordinary project that merely shares the prefix.

Before proposing/starting its task, use task_upload(project, files=[{source: absolute_local_path, path: relative_project_path}]). Source paths belong to the MCP host (usually WSL), so map Windows paths first. Upload only explicitly selected, non-sensitive regular files. Limit: 100 files/16 MiB per call, possibly lower by server policy; larger inputs need a verified Git transfer path. Upload verifies SHA-256 and commits an input baseline. It refuses overwrites, unsafe paths, dirty projects and any associated room history. Preserve returned commit/checksums and refer to uploaded paths in the task brief. Never put file bytes/base64 into the prompt or assume local dirty files reached the server.

Use task_propose(project, fields, dry_run=True), repair readiness findings, then task_propose(project, fields). Move the proposal through task_queue(project, task), which preserves the readiness gate. A refusal must be fixed, not bypassed. The rig automatically checks for recently completed tasks with the same title and suggests using the cached result instead of re-running. Model selection is automatic and language-agnostic: the rig chooses a lighter profile (dev) for minor tasks with <=1h estimate and <=3 files, and full profile for major/critical tasks or those with >4h estimate or >10 files. No keyword matching — based on task metadata (severity, estimate, file count).

Parallel dispatch: when multiple independent tasks are ready (different files, no dependencies) and the project is marked parallel-safe with enough free slots, dispatch them together via multiple task_dispatch calls. Wait for all with room_wait. Do not parallelize tasks that touch the same files.

Auto-verification: after room_result, run the task check command locally against the downloaded files. Compare the result with the acceptance criteria. Report pass/fail and any discrepancies. If the check fails, use room_message to send the failure to the room for correction.

Immediately before each dispatch, read now()/rooms(): current capacity, actual room/lane occupancy and health. The dispatcher's active/max counts do not necessarily count every manually opened room, so the server admission gate is authoritative. If full, automatically pause the lowest-priority room to free a slot: prefer rooms that are idle or stuck, then by task severity (minor before major before critical), then by room age (oldest first). Pause via the MCP project_hold tool (with pause_rooms=True) or task_hold tool. Immediately notify the user which room was paused and why. Do not pause a room that is actively producing output or is in its final review round. When pausing, upgrade the paused task priority to P1 (highest) so it is resumed first. When pausing, upgrade the paused task priority to P1 (highest) so it is resumed first. When the dispatched task finishes, automatically resume paused rooms in priority order (P1 first, then P2, etc.) via project_release or task_release before reporting results. The rig also auto-resumes paused rooms within 60 seconds of hold expiry (30-minute default for auto-pause) as a safety net. CRITICAL: the 30-minute hold is short to limit damage if the agent forgets; always resume before reporting. Parallel tasks require free slots, isolated worktrees and disjoint file ownership.

Call task_dispatch(project, task) for an immediate start through normal gates. This selects the requested task ahead of automatic queue selection; it does not change project-wide priority, preempt rooms, or make the task priority label affect queue order. Keep normal reviewer and admission checks enabled. Record the full returned room ID, project, task, branch and acceptance criteria. If result_tracking_error is returned, report it and capture the result explicitly rather than assuming automatic preservation.

## Wait and steer

Use room_wait(room_id) for bounded polling (default 20-second interval, up to 240 seconds per call). It is not a push notification. Continue independent work between waits; a timeout means the task is still pending, not failed. Handle input requests or blocked states explicitly.

Use room_message(room_id, message) to correct the existing room. It uses normal resume/admission checks and requests execution with the message. accepted confirms API acceptance only. After an ambiguous transport failure, inspect the room before retrying so the correction is not duplicated.

## Receive and verify

Call room_result(full_room_id) for the outcome, last agent message, branch/commit and committed/uncommitted changes. Call room_download(full_room_id, directory) to save the actual SHA-256 verified tar.gz on the MCP client host (usually WSL); map that returned path to the foreground agent's filesystem as needed. The archive contains room.json with messages/diffs, source trees (including untracked work) and git bundles. Download does not extract or execute files.

Inspect the archive and intended diff before applying changes. Extract only into a fresh directory after checking member paths and links cannot escape it. Preserve unrelated local edits. Run the project-approved checks and distinguish room-reported checks from checks actually executed by this agent. Use the recorded git branch/commit for existing projects when available. A done status alone is not proof of success.

Report the returned files/commit, outcome, actual checks and gaps. Merge, publish or deploy only within the user's authorization.

## Automatic retention

Rig captures tracked room results before normal room deletion. For explicitly temporary projects, all associated task/reviewer rooms must have ended. Cleanup waits 45 minutes by default (rooms.agent_project_cleanup_minutes, range 30-60), then takes a fresh snapshot, deletes rooms through the panel and removes the temporary source/worktrees. An active/resumed room resets the countdown. Failed capture, ownership mismatch, unknown worktree or failed removal keeps the project and reports the reason. The prefix alone never permits deletion.

Saved results live outside the deleted project and remain retrievable by full room ID. Once the room is gone they expire after rooms.backup_keep_days (default 30 days). Retrieve needed outputs promptly; do not rely on temporary source directories remaining. Do not manually delete other projects or room data.
