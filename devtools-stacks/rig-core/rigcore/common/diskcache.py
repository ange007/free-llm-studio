"""`diskcache` - `common.cached` for readers that run as a FRESH PROCESS (goal-watch is one process per room per pass, the panel's one-shot tools):
a memo kept in a file of the state folder, so every process of one host shares it. The canvas shell calls it saves (a docker exec each) are the point.

A value lives `ttl` seconds from its read, whoever read it. `fresh=True` skips the stored value and reads live (the read still refreshes the file): for a
reader that has just moved what it asks about (a commit the rig made, then the head). An exception from `fn` is not stored. A file that cannot be read or
written is a miss, never an error. The folder is `RIG_CACHE_DIR`, else `cache/` beside the state file; a name is keyed by the backend like `common.cached`."""
import hashlib
import os
import time

import rigcore.common.backend as _backend
import rigcore.common.config as _config
import rigcore.common.filestore as _fs

PRUNE_AFTER_S = 86400          # an entry nobody wrote in a day is deleted (names carry branches: they only grow)


def _folder():
    return os.environ.get("RIG_CACHE_DIR") or os.path.join(os.path.dirname(_config.STATE_PATH), "cache")


def _cache_path(name):
    return os.path.join(_folder(), hashlib.sha1(name.encode("utf-8")).hexdigest()[:24] + ".json")


def disk_cached(name, ttl, fn, fresh=False, keep_none=False):
    """`fn()` kept `ttl` seconds. A None answer is not kept (the next ask reads again) unless `keep_none`: for a reader whose None is an answer."""
    name = _backend.cur_backend() + ":" + name
    path = _cache_path(name)
    now = time.time()
    if not fresh:
        row = _fs.read_json(path, None, dict)
        if row and "v" in row and 0 <= now - float(row.get("at") or 0) < ttl:
            return row["v"]
    value = fn()
    if value is None and not keep_none:
        return None
    _write_entry(path, name, value, now)
    return value


def held_fresh(name, ttl):
    """True when `disk_cached(name, ttl, ...)` would answer from the file now (an entry younger than `ttl`): a reader that fetches many names in one call skips these."""
    row = _fs.read_json(_cache_path(_backend.cur_backend() + ":" + name), None, dict)
    return bool(row) and "v" in row and 0 <= time.time() - float(row.get("at") or 0) < ttl


def keep(name, value):
    """Store `value` as if `disk_cached(name, ...)` had just read it: for a reader that already holds the answer from a call it made for something else."""
    name = _backend.cur_backend() + ":" + name
    _write_entry(_cache_path(name), name, value, time.time())


def _write_entry(path, name, value, now):
    try:
        _fs.write_json(path, {"at": now, "name": name, "v": value})
        if path[-6] in "0123":                                  # a fifth of the writes tidy the folder
            _prune(os.path.dirname(path), now)
    except (OSError, TypeError, ValueError):
        pass


def _prune(folder, now):
    for entry in os.listdir(folder):
        path = os.path.join(folder, entry)
        try:
            if now - os.stat(path).st_mtime > PRUNE_AFTER_S:
                os.remove(path)
        except OSError:
            pass
