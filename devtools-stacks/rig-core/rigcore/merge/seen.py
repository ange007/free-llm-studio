"""`rigcore.merge.seen` - write what git says about a room's merge onto its goal record.

The merge step sets `merged` when it merges. A merge a person, an operator integration branch or a cherry-pick made sets nothing,
so a room whose work is in the base reads as open to every reader of the flag (panel rows, the dispatcher, goal-watch, the model
statistics). `note_git_merge` asks git (`rigcore.git.room_merged_check`: `common.mergetruth`, kept per head) and writes the answer
beside the flag: `merged_git: true` and `merged_via: "git:<route>"`, mirrored to the conversation's tags as `mergedgit` and
`mergedvia`. `mergetruth.is_merged` / `tags_merged` read both. The merge step's own `merged` stays the fast path and is never
overwritten here.

A "no" is remembered on the record (`merged_git_key`, `merged_git_at`) so a process started every few minutes asks once per
`CHECK_EVERY_S` per set of heads instead of every time.
"""
import os
import time

import rigcore.common.mergetruth as _truth
from rigcore import git as _git
from rigcore import records as _records

CHECK_EVERY_S = 1800


def check_key(row):
    """What the answer depends on: the branch and every head the record measured."""
    return "|".join([str((row or {}).get("branch") or "")] + _truth.row_heads(row))


def ask(cid, row, root=""):
    """`(merged, how)` from git for a room that is not flagged merged yet and has a branch or a measured head to look for; else
    `(None, "unknown")`. No write. `root`: the projects root on this host (a local bash in `root/<project>`), else the canvas shell. Callers
    that count rooms (the model statistics) use this; the one that keeps the record is `note_git_merge`."""
    if not row or _truth.is_merged(row) or row.get("review_of") or not (row.get("branch") or _truth.row_heads(row)):
        return None, "unknown"
    project = (_records.row_projects(row) or [""])[0]
    return _git.room_merged_check(project, row, cid, os.path.join(root, project) if root and project else "")


def note_git_merge(cid, row, root="", now=None):
    """Ask git whether the work of room `cid` (goal record `row`) is in its project's base and write the answer. Returns the route
    (`branch`, `head`, `same`, `task`) when the room was found merged and not yet flagged, else "". `row` is updated in place.
    `root` is the projects root on this host; without it the canvas shell is used. Never raises, never un-merges."""
    try:
        if not row or _truth.is_merged(row):
            return ""
        now = time.time() if now is None else now
        key = check_key(row)
        if row.get("merged_git_key") == key and now - float(row.get("merged_git_at") or 0) < CHECK_EVERY_S:
            return ""
        merged, how = ask(cid, row, root)
        if merged is None:
            return ""                                           # unknown is not an answer: asked again next time
        fields = {"merged_git_key": key, "merged_git_at": now}
        if merged:
            fields.update(merged_git=True, merged_via="git:" + how)
        # a "yes" goes through the full write (tags too, the panel reads them); a "no" only keeps the check's own memory
        written = _records.update_goal(cid, lambda fresh: fresh.update(fields), light=not merged)
        if written is None:
            return ""
        row.update(fields)
        return how if merged else ""
    except Exception:                                           # noqa: BLE001 - a look at git must not stop the caller's pass
        return ""


__all__ = ["CHECK_EVERY_S", "ask", "check_key", "note_git_merge"]
