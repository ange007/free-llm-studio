"""`rigcore.common.hoststop` - when the host was down and when the canvas came up: the one reading of "interrupted by the host" and of down time.

2026-11-01: serv1 stopped uncleanly three times (power or network). Room fac0a94c was mid-turn (last action 15:18 UTC); CT 109 booted again at 15:24:00,
the canvas found the room `running` in its store and wrote `execution_status: error` at 15:24:20 - no `AgentErrorEvent`, no `ConversationErrorEvent`. Every
reader then took it for a room that failed on its own: the panel carded it "ended in an error and the rig does not retry it", the dispatcher let its
project go after six hours that ran across fifteen hours of the host being off, and nothing resumed it. Two facts were missing, and this module holds both:

  * the canvas STARTS: a room whose `error` was written within `START_WINDOW` after a start, its last activity before that start and no error event of
    its own in between, was interrupted by the host (`interrupted`). `lastevent.last_event` turns that end into an error event coded `HOST_STOP`
    (`scrub.fail_kind` reads it as `restart`, a transient infra kind), so every reader of a room's end - the panel, the state model, the outcome audit,
    `infra_fault`, the breaker, room-failures, model-outcomes - gets the same answer without a rule of its own. The same starts answer
    canvas-lane-follow's "paused by a canvas restart" (`start_near`).
  * the DOWN intervals: the gap between the last journal entry of one boot and the first entry of the next. Down time is not silence: `quiet_age` is
    the age of a stamp with that time taken out, and every silence and hold clock of a room reads it (`places.stale`, `stale`, the stall guard's
    `nudges.event_age`, the pages' quiet/stuck minutes, the no-finish resume).

The record is `/var/lib/rig/host-stops.json` on the devtools host (`/rig/host-stops.json` in a container that mounts /var/lib/rig): `{"starts": [epoch],
"down": [[from, to]], "written": epoch}`. Its one writer is `refresh()`, run by canvas-lane-follow on every pass (the timer starts five minutes after
boot), which reads `journalctl --list-boots` and the canvas container's start. Each boot's first entry is a start too: the canvas cannot come up
before its host did, so a boot nobody recorded the container start of still counts. A record that cannot be read is empty: no start known and no
down time - every clock then runs on the wall clock, as before this module. Standard library only, no import-time side effects.
"""
import calendar
import json
import os
import subprocess
import time

STORE = "/var/lib/rig/host-stops.json"          # the devtools host's copy (the one writer runs there)
STORE_RO = "/rig/host-stops.json"               # the same directory, mounted read-only into the bridge's container
START_WINDOW = 15 * 60                          # a room's `error` (or pause) this close to a canvas start was written by that start
KEEP_DAYS = 30                                  # starts and down intervals older than this are dropped from the record
HOST_STOP = "interrupted-by-host"               # the code of the error event `lastevent` makes of a host stop (`scrub.fail_kind`: `restart`)
CANVAS_CONTAINER = os.environ.get("CANVAS_CONTAINER", "agent-canvas")
_ERROR_KINDS = ("ConversationErrorEvent", "AgentErrorEvent", "ServerErrorEvent")
_NOISE = ("conversationstateupdateevent", "hookexecutionevent")
_CACHE = {"path": None, "stamp": None, "record": {}}


def _record_path():
    named = os.environ.get("RIG_HOST_STOPS")
    if named:
        return named
    return STORE if os.path.exists(os.path.dirname(STORE)) else STORE_RO


def stamp_epoch(stamp):
    """Seconds since 1970 of a canvas or docker stamp (`2026-11-01T15:24:20.123Z`, naive UTC or with a Z), None when unreadable."""
    text =str(stamp or "").replace("Z", "").split("+")[0].split(".")[0]
    try:
        return float(calendar.timegm(time.strptime(text, "%Y-%m-%dT%H:%M:%S")))
    except ValueError:
        return None


def read_record(path=None):
    """The record as a dict (`starts`, `down`), re-read only when the file changed; `{}` when there is none or it cannot be read."""
    path = path or _record_path()
    try:
        stamp = os.stat(path).st_mtime
    except OSError:
        return {}
    if _CACHE["path"] == path and _CACHE["stamp"] == stamp:
        return _CACHE["record"]
    try:
        with open(path, encoding="utf-8") as handle:
            got = json.load(handle)
    except (OSError, ValueError):
        return {}
    got = got if isinstance(got, dict) else {}
    _CACHE.update(path=path, stamp=stamp, record=got)
    return got


def starts(record=None):
    """The canvas starts on record, oldest first (epoch seconds)."""
    record = read_record() if record is None else record
    return sorted(float(t) for t in record.get("starts") or [] if isinstance(t, (int, float)))


def down(record=None):
    """The intervals the host was down, `[(from, to)]` oldest first."""
    record = read_record() if record is None else record
    out = []
    for pair in record.get("down") or []:
        try:
            a, b = float(pair[0]), float(pair[1])
        except (TypeError, ValueError, IndexError):
            continue
        if b > a:
            out.append((a, b))
    return sorted(out)


def down_seconds(since, until, intervals=None):
    """Seconds of `[since, until]` the host was down."""
    intervals = down() if intervals is None else intervals
    return sum(max(0.0, min(b, until) - max(a, since)) for a, b in intervals)


def quiet_age(since, now=None, intervals=None):
    """Seconds since `since` (epoch) with the host's down time taken out: THE age of a silence. None for an unknown `since`."""
    if since is None:
        return None
    now = time.time() if now is None else now
    return max(0.0, now - float(since) - down_seconds(float(since), now, intervals))


def start_near(when, known=None, window=START_WINDOW):
    """The canvas start within `window` of `when` (either side), the nearest one; None when there is none."""
    if when is None:
        return None
    close = [s for s in (starts() if known is None else known) if abs(s - when) <= window]
    return min(close, key=lambda s: abs(s - when)) if close else None


def interrupted(events, known=None):
    """`(error_at, start)` when the room's end in `events` (a canvas event page, any order) was the host's: its newest `execution_status` is
    `error`, written at most `START_WINDOW` after a canvas start, its newest activity (an action, a message, an observation) is older than that
    start, and no error event of its own lies after that activity. None otherwise - including when the page does not reach the activity."""
    known = starts() if known is None else known
    if not known:
        return None
    rows = sorted((e for e in events or [] if isinstance(e, dict) and stamp_epoch(e.get("timestamp")) is not None),
                  key=lambda e: stamp_epoch(e.get("timestamp")), reverse=True)
    error_at = None
    for event in rows:
        kind = str(event.get("kind") or "")
        if kind.lower() in _NOISE:
            if kind == "ConversationStateUpdateEvent" and event.get("key") == "execution_status" and error_at is None:
                if event.get("value") != "error":
                    return None                                      # its newest state is not an error: nothing to read
                error_at = stamp_epoch(event.get("timestamp"))
            continue
        if error_at is None or kind in _ERROR_KINDS:
            return None                                              # no error state above it, or the room's own error ended it
        acted = stamp_epoch(event.get("timestamp"))
        hit = [s for s in known if acted < s <= error_at and error_at - s <= START_WINDOW]
        return (error_at, max(hit)) if hit else None
    return None


def fold_boots(record, boots=(), canvas_start=None, now=None):
    """The record with the journal's `boots` (`[(first, last)]` epoch seconds, any order) and the canvas container's `canvas_start` folded in:
    each boot's first entry is a start, each gap between a boot's last entry and the next boot's first is a down interval. Pure."""
    now = time.time() if now is None else now
    floor = now - KEEP_DAYS * 86400
    have = set(starts(record or {}))
    gaps = set(down(record or {}))
    ordered = sorted((float(a), float(b)) for a, b in boots or ())
    for first, _last in ordered:
        have.add(first)
    for (_a, last), (first, _b) in zip(ordered, ordered[1:]):
        if first > last:
            gaps.add((last, first))
    if canvas_start:
        have.add(float(canvas_start))
    return {"starts": sorted(t for t in have if t >= floor),
            "down": [list(pair) for pair in sorted(gaps) if pair[1] >= floor], "written": now}


def journal_boots(text):
    """`[(first, last)]` epoch seconds out of `journalctl --list-boots -o json`; `[]` when it does not parse."""
    try:
        rows = json.loads(text or "[]")
    except ValueError:
        return []
    out = []
    for row in rows if isinstance(rows, list) else []:
        try:
            out.append((float(row["first_entry"]) / 1e6, float(row["last_entry"]) / 1e6))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _host_run(argv):
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=30).stdout or ""
    except (OSError, subprocess.SubprocessError):
        return ""


def refresh(path=None, run=_host_run):
    """Read the host's boots and the canvas container's start, fold them into the record and write it. The one writer (canvas-lane-follow, on the
    devtools host). Returns the record written, or the old one when nothing could be read (nothing is written then)."""
    import rigcore.common.filestore as _fs
    path = path or os.environ.get("RIG_HOST_STOPS") or STORE
    old = read_record(path)
    boots = journal_boots(run(["journalctl", "--list-boots", "-o", "json", "--no-pager"]))
    canvas = stamp_epoch(run(["docker", "inspect", CANVAS_CONTAINER, "--format", "{{.State.StartedAt}}"]).strip())
    if not boots and canvas is None:
        return old
    fresh = fold_boots(old, boots, canvas)
    if fresh["starts"] != starts(old) or [tuple(p) for p in fresh["down"]] != down(old):
        _fs.write_json(path, fresh)
    return fresh


__all__ = ["CANVAS_CONTAINER", "HOST_STOP", "KEEP_DAYS", "START_WINDOW", "STORE", "STORE_RO", "down", "down_seconds", "interrupted", "stamp_epoch",
           "fold_boots", "journal_boots", "quiet_age", "read_record", "refresh", "start_near", "starts"]
