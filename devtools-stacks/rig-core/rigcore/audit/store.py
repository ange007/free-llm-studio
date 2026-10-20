"""`rigcore.audit.store` - The audit's mark store (`room-audit.json`): which room was told, retried, replaced, held or cleared for which task, and what the audit last READ for a task.

`save` writes only what THIS pass changed since it last read the file, over the file as it is now, under the file's lock: the panel's "clear" writes the same file
while a pass runs and a whole-dict write undid the owner's clear."""
import copy
import io
import json
import time

import rigcore.common.filestore as fs
import rigcore.audit.config as _config
import rigcore.audit.notices as _notices


# rig-autodispatch-2026-09-21-the-eligible-pool-only-ever-shrinks: `told`/`retried`/`replaced` used to be
# `{task: cid}` - a mark with no time on it, so nothing downstream could ever tell a stale mark from a
# fresh one. `mark()` writes `{task: {"cid": cid, "at": time.time()}}` instead; `_mark_cid()` reads either
# shape back out, so a map written before this change (every entry live on 2026-09-21) keeps working
# exactly as before until this file next writes over it. rig-autodispatch reads the same `at` to decide
# whether a person's `cleared_on:` in the task file postdates the mark it is clearing.
#
# rig-autodispatch-2026-09-27-21-tasks-excluded-by-an-uncleared-mark-that-never-checked-the-branch: a
# mark now also carries `kind` - "empty" (the branch is confirmed to hold no commit), "committed_no_
# writeup" (the branch holds commits; only the task file itself was never written into) or "unknown"
# (neither could be told). Measured live: `main()`'s old unconditional `mark(told, task, cid)` put every
# one of 21 finished rooms into `told` the same way, including `d7f3fbf3` (task `pie-js-12-a-template-is-
# not-a-document`), which had 3+ real commits on its own branch - and `rig-autodispatch` then read every
# `told` entry as "produced nothing", regardless. `kind` is what lets it tell those apart without
# re-deriving the branch check itself. `kind=None` (the default) is still a valid mark - written by
# `replace_stranded()`'s own call below, which answers a different question (a lane failure, not "did
# the room produce anything") - and reads the same way an old, pre-`kind` mark does: unknown until
# something reads the branch.
def mark(mapping, task, cid, kind=None):
    mapping[task] = {"cid": cid, "at": time.time(), "kind": kind}


def mark_cid(value):
    """The room id a `told`/`retried`/`replaced` entry names, whether it is the old bare-cid shape or the
    new `{"cid", "at"}` one. Never raises on a shape it does not recognise - callers only use this for an
    equality check, and a wrong-shaped value should just fail to match rather than crash the run."""
    if isinstance(value, dict):
        return value.get("cid")
    return value


def load(path, default):
    try:
        return json.load(io.open(path, encoding="utf-8"))
    except Exception:                                             # noqa: BLE001 - absence is a valid start
        return default


_SEEN = {}                  # the state as this pass last read or wrote it
_ABSENT = object()


def load_known():
    """The state file (a damaged one is kept aside by the read and starts empty), remembered for `save`."""
    known = fs.read_status(_config.STATE, {}, dict)[0]
    _SEEN.clear()
    _SEEN.update(copy.deepcopy(known))
    return known


def save(data):
    """Write what THIS pass changed since it last read the file, over the file as it is now.

    A pass lasts up to 900 s and saves 24 times; the panel's "clear" (review-server `clear_audit_mark`) writes the
    same file meanwhile. Writing the whole dict back undid the owner's clear, and rig-autodispatch kept refusing
    the task. Under the file's lock, a mark this pass did not touch keeps the disk's value (a cleared mark stays
    cleared) and a mark it added, changed or dropped is applied. `data` is brought up to date in place, so the
    sub-dicts `main()` holds (`told`, `retried`) stay the live ones.
    """
    def merge(disk):
        for section in set(data) | set(_SEEN):
            mine, base = data.get(section, _ABSENT), _SEEN.get(section, _ABSENT)
            if mine == base:
                continue
            if isinstance(mine, dict) and isinstance(base, dict) and isinstance(disk.get(section), dict):
                for key in set(mine) | set(base):
                    new, old = mine.get(key, _ABSENT), base.get(key, _ABSENT)
                    if new == old:
                        continue
                    if new is _ABSENT:
                        disk[section].pop(key, None)
                    else:
                        disk[section][key] = new
            elif mine is _ABSENT:
                disk.pop(section, None)
            else:
                disk[section] = mine
    written = fs.update_json(_config.STATE, merge, default={}, ensure_ascii=False, indent=1)
    for section in [s for s in data if s not in written]:
        del data[section]
    for section, value in written.items():
        if isinstance(value, dict) and isinstance(data.get(section), dict):
            data[section].clear()
            data[section].update(value)
        else:
            data[section] = value
    _SEEN.clear()
    _SEEN.update(copy.deepcopy(written))


def note_judged(known, task, cid, kind, step=""):
    """Remember the last room the audit READ for the task, whatever it found (the dispatcher holds a task while its newest ended room is not here: the
    audit has not looked yet). Written once per room and kind."""
    judged = known.setdefault("judged", {})
    new = {"cid": cid, "kind": kind}
    if step:
        new["next"] = step
    old = judged.get(task) or {}
    if kind == "empty" and step == "retry_rung":
        retries = known.setdefault("retries", {})            # per ROOM, not per task: the breaker exempts each retried empty, however many came since
        if cid[:8] not in retries:
            retries[cid[:8]] = time.time()
            for old_cid in sorted(retries, key=retries.get)[:-100]:
                retries.pop(old_cid, None)
    if {k: old.get(k) for k in new} != new:
        judged[task] = dict(new, at=time.time())
        return True
    return False


def drop_mark(known, task, kind, why):
    """A mark that can never be read or that the owner answered is dropped, not skipped: an `unknown` mark nobody can resolve held its task for ever.
    The task keeps a `judged` entry of `kind` (what the room's cid was read as), so the dispatcher does not wait for a read that will not come."""
    told = known.setdefault("told", {})
    value = told.pop(task, None)
    if isinstance(value, dict):
        note_judged(known, task, str(value.get("cid") or ""), kind)
        if value.get("cid"):                                     # the same record as a clear: the main loop never judges this room again and re-makes the mark
            cleared = known.setdefault("cleared", {})
            cleared[task] = str(value["cid"])[:8]
            for old in list(cleared)[:-200]:
                cleared.pop(old, None)
    save(known)
    _notices.say("  %s: mark dropped (%s)" % (task, why))


__all__ = ['drop_mark', 'load', 'load_known', 'mark', 'mark_cid', 'note_judged', 'save']
