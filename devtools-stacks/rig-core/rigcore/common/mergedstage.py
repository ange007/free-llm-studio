"""`rigcore.common.mergedstage` - a task whose earlier attempt already merged gets no second room.

2026-11-08: two stages merged twice in two days (rooms c94ddfa8 and 7fdc242c; the a11y s9 stage took three rooms): a second room redid work the base
already had. `hold` is the one reading of it: a merged room of the task (`mergetruth.is_merged`, the merge record's time kept in `merge_records`) or the
task file already in `done/` holds the task, unless the owner re-opened it after the merge (the file moved back from `done/`, or written anew: the
file's last commit is newer than the merge). Pure rules; the caller reads the files and git.
"""
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked
import rigcore.common.taskfile as _taskfile


def merged_attempt(rows, project, task):
    """`(row, merged_at)` of the newest merged room of `task` (a reviewer's room is no attempt), or `(None, 0.0)`. `merged_at`: the merge ledger line's
    time, else the room's `merged_at`, else its creation (the merge came after it)."""
    best, best_at = None, 0.0
    for row in _parked.task_rooms(rows, project, task):
        if not _mergetruth.is_merged(row):
            continue
        stamps = [float(r.get("at") or 0) for r in row.get("merge_records") or [] if isinstance(r, dict)]
        at = max(stamps or [float(row.get("merged_at") or 0) or _parked._parks_epoch(row.get("created")) or 0.0])
        if best is None or at >= best_at:
            best, best_at = row, at
    return best, best_at


def merged_stage_hold_of(rows, project, task, place, reopened_at):
    """The one line that holds `task`, or "" when nothing does. `place`: `taskfile.task_place` of the task's files; `reopened_at`: a function giving the
    epoch the open file was last committed (0 when unreadable), asked only when a merge is on record."""
    merged, merged_at = merged_attempt(rows, project, task)
    if place in (_taskfile.DONE, _taskfile.BOTH):
        who = "room %s " % str(merged.get("_cid") or merged.get("cid") or "?")[:8] if merged else "a room "
        return "%salready merged this task into the base (its file is in done/): it gets no second room - move the file back to open to re-open it" % who
    if not merged or float(reopened_at() or 0) > merged_at:
        return ""
    return ("room %s already merged this task into the base (branch %s): it gets no second room - edit the file or move it back to open to re-open it"
            % (str(merged.get("_cid") or merged.get("cid") or "?")[:8], merged.get("branch") or "?"))
