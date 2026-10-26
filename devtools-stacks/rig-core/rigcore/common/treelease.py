"""`rigcore.common.treelease` - the ONE lock a rig writer takes before it writes into a project's canonical tree (design 2026-10-25 project
sources and sync, 4.3).

A project sync (`rig-projsync`, v2) holds `<projects root>/.rig-leases/<unit>.json` for a whole bisync run (`projectsource.lease_take`). A rig writer
(a merge, a task file written or closed, a split or a scout commit) takes the same lease for its write, so a bisync never runs while the rig
writes and the reverse. One scheme: the lease file, no second lock. It also replaces the per-checkout flock `split.commit_files` used to take
(`ADVANCE_LOCK`): two rig writers into one tree wait for each other on the lease, a sync's lease is not waited for.

    with held(root):                  # root: the project's canonical checkout, `<projects root>/<project>`
        ... write ...

    TreeBusy                          raised when a sync holds the lease (never waited for: the merge pass retries on its next pass, a panel
                                      write answers 409 with `seconds` left) or when another rig writer held it for the whole wait
    busy(root)                        "" when a writer could take the lease now, else why not (a check that takes nothing)

Re-entrant in a thread (a merge that calls a commit helper takes it once); another thread of the same process is another writer and waits.
A path under a dot directory of the projects root (a scratch worktree under `.worktrees/`) takes nothing. The rig's own repository (`KIT_DIR`:
never bisynced, design 4.3) and a tree outside the projects root take a lease no sync ever asks for (beside the tree for the latter): the
writers of one tree still exclude each other, which the old per-checkout flock did.
"""
import contextlib
import os
import re
import threading
import time
import uuid

import rigcore.common.config as _config
import rigcore.common.projectsource as _source

HOLDER = "rig-writer"
HOLD_FOR = 10                    # minutes a writer's lease lives if its process dies (a sync breaks it only when expired)
WAIT_FOR_WRITER = 300            # seconds a writer waits for ANOTHER rig writer (the old per-checkout flock's wait); a sync's lease is never waited for
POLL = 1.0
_LOCAL = threading.local()


class TreeBusy(Exception):
    """The tree is leased by somebody else. `seconds`: how long until that lease expires at the latest; `holder`: who holds it."""

    def __init__(self, unit, holder, seconds, by_writer=False):
        self.unit, self.holder, self.seconds, self.by_writer = unit, holder, max(1, int(seconds)), by_writer
        what = "another rig write into" if by_writer else "a sync of"
        super().__init__("%s %s holds the tree lease for up to %d s more (retry then)" % (what, unit, self.seconds))


def target(root):
    """(projects root, unit key) a write into `root` must lease, or None when `root` is not under a unit (see the module docstring)."""
    base = _config.projects_root()
    path = os.path.abspath(root)
    rel = os.path.relpath(path, os.path.abspath(base))
    parts = [p for p in rel.replace(os.sep, "/").split("/") if p]
    if parts and parts[0] == "..":                              # not under the projects root: the lease sits beside the tree itself
        return os.path.dirname(path), os.path.basename(path)
    if not parts or parts[0].startswith("."):
        return None
    key = parts[0]
    try:
        key = str((_source.registry().get("projects", {}).get(key) or {}).get("unit") or key)
    except Exception:                                           # noqa: BLE001 - a registry that cannot be read leaves the project's own name
        pass
    return base, key


def _seconds_left(held):
    found = re.search(r"until (\d+)", held or "")
    return int(found.group(1)) - time.time() if found else HOLD_FOR * 60


def busy(root):
    """"" when a writer could take the lease now (nobody holds it, or its holder is gone), else the sentence a person reads."""
    got = target(root)
    if got is None:
        return ""
    held = _source.lease_read(*got)
    if held and held.get("expires", 0) > time.time():
        return str(TreeBusy(got[1], held.get("holder", "?"), held["expires"] - time.time(), str(held.get("holder")) == HOLDER))
    return ""


@contextlib.contextmanager
def held(root, minutes=HOLD_FOR, wait=WAIT_FOR_WRITER):
    """Hold the unit's lease around a write into `root`. Raises TreeBusy; a sync's lease is not waited for, another writer's is for `wait` seconds."""
    got = target(root)
    if got is None:
        yield
        return
    base, key = got
    mine = getattr(_LOCAL, "held", None)
    if mine is None:
        mine = _LOCAL.held = {}
    if mine.get((base, key)):
        mine[(base, key)] += 1
        try:
            yield
        finally:
            mine[(base, key)] -= 1
        return
    run = "%d-%s" % (os.getpid(), uuid.uuid4().hex[:10])
    deadline = time.time() + wait
    while True:
        other = _source.lease_take(base, key, HOLDER, run, minutes)
        if not other:
            break
        by_writer = other.startswith(HOLDER + " ")
        if not by_writer or time.time() > deadline:
            raise TreeBusy(key, other.split(" ", 1)[0], _seconds_left(other), by_writer)
        time.sleep(POLL)
    mine[(base, key)] = 1
    try:
        yield
    finally:
        mine.pop((base, key), None)
        _source.lease_drop(base, key, run)
