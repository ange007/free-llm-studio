"""`rigcore.state.publish` - the snapshot as a file: where the producer puts it, where the panel reads it, and the poke that asks for a build now.

The producer (`rigcore.state.producer`, the `rig-state` unit) writes `<folder>/state.json` by atomic rename; the panel only reads it (`GET /api/state`,
`?min_version=N` waits up to PUBLISH_WAIT_S for a build number of at least N). The folder is the unit's `StateDirectory`: local to CT 109, never the
MEGA-synced tree. A poke is a small file the producer notices between builds; whoever knows something just changed (a decision, a merge, a card) touches it.
"""
import os
import time

import rigcore.common.filestore as _fs
import rigcore.common.stateholders as _stateholders

STATE_DIR = _stateholders.STATE_DIR_DEFAULT
SNAPSHOT = _stateholders.SNAPSHOT
POKE = "poke"
PUBLISH_WAIT_S = 5.0
WAIT_STEP_S = 0.25


def publish_snapshot(snapshot, folder=STATE_DIR):
    """Write the snapshot (atomic: a reader sees the old file or the new one) and return its path."""
    path = os.path.join(folder, SNAPSHOT)
    _fs.write_json(path, snapshot, ensure_ascii=False, separators=(",", ":"))
    return path


def load_snapshot(folder=STATE_DIR):
    """The published snapshot, or None when there is none (yet) or it is not a snapshot of this shape."""
    got = _fs.read_json(os.path.join(folder, SNAPSHOT), None, dict)
    return got if got and isinstance(got.get("tasks"), dict) and isinstance(got.get("rooms"), dict) else None


def wait_for_build(folder=STATE_DIR, min_build=0, timeout=PUBLISH_WAIT_S, sleep=time.sleep, clock=time.time):
    """`load_snapshot` once its build number is at least `min_build`, or whatever there is when `timeout` seconds have passed (None when nothing is published)."""
    deadline = clock() + timeout
    while True:
        got = load_snapshot(folder)
        if (got and int(got.get("build") or 0) >= int(min_build)) or clock() >= deadline:
            return got
        sleep(WAIT_STEP_S)


def poke_producer(folder=STATE_DIR, now=None):
    """Ask the producer for a build soon (it keeps at least MIN_GAP_S between builds). True when the poke was written."""
    try:
        _fs.write_json(os.path.join(folder, POKE), {"at": time.time() if now is None else now})
        return True
    except OSError:
        return False


def poke_time(folder=STATE_DIR):
    """When the last poke was made (the file's mtime), 0 when none was."""
    try:
        return os.path.getmtime(os.path.join(folder, POKE))
    except OSError:
        return 0.0
