---
id: rig-audit-2026-10-04-the-audit-deletes-a-finished-room-before-the-bridge-commits-its-work
project: free-llm
source: measurement
severity: important
evidence:
  - "Room b30238ab (vicus-prod-47-s1, parent+sub-agent run, finished 05:13:49 UTC, outcome `done`) was deleted by
    room-outcome-audit at 05:21:04 UTC: 'failure recorded: b30238ab no-commits -> gave-up-early'. Its tree held 29 changed
    lines (config/billing.php, the contract test, the task file) that no one had committed - the agent may not
    commit and the bridge's ending pass had not reached the room in 7 minutes. The same pass tried to dispatch the task
    again (05:20:54, refused only because another room held vicus)."
  - "Same shape earlier on the same task: room 15dc6fc6 (finished 00:49 UTC, outcome done, 31 calls) was classed
    `room-failures: gave-up-early`, so the next dispatch was told 'the earlier attempt ended badly' and started from a
    different base."
  - "Bridge latency for the ending pass on panel-dispatched rooms measured 2026-10-04: 23 min (f66ec078), never
    (4c985b71 - settled as empty, see rig-bridge-2026-10-04-a-finished-room-with-uncommitted-work-is-settled-as-empty),
    >7 min and deleted (b30238ab). The audit's clock is shorter than the bridge's."
  - "It is systemic, not a one-off: `room-failures.jsonl` holds a `no-commits` record for 7 of the rooms on the
    small-model experiment's stages on 2026-10-04 (15dc6fc6, f66ec078, 4c985b71, 44295d42, a8aba80b, 7d1ab530,
    b30238ab), several of them rooms that had finished with a green test and `outcome: done`. Each record
    makes the next dispatch of the task treat the earlier attempt as one that 'ended badly' and pick a
    `refs/rig/best` checkpoint as the new base - which silently broke `from_scratch` fresh bases for an experiment
    (room a600d2e7 started on top of another room's finished work)."
  - "Work was recoverable only because the worktree outlived the room; calling the bridge's own `git_commit_task` and
    `check_gate_run` on it produced a commit and `check_state: green`."
acceptance: "room-outcome-audit does not class a finished room as `no-commits` / `gave-up-early`, and never deletes it,
  while its tree is dirty; it asks `tree_dirty` (or runs the bridge's commit step) first. A test: finished room, outcome
  done, dirty tree, branch at base -> no failure record, no delete, no re-dispatch."
generated_by: owner
proposed_on: 2026-10-04
---

# The audit calls a finished room "empty" while its work is still uncommitted

See evidence; found while running `docs/research/2026-10-05-small-models-on-concrete-stages.md`.

## Done 2026-10-12

Closed in code and tests (`tests/test_no_lost_room_work.py`). Other deleters were already safe: the superseded and
task-done sweeps skip a room whose tree is dirty, `rig-worktree-gc` keeps a dirty tree, `drop_empty_branch` refuses
one, and the dispatch hygiene `room_left_nothing` asks the worktree. What was left:

- `room-failures` `run_pass` does not record (or mark seen) a finished room whose work is pending
  (`rigcore.records.work_pending`, 2 h grace so a room the bridge never reaches is still recorded), so no
  `no-commits` / `gave-up-early` record and no wrong base for the next dispatch; `fingerprint` moves when the
  bridge's record lands.
- `room-outcome-audit` does not delete or re-dispatch an empty-branch finished room until the goal record says
  `clean` or `committed` (no grace).
- The bridge side is the same single commit path: `goal-watch.commit_left_work` -> `git_commit_task`, now recording
  `left_work_state` / `left_work_at`.
