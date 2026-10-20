# The hooks that see a write into a project's main tree record who wrote it

## Why
`rigcore.merge.dirt` now attributes every uncommitted file in a project's main tree and clears what a room or tool left (saved as a patch first). Its strongest evidence today is the file's bytes equalling a room's branch or worktree file, plus the ledger `dirt-writes.json` that `dirt.record_write(project, path, kind, cid, task, note)` fills. Nothing calls `record_write` yet, so a room's leftover that differs from its branch, and any person's edit, both read as "unknown" and wait.

## Acceptance
- `deny-shared-checkout-writes.py` / `deny-canonical-tree-writes.py` (a refused write) and `shared-checkout-write-watch` (a write that got through) call `record_write` with kind `room`, the room cid and task.
- A rig tool that writes into a main tree (project-map regeneration, merge salvage) records kind `tool`.
- The panel's "I edited this" action, if one exists, records kind `person`.
- Measured: merges refused for uncommitted changes, by writer, before and after.

## Closed 2026-10-11

Done by 818ae096 (archive: «feat: the merge knows who wrote a file in a main tree - canvas hook…»): the canvas hook record-dirt.py (canvas-workspace/hooks.json line 24, provisioned by oh-provision) records a room's write into a main tree; rig tools record kind tool (rigcore/split.py:447, merge/finish.py:691, merge/conflicts.py:672); the person action is host-scripts/rig-dirt (installed on 109 since 2026-10-11 00:20). The 'merges refused by writer, before and after' count was not separately measured.
