"""`rigcore.common.editsig` - which version of a task file a room worked on, who changed it since, and which `cleared_on` is news.

Design: docs/research/2026-10-15-retry-by-cause-not-by-timer.md 6.3. Two small stores in the goal-records folder, both read and written
under one lock each by `update_store` (the park store's own helper):

* `brief-sigs.json` - per `<project>/<task>`: the brief hashes the rig knows (`known`: the baseline read first, every hash a rig writer
  produced, every owner edit once seen), the file `version` (up by one for each OWNER edit), `owner_edit_at`, the rooms opened for this
  version (`rooms`) and the rooms that left nothing (`empties`). A hash nobody registered is an owner edit: a rig writer that finds the file
  already at an unseen hash records that edit first (`note_rig_write`), so a rig write laid over an owner edit never hides it.
* `cleared-seen.json` - per task: `{value, first_seen}` of the `cleared_on:` line. The first tick that sees a value dates it NOW; the same
  value written again lifts nothing, and a new value resets the counters once (`counted_after`).
"""
import os
import re
import tempfile
import time

import rigcore.common.filestore as _fs
import rigcore.common.taskfile as _taskfile

SIGS_FILE = "brief-sigs.json"
CLEARED_FILE = "cleared-seen.json"
KNOWN_MAX = 24                         # brief hashes kept per task
CLEARED_ON_DATE = re.compile(r"(\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?Z?)?)")   # a date or a full timestamp: the WHOLE value is the key


class _Unchanged(Exception):
    pass


def _refuse_live_under_test(path):
    """A test must never write a rig's live store: under pytest only a folder inside the temporary directory is written (the first test runs left
    `brief-sigs.json` and `cleared-seen.json` in the live goal-records folder). `RIG_STORES_ANYWHERE=1` lifts the guard on purpose."""
    if os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("RIG_STORES_ANYWHERE"):
        real, temp = os.path.realpath(path), os.path.realpath(tempfile.gettempdir())
        try:
            inside = os.path.commonpath([real, temp]) == temp
        except ValueError:
            inside = False
        if not inside:
            raise PermissionError("a test may not write the store %s: it is outside the temporary directory" % path)


def update_store(folder, name, change):
    """One writer at a time for the store `name` in `folder`: `change(store)` mutates it and returns True when it changed something. The file is
    written only then. Returns that. (Parks, base notes and these two stores all come from the events loop and the review threads at once.)"""
    _refuse_live_under_test(os.path.join(folder, name))
    changed = []

    def apply(store):
        if change(store):
            changed.append(True)
            return store
        raise _Unchanged
    try:
        _fs.update_json(os.path.join(folder, name), apply, default={}, mode=0o644, keep=False, ensure_ascii=False, indent=1)
    except _Unchanged:
        pass
    return bool(changed)


_READ = {}      # path -> (inode, mtime_ns, size, store): the last parse of a store; the panel asks for it once per task (552 parses in one cold `/api/now`, 2026-11-10)


def read_sig_store(folder, name=SIGS_FILE):
    """The store as a dict, parsed again only when the file changed (a writer replaces the file, so its inode and mtime move). The dict is shared: read it, never change it."""
    path = os.path.join(folder, name)
    try:
        seen = os.stat(path)
        stamp = (seen.st_ino, seen.st_mtime_ns, seen.st_size)
    except OSError:
        _READ.pop(path, None)
        return _fs.read_status(path, {}, dict)[0]
    hit = _READ.get(path)
    if hit and hit[0] == stamp:
        return hit[1]
    value, status = _fs.read_status(path, {}, dict)
    if status == "ok":
        _READ[path] = (stamp, value)
    return value


def sig_key(project, task):
    return "%s/%s" % (project, task)


def file_sig(root, project, task):
    """`brief_sig` of the task file at `<root>/<project>/docs/TASKS/<task>.md`, "" when it cannot be read."""
    text = _fs.read_text(os.path.join(root, project, "docs", "TASKS", task + ".md"), 200000, None)
    return _taskfile.brief_sig(text) if text else ""


def _fresh(sig):
    return {"known": [sig], "version": 0, "owner_edit_at": 0.0, "rooms": 0, "empties": [], "counted_after": 0.0}


def _see(store, key, sig, now):
    """Record `sig` as seen for `key` in `store`. True when the store changed."""
    entry = store.get(key)
    if not entry:
        store[key] = _fresh(sig)
        return True
    if sig in entry["known"]:
        return False
    entry["known"] = (entry["known"] + [sig])[-KNOWN_MAX:]
    entry.update(version=int(entry.get("version") or 0) + 1, owner_edit_at=now, rooms=0, empties=[], missing_heads=[])
    return True


def observe(folder, project, task, sig, now=None, write=True):
    """The entry for the task after looking at its current brief hash `sig`: a hash nobody registered is an owner edit (version up, the counters
    of the old version reset). A task read for the first time takes `sig` as its baseline, so only edits after that count, and its entry carries
    `_new` (the store had none: a MISSING or corrupt entry is "version unknown", never an edit - `adopt_version`). `write=False` (a dry run) answers
    what the entry would be and writes nothing. {} when `sig` is empty and nothing is recorded."""
    key = sig_key(project, task)
    now = time.time() if now is None else now
    store = read_sig_store(folder, SIGS_FILE)
    new = key not in store
    if sig and write:
        update_store(folder, SIGS_FILE, lambda stored: _see(stored, key, sig, now))
        store = read_sig_store(folder, SIGS_FILE)
    entry = dict(store.get(key) or {})
    if sig and not write:
        if not entry:
            entry = _fresh(sig)
        elif sig not in entry["known"]:
            entry.update(version=int(entry.get("version") or 0) + 1, owner_edit_at=now, rooms=0, empties=[], missing_heads=[])
    if new and entry:
        entry["_new"] = True
    return entry


def adopt_version(folder, project, task, tag):
    """A park is tied to the version `tag` (`v3`) but the store lost the task's entry: the entry takes that version, so the park stays until a REAL edit.
    True when written."""
    key = sig_key(project, task)
    try:
        number = int(str(tag).lstrip("v"))
    except ValueError:
        return False

    def put(store):
        entry = store.get(key)
        if not entry or int(entry.get("version") or 0) == number:
            return False
        entry["version"] = number
        return True
    return update_store(folder, SIGS_FILE, put)


def note_missing_head(folder, project, task, head):
    """The check of the task named a test that was not found on `head`: kept PER TASK (not per room) for this version of the file, so "the same line on
    a second distinct head" is seen across rooms. Returns how many distinct heads there are now."""
    key = sig_key(project, task)

    def put(store):
        entry = store.get(key)
        if not entry or not head:
            return False
        heads = [h for h in entry.get("missing_heads") or [] if h != head]
        entry["missing_heads"] = (heads + [head])[-6:]
        return True
    update_store(folder, SIGS_FILE, put)
    return len(read_sig_store(folder, SIGS_FILE).get(key, {}).get("missing_heads") or [])


def clear_missing_heads(folder, project, task):
    """A check was measured (green or red): the task's missing-test heads are history."""
    key = sig_key(project, task)

    def put(store):
        entry = store.get(key)
        if not entry or not entry.get("missing_heads"):
            return False
        entry["missing_heads"] = []
        return True
    return update_store(folder, SIGS_FILE, put)


def missing_heads_of(folder, project, task):
    return list((read_sig_store(folder, SIGS_FILE).get(sig_key(project, task)) or {}).get("missing_heads") or [])


def note_rig_write(folder, project, task, before_text, after_text, now=None):
    """A rig writer is about to put `after_text` over `before_text` in a task file: an unseen owner edit in `before_text` is recorded first, then the
    hash the rig produces joins the known ones (it is not an owner edit). A caller that is the OWNER's (the panel's edit) never calls this."""
    key = sig_key(project, task)
    now = time.time() if now is None else now
    before, after = _taskfile.brief_sig(before_text), _taskfile.brief_sig(after_text)

    def put(store):
        changed = _see(store, key, before, now) if before else False
        entry = store.get(key)
        if after and entry and after not in entry["known"]:
            entry["known"] = (entry["known"] + [after])[-KNOWN_MAX:]
            return True
        if after and not entry:
            store[key] = _fresh(after)
            return True
        return changed
    return update_store(folder, SIGS_FILE, put)


def version_tag(entry):
    """The tie a park of the file's version carries (`parked.park(..., sig=)`): it is lifted as soon as the version differs."""
    return "v%d" % int((entry or {}).get("version") or 0)


def note_room(folder, project, task):
    """A room was opened for the task (a dispatch or an heir): one more for this version of the file."""
    key = sig_key(project, task)

    def put(store):
        entry = store.get(key)
        if not entry:
            return False                       # never observed: the next `observe` takes its baseline; the day ledger still counts it
        entry["rooms"] = int(entry.get("rooms") or 0) + 1
        return True
    return update_store(folder, SIGS_FILE, put)


def unnote_room(folder, project, task):
    """Give back one room of `note_room`: the room never ran (the rig removed it - an infrastructure fault), so it was no attempt of this version."""
    key = sig_key(project, task)

    def put(store):
        entry = store.get(key)
        if not entry or int(entry.get("rooms") or 0) <= 0:
            return False
        entry["rooms"] = int(entry["rooms"]) - 1
        return True
    return update_store(folder, SIGS_FILE, put)


def note_empty(folder, project, task, cid, claim="", now=None, lane=""):
    """A room left nothing (on `lane`): counted once per room for this version of the file. Returns how many such rooms there are now (`empties_in`)."""
    key = sig_key(project, task)
    now = time.time() if now is None else now

    def put(store):
        entry = store.get(key)
        if not entry or any(item.get("cid") == str(cid)[:8] for item in entry["empties"]):
            return False
        entry["empties"].append({"cid": str(cid)[:8], "at": now, "claim": str(claim)[:200], "lane": str(lane or "")})
        entry["empties"] = entry["empties"][-8:]
        return True
    update_store(folder, SIGS_FILE, put)
    return empties_in(read_sig_store(folder, SIGS_FILE).get(key))


def empties_of(entry):
    """The rooms of this version that left nothing, after the last `cleared_on` reset: `[{"cid", "at", "claim"}]`."""
    after = float((entry or {}).get("counted_after") or 0)
    return [item for item in (entry or {}).get("empties") or [] if float(item.get("at") or 0) > after]


def empties_in(entry):
    return len(empties_of(entry))


def _reset_counters(store, key, now):
    if key not in store:
        return False
    store[key]["counted_after"] = now
    return True


def cleared_used(folder, project, task, text, now=None, write=True):
    """The epoch the owner's `cleared_on:` line (`text`: the field's value) FIRST reached the rig, or None when it names no date. A first sight dates the
    value now and resets this task's empty counter once (`counted_after`); the same value later returns the same epoch, so it lifts only what was
    parked before it was seen and never anything the rig parks afterwards."""
    found = CLEARED_ON_DATE.search(str(text or ""))
    if not found:
        return None
    key, value = sig_key(project, task), found.group(1)
    now = time.time() if now is None else now
    seen = read_sig_store(folder, CLEARED_FILE).get(key) or {}
    if seen.get("value") == value:
        return float(seen.get("first_seen") or 0) or None
    if not write:
        return now                          # a dry run: what a first sight would give, nothing is dated

    def put(store):
        if (store.get(key) or {}).get("value") == value:
            return False
        store[key] = {"value": value, "first_seen": now}
        return True
    try:
        if update_store(folder, CLEARED_FILE, put):
            update_store(folder, SIGS_FILE, lambda store: _reset_counters(store, key, now))
    except (OSError, ValueError, TimeoutError):
        return None                        # a store that cannot be written dates nothing: the line lifts nothing (fail closed)
    return float((read_sig_store(folder, CLEARED_FILE).get(key) or {}).get("first_seen") or now)


def seed_cleared(folder, project, task, value, first_seen):
    """Migration: a `cleared_on` value that existed before this store did keeps the day it always had (the end of its named day), so installing the
    store lifts nothing new."""
    key = sig_key(project, task)
    def put(store):
        if store.get(key) is not None:
            return False
        store[key] = {"value": value, "first_seen": first_seen}
        return True
    return update_store(folder, CLEARED_FILE, put)


__all__ = ["CLEARED_FILE", "CLEARED_ON_DATE", "SIGS_FILE", "adopt_version", "clear_missing_heads", "cleared_used", "empties_in", "empties_of", "file_sig",
           "missing_heads_of", "note_empty", "note_missing_head", "note_rig_write", "note_room", "observe", "read_sig_store", "seed_cleared", "sig_key",
           "unnote_room", "update_store", "version_tag"]
