"""Rooms that asked to be served early ("due"), and the per-room debounce of the asking.

The bridge used to answer a room's event (`wake_watcher`, `kick_watchdog`) by starting its own `goal-watch.py` for that
room: 525 of them in 24 h, up to ~40 overlapping at ~77 MB each in a 1 GiB container, counted by nothing (not by
GOAL_WATCH_JOBS, not by goal-watch-quiesce). Now a wake only touches `<due_dir()>/<room>`; `goal-watch.py --list` names
those rooms as due and goal-watch-run serves them first in its next refill (the timer fires every 30 s), as one of its
counted jobs. The room's job removes its file when it starts, so an event during the run marks it again.
"""
import os
import re
import time

import rigcore.common.filestore as _fs

_DEBOUNCE_KEEP_S = 3600


def due_dir():
    return os.environ.get("GOAL_WATCH_DUE_DIR", "/data/goal-watch-due")


def _name(room):
    return re.sub(r"[^A-Za-z0-9_.-]", "", str(room or ""))[:64]


def mark_due(room):
    """Say that `room` (an id, or its first eight characters) wants an early pass. True when it was written."""
    name = _name(room)
    if not name or name == "pass":                    # the work no room owns is started by every tick anyway
        return False
    try:
        os.makedirs(due_dir(), exist_ok=True)
        path = os.path.join(due_dir(), name)
        _fs.atomic_write(path, "")          # a fresh mtime each time
        return True
    except OSError:
        return False


def due_names():
    """The names marked due, the oldest mark first."""
    try:
        rows = [(os.path.getmtime(os.path.join(due_dir(), n)), n) for n in os.listdir(due_dir())]
    except OSError:
        return []
    return [n for _t, n in sorted(rows)]


def due_covers(name, cid):
    """Whether a due `name` (whole id or its first characters) is the room `cid`."""
    return bool(name) and (cid == name or cid.startswith(name))


def clear_due(cid):
    """Remove every mark that names the room `cid`."""
    for n in due_names():
        if due_covers(n, str(cid)):
            try:
                os.remove(os.path.join(due_dir(), n))
            except OSError:
                pass


def wake_too_soon(seen, room, window):
    """Per-room debounce: True when `room` was let through less than `window` seconds ago (`seen` is the caller's
    dict, `room` its key); otherwise stamps it and returns False. A wake of one room never swallows another's."""
    now = time.time()
    key = _name(room) or "pass"
    if now - seen.get(key, 0.0) < window:
        return True
    for k in [k for k, t in seen.items() if now - t > max(window, _DEBOUNCE_KEEP_S)]:
        del seen[k]
    seen[key] = now
    return False
