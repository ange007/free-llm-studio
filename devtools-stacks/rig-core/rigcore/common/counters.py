"""`rigcore.common.counters` - the one owner of the rig's per-day counters (automatic merges per project, arbiter runs).

A counter file keeps `{date, count}`, or `{<key>: {date, count}}` for one count per key; a stored date that is not today
reads as 0. The day is the owner's (`rigcore.common.clock`: his zone, so it turns over at his midnight on the 25 h day too), and
both bump and read go through `filestore`, so two processes bumping at once lose nothing.
"""
import rigcore.common.clock as _clock
import rigcore.common.filestore as _fs


def today():
    """The owner's date, `YYYY-MM-DD`."""
    return _clock.owner_day()


def _slot(data, key):
    entry = (data if key is None else data.get(key)) or {}
    return entry if entry.get("date") == today() else {"date": today(), "count": 0}


def daily_count(path, key=None):
    """Today's count in `path` (for `key`, when the file keeps one per key)."""
    data, _status = _fs.read_status(path, {}, dict)
    return int(_slot(data, key).get("count") or 0)


def daily_bump(path, key=None):
    """One more today, under the file's lock; returns the new count. A file that cannot be written raises OSError."""
    def change(data):
        entry = dict(_slot(data, key))                 # a copy: with no key the slot IS `data`, and `data.clear()` below would empty it too
        entry["count"] = int(entry.get("count") or 0) + 1
        if key is None:
            data.clear()
            data.update(entry)
        else:
            data[key] = entry
    return int(_slot(_fs.update_json(path, change, default={}, ensure_ascii=False), key).get("count") or 0)
