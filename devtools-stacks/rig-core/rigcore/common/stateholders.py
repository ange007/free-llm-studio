"""`rigcore.common.stateholders` - which room speaks for each open task, as the one state model last built it (`rigcore.state`, the `rig-state`
unit's `state.json`). The pages' pickers (`panel.taskrows.current_attempts`, `panel.states.task_room`) take a task's room from here while the
snapshot is fresh, so a card, a task row and the decide door name the model's holder (`state.roles.pick_holder`: branch tips, superseded and
moved-on attempts out, `attemptrank`); their own fold stands in only when the model has not built lately. Read only; level 0 so the panel may.
"""
import os
import time

import rigcore.common.filestore as _fs

STATE_DIR_DEFAULT = "/var/lib/rig-state"
SNAPSHOT = "state.json"
FRESH_S = 120.0                    # older than this (the unit builds every 20 s): the model is not running, the pages pick for themselves
_CACHE = {}


def state_dir():
    """The unit's folder: `RIG_STATE_DIR`, else the unit's StateDirectory."""
    return os.environ.get("RIG_STATE_DIR") or STATE_DIR_DEFAULT


def holders(folder=None, now=None):
    """`{(project, task): cid}` of every open task of a fresh, fully read snapshot (`""`: the model names no room), or None when there is no fresh
    one. Read once per file version."""
    path = os.path.join(folder or state_dir(), SNAPSHOT)
    try:
        stat = os.stat(path)
    except OSError:
        return None
    key = (path, stat.st_mtime_ns, stat.st_size)
    if _CACHE.get("key") != key:
        snap = _fs.read_json(path, None, dict)
        tasks = (snap or {}).get("tasks")
        ok = isinstance(tasks, dict) and bool((snap or {}).get("inputs_ok"))
        _CACHE.update(key=key, at=float((snap or {}).get("at") or 0), holders=(
            {(str(t.get("project") or ""), str(t.get("task") or "")): str(t.get("holder") or "") for t in tasks.values() if isinstance(t, dict)} if ok else None))
    if _CACHE["holders"] is None or (time.time() if now is None else now) - _CACHE["at"] > FRESH_S:
        return None
    return _CACHE["holders"]


__all__ = ["FRESH_S", "SNAPSHOT", "holders", "state_dir"]
