"""`rigcore.common.roomburn` - how many rooms a task opened today and how many of them were empty.

A room that is created and deleted again within minutes (an heir that could not stand on its predecessor's branch,
`handover._hand_over`) leaves no card, no branch worth reading and, once the canvas has deleted it, no row on any
page: the owner saw a task that "works" while the rig opened a room an hour on it (2026-10-04, php-foundation pf-03:
seven rooms, none with code). So the bridge writes one line per event into `<snapshots>/room-burn.jsonl`:

    {"at": <epoch>, "event": "opened" | "empty", "room": <cid>, "parent": <cid>, "project": ..., "task": ...}

`opened` when an heir is created, `empty` when it is deleted without doing anything. `per_task` reads the last day and
answers `{(project, task): {"opened": n, "empty": m}}`; the host puts `empty` and `opened` on each task row it serves
(`empty_rooms`, `rooms_opened`), and `rigcore.panel.states.task_state` calls a task with more than `EMPTY_MAX` empty
rooms a day a rig problem. The file is tiny and is cut to the last two days when it grows past `KEEP_BYTES`.
"""
import json
import os
import time

import rigcore.common.filestore as _fs

LEDGER = "room-burn.jsonl"
DAY = 86400.0
EMPTY_MAX = 3                       # more empty rooms than this on one task in a day is a rig problem
KEEP_BYTES = 65536


def note(snap_dir, event, room, parent, project, task, now=None, infra=False):
    """Append one event. Never raises: a ledger that cannot be written must not stop the handover that reports into it. `infra` marks a room
    that ended on a fault of the rig's own (an heir that could not stand on its branch): it is not counted against the task (`opened_since`)."""
    now = time.time() if now is None else now
    path = os.path.join(snap_dir, LEDGER)
    row = {"at": round(now, 1), "event": event, "room": str(room), "parent": str(parent),
           "project": str(project or ""), "task": str(task or "")}
    if infra:
        row["infra"] = True
    try:
        with _fs.path_lock(path):                                  # the cut and the append are one step
            if os.path.exists(path) and os.path.getsize(path) > KEEP_BYTES:
                keep = [e for e in read(snap_dir) if e["at"] >= now - 2 * DAY]
                _fs.atomic_write(path, "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in keep))
            _fs.append_jsonl(path, row)
    except (OSError, TimeoutError):
        pass


def read(snap_dir):
    """Every event in the ledger that parses; [] when there is none."""
    out = []
    try:
        with open(os.path.join(snap_dir, LEDGER), encoding="utf-8") as fh:
            for line in fh:
                try:
                    entry = json.loads(line)
                    entry["at"] = float(entry["at"])
                except (ValueError, KeyError, TypeError):
                    continue
                if isinstance(entry, dict):
                    out.append(entry)
    except OSError:
        pass
    return out


def per_task(entries, now=None):
    """`{(project, task): {"opened": n, "empty": m}}` over the last day."""
    now = time.time() if now is None else now
    out = {}
    for entry in entries:
        if entry["at"] < now - DAY or not entry.get("task"):
            continue
        counts = out.setdefault((entry.get("project") or "", entry["task"]), {"opened": 0, "empty": 0})
        if entry.get("event") in counts:
            counts[entry["event"]] += 1
    return out


def opened_events(entries, project, task, since, exclude="", only=None):
    """The `opened` events of the task after `since` (an epoch), without the rooms that ended on an infrastructure fault, `exclude` (a room id) and, when
    `only` is given (a set of 8-character room ids), every room not in it."""
    spoiled = {e.get("room") for e in entries if e.get("infra")}
    return [e for e in entries if e.get("event") == "opened" and e["at"] > since and e.get("task") == task
            and (e.get("project") or "") == (project or "") and e.get("room") not in spoiled
            and not (exclude and str(e.get("room") or "")[:8] == str(exclude)[:8])
            and (only is None or str(e.get("room") or "")[:8] in only)]


def opened_since(entries, project, task, since, exclude="", only=None):
    """How many rooms the ledger shows opened for the task after `since` (an epoch), without the ones that ended on an infrastructure fault
    (`opened_events`)."""
    return len(opened_events(entries, project, task, since, exclude, only))


def of_task(snap_dir, now=None):
    """`per_task` of the ledger on disk: what the host reads once per pass."""
    return per_task(read(snap_dir), now)


__all__ = ["DAY", "EMPTY_MAX", "KEEP_BYTES", "LEDGER", "note", "of_task", "opened_events", "opened_since", "per_task", "read"]
