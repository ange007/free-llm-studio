"""`rigcore.common.state` - the shared `STATE` dict and its disk round-trip: `load_state`,
`save_state`, the merge that keeps a concurrent writer's edits (`_merge_state`,
`_apply_tombstones`, `_DISK_SEEN`, `MERGE_SECTIONS`), and `forget_key`. `STATE`/`LOCK` are read by
10 of the design's 20 target modules (design section 3.3)."""
import io
import json
import os
import shutil
import threading
import time
from datetime import datetime, timedelta

import rigcore.common as _common
import rigcore.common.config as _config
import rigcore.common.filestore as _fs


LOCK = threading.Lock()


def _state_salvage(text):
    """The largest correct document at the start of the text, or None.

    A damaged file looks like this: a whole document, and behind it the tail of a longer one — the trace of
    two writers in one temporary file. The beginning is sound, and newer than any copy.
    """
    try:
        obj, _end = json.JSONDecoder().raw_decode(text.lstrip())
        return obj if isinstance(obj, dict) else None
    except Exception:                                            # noqa: BLE001
        return None


def load_state():
    """The state from disk. An empty state is the last resort, and it is announced.

    Any read error used to give a fresh empty state. That looked not like a breakage but like a clean start:
    nobody is paired, there are no bindings — so every button answers "no access", and the messages about
    tasks have nowhere to go. Both symptoms were seen today, twice.
    """
    try:
        with open(_config.STATE_PATH, encoding="utf-8") as f:
            got = json.load(f)
        _DISK_SEEN.clear()
        _DISK_SEEN.update({k: (dict(v) if isinstance(v, dict) else v)
                           for k, v in (got or {}).items()})
        return got
    except FileNotFoundError:
        return {"bindings": {}, "tg_offset": 0}
    except Exception as e:                                        # noqa: BLE001
        print("STATE: %s cannot be read (%s)" % (_config.STATE_PATH, str(e)[:120]), flush=True)
    try:
        raw = io.open(_config.STATE_PATH, encoding="utf-8", errors="replace").read()
    except Exception:                                            # noqa: BLE001
        raw = ""
    saved = _state_salvage(raw)
    if saved is not None:
        try:
            shutil.copy2(_config.STATE_PATH, _config.STATE_PATH + ".broken-last")
        except Exception:                                        # noqa: BLE001
            pass
        print("STATE: salvaged the start of the file: %d bindings, %d paired"
              % (len(saved.get("bindings") or {}), len(saved.get("paired") or [])), flush=True)
        return saved
    for spare in (_config.STATE_PATH + ".prev", _config.STATE_PATH + ".bak-rebind2"):
        try:
            with open(spare, encoding="utf-8") as f:
                got = json.load(f)
            print("STATE: took the spare copy %s" % spare, flush=True)
            return got
        except Exception:                                        # noqa: BLE001
            continue
    print("STATE: salvaged nothing - starting empty. Pairing and bindings are lost.",
          flush=True)
    return {"bindings": {}, "tg_offset": 0}


# A snapshot of what we last read from disk: it shows what other processes added *after* us, and that is
# the only thing we merge in when writing. Without such a snapshot, "merge with the disk" would bring back
# what we deliberately removed.
_DISK_SEEN = {}
# The sections several processes write: there we merge by key rather than replace wholesale.
MERGE_SECTIONS = ("bindings", "rooms", "tool_bubbles", "task_views", "stage_by_conv", "stuck_nudges",
                  "escalations", "finish_pushes", "screenshots_sent")


def forget_key(st, section, key):
    """Delete a key and mark the deletion, so that somebody else's memory does not bring it back."""
    got = (st.setdefault(section, {}) or {}).pop(key, None)
    st.setdefault("removed", {})["%s:%s" % (section, key)] = time.time()
    return got


def _apply_tombstones(out, *sides):
    """Remove from the result whatever anybody marked as deleted within the window."""
    marks = {}
    for side in sides:
        for mark, when in ((side or {}).get("removed") or {}).items():
            try:
                when = float(when)
            except (TypeError, ValueError):
                continue
            if when > marks.get(mark, 0):
                marks[mark] = when
    now = time.time()
    live = {}
    for mark, when in marks.items():
        if now - when > _config.TOMBSTONE_TTL:
            continue                                   # an old deletion no longer holds anyone
        live[mark] = when
        section, _, key = str(mark).partition(":")
        if isinstance(out.get(section), dict):
            out[section].pop(key, None)
    if live:
        out["removed"] = live
    else:
        out.pop("removed", None)
    return out


def merge_binding_fields(mine, theirs, fill=True):
    """Fields another process set on a binding we already hold, put into `mine`. Returns how many were taken.

    Ours wins wherever we hold a value: `last_ts`, `pick_msg`, `retry_msg` and the rest are live bookkeeping, and
    taking the file's older copy is the "replay the history into the chat" the merge exists to avoid - a `last_ts`
    written backwards from outside would re-send everything the room had already said.

    The one exception: a topic of ours with no conversation in it, and a conversation written into it by somebody
    else (the watchdog binds a room while the bridge holds the topic). Then the room and its cursor come from them,
    because ours is about nothing. A cursor they left empty becomes "from now on" rather than "from the
    beginning", the same default `bind()` uses, so adopting a room does not dump its history into the topic.

    With `fill` (the reading side, `refresh_state`) every other field we hold empty is also taken; when saving it
    is taken only along with an adopted conversation.
    """
    took = 0
    if theirs.get("conversation_id") and not mine.get("conversation_id"):
        mine["conversation_id"] = theirs.get("conversation_id")
        mine["last_ts"] = (theirs.get("last_ts")
                           or (datetime.utcnow() - timedelta(seconds=1)).isoformat())
        took += 1
    if not (fill or took):
        return took          # saving: our deliberate clear of a field must not be filled back from a stale file
    for field, val in theirs.items():
        if field in ("conversation_id", "last_ts"):
            continue                                   # decided above, and never taken on their own
        if val in (None, "", [], {}):
            continue
        if mine.get(field) in (None, "", [], {}):
            mine[field] = val
            took += 1
    return took


def _merge_state(disk, ours, base=None, fill=False):
    """Our state plus whatever appeared on disk after our last read. THE merge: `save_state` writes its result, and
    `refresh_state` (the reading half) puts it into memory, so the two cannot disagree on a section's rule.

    `base` is what we last read from disk (default `_DISK_SEEN`): a key in it that we no longer hold is our own
    deletion, one that is not in it is somebody else's addition."""
    out = dict(ours or {})
    base = _DISK_SEEN if base is None else base
    for section in MERGE_SECTIONS:
        theirs = (disk or {}).get(section)
        if not isinstance(theirs, dict):
            continue
        mine = dict((ours or {}).get(section) or {})
        known = set((base.get(section) or {}).keys())
        for key, val in theirs.items():
            # a key we did not see when reading is somebody else's addition, not our deletion
            if key not in mine and key not in known:
                mine[key] = val
                continue
            # An existing record is ours; only the fields we left empty can come from them, and only for
            # bindings, where the shape is known (the other sections hold message ids and marks that mean
            # "already done" - overwriting one repeats an action). A binding with a conversation carries more
            # than one without: two processes writing the same topic otherwise leave the topic and lose the
            # conversation, and everything that should have gone there flies into General.
            if section == "bindings" and isinstance(val, dict) and isinstance(mine.get(key), dict):
                one = dict(mine[key])
                if merge_binding_fields(one, val, fill):
                    mine[key] = one
        out[section] = mine
    seen = [str(c) for c in ((ours or {}).get("paired") or [])]
    for chat in ((disk or {}).get("paired") or []):
        if str(chat) not in seen:
            seen.append(str(chat))
    if seen:
        out["paired"] = seen
    ours_off = int((ours or {}).get("tg_offset") or 0)
    disk_off = int((disk or {}).get("tg_offset") or 0)
    out["tg_offset"] = max(ours_off, disk_off)
    # The deletion is the last action, otherwise it would drown in the merging of the sections above.
    _apply_tombstones(out, disk, ours)
    return out


def save_state(st):
    """Write the state so that another writer does not mix into ours.

    The temporary file used to have a shared name, and there are three writers: the bridge, the watchdog as a
    separate process, and any one-off script. Two at once means one file and two offsets: the shorter
    document lands at the start, the tail of the longer one stays behind it, and `os.replace` publishes the
    mixture. Publishing rubbish atomically is still rubbish. Hence a name with the pid, a lock, and a copy.
    """
    with _fs.path_lock(_config.STATE_PATH):
        if os.path.exists(_config.STATE_PATH):
            try:
                shutil.copy2(_config.STATE_PATH, _config.STATE_PATH + ".prev")
            except Exception:                                    # noqa: BLE001
                pass
        # Under the lock we read their version and pour in what they added after our read: otherwise the
        # last one to save silently deletes everybody else's work.
        disk, _status = _fs.read_status(_config.STATE_PATH, {}, dict)
        merged = _merge_state(disk, st)
        if merged is not st:
            st.clear()
            st.update(merged)
        _DISK_SEEN.clear()
        _DISK_SEEN.update({k: (dict(v) if isinstance(v, dict) else v)
                           for k, v in merged.items()})
        _fs.write_json(_config.STATE_PATH, st, indent=1)


STATE = load_state()
_STATE_SEEN = [0.0]                # mtime of the state file when `refresh_state` last took it


def refresh_state():
    """Pick up state changes made by another process. Returns whether anything was taken.

    The reading half of the merge `save_state` writes with: the same `_merge_state` (keys, `paired`, `tg_offset`,
    tombstones), here with `fill`, run against what we held before this read. We merge rather than re-read: the
    records we already hold carry event cursors and open cards, so replacing them with the file's copy would replay
    the history into the chat; and every section of `MERGE_SECTIONS` is merged, because reading the file refreshes
    `_DISK_SEEN` and a section read and dropped here would be erased by our next save as though we had deleted it.
    (rig-bridge-38 measured both halves live.)
    """
    try:
        stamp = os.path.getmtime(_config.STATE_PATH)
    except OSError:
        return False
    if stamp <= _STATE_SEEN[0]:
        return False
    _STATE_SEEN[0] = stamp
    held = dict(_DISK_SEEN)                                       # what we saw before this read (load_state resets it)
    disk = load_state()
    with LOCK:
        merged = _merge_state(disk, STATE, held, fill=True)
        took = merged != STATE
        if took:
            STATE.clear()
            STATE.update(merged)
    if took:
        _common.log("state:", "picked up writes made by another process")
    return took


__all__ = ['LOCK', 'MERGE_SECTIONS', 'STATE', '_DISK_SEEN', '_STATE_SEEN', '_apply_tombstones', '_merge_state', '_state_salvage', 'forget_key', 'load_state', 'merge_binding_fields', 'refresh_state', 'save_state']
