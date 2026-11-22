"""`rigcore.common.taskbranch` - which unmerged branch of a task a NEW room for it carries on from.

A room opened for a task that already has work on a branch of its own (an earlier room's, unmerged, commits ahead of the base) must not start from the bare
base: that redoes the work on a fresh branch and the first room's commits are never merged (2026-11-21, one stage of one task: four rooms, four branches, the same
spec four times). `cooloff` says a new room "continues the branch"; this is where that is decided. A branch cannot be checked out in two worktrees, so the new
room gets its own branch, cut from the head of the one it continues (`git.worktree_rebase_to_local(start=...)`); a handover heir, which continues its
predecessor's own branch by name, is `handover` and not this.
"""
import rigcore.common.config as _config
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked


def continuation(rooms, own_cid, ahead_of):
    """`(branch, cid)` of the newest of the task's `rooms` (goal records, oldest first, `_cid` on each) that has a branch, is not merged and holds commits over the
    base (`ahead_of(branch)`: the count, -1 or None when the branch is gone or unknown); `("", "")` when none does. The room itself (`own_cid`) is never its own."""
    for room in reversed(rooms or []):
        cid, branch = str(room.get("_cid") or ""), str(room.get("branch") or "")
        if not branch or cid == str(own_cid or "") or _mergetruth.is_merged(room):
            continue
        ahead = ahead_of(branch)
        if ahead is not None and ahead > 0:
            return branch, cid
    return "", ""


def for_new_room(project, task, own_cid, ahead_of):
    """`continuation` over the task's rooms in the goal records; `("", "")` for no task or records that cannot be read (a fresh branch is the safe default)."""
    if not (project and task):
        return "", ""
    try:
        return continuation(_parked.task_rooms(_parked.load_rows(_config.SNAP_DIR), project, task), own_cid, ahead_of)
    except Exception:                                                # noqa: BLE001
        return "", ""


__all__ = ["continuation", "for_new_room"]
