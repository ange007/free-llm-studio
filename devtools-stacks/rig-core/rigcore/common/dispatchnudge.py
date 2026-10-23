"""`rigcore.common.dispatchnudge` - a room ended, a merge landed: ask the host for one dispatcher pass NOW instead of at the
timer's next tick (docs/TASKS/rig-bridge-2026-09-27-a-room-that-ends-triggers-the-next-dispatch.md).

Three parts, one door:

  nudge(reason)    what an event calls (the bridge, goal-watch, the panel's own actions). Best effort and never blocking: from a
                   container it POSTs `/api/dash/dispatch-nudge` to the panel with the panel token, on a daemon thread; inside the
                   panel (`serve_nudges_here()` was called) it goes straight to `schedule_pass`. Anything missing - no panel address, no token,
                   no answer - is a no-op: the timer is still there as the fallback, and a nudge only ever SHORTENS a wait.
  Nudger           the panel side. Coalesces: the first nudge fixes a due time (`DEBOUNCE_S` ahead, so the events of one ending -
                   the room, its review, its merge - become one pass), further nudges before it ride along. Two passes it started are
                   at least `SPACING_S` apart. When the due time comes it starts `rig-autodispatch.service` (`systemctl start
                   --no-block`) unless the timer is not active (the owner's off switch, or a ship in progress: a nudge must not
                   outvote it) or a pass is already running (it waits for it to end, up to `MAX_WAIT_S`, because that pass may have
                   read the rooms before this seat freed; a start on a running oneshot unit is a no-op).
  take_nudge_note(state_dir)  what the dispatcher calls first thing: the reasons the panel left in `nudge.json`, consumed, so the pass's
                   journal says why it ran now.

It decides nothing: the pass that starts is the ordinary one, and its room limit, holds, parks, quiet hours, project locks, failure
breaker and one-dispatch-per-run all still apply. The unit is a oneshot, so two passes never overlap.
"""
import atexit
import json
import os
import re
import subprocess
import threading
import time
import urllib.request

import rigcore.common.config as _config
import rigcore.common.filestore as _fs
import rigcore.common.waits as _waits
from rigcore import common as _common

SERVICE = os.environ.get("NUDGE_SERVICE", "rig-autodispatch.service")
TIMER = os.environ.get("NUDGE_TIMER", "rig-autodispatch.timer")
STATE_DIR = os.environ.get("AUTODISPATCH_STATE", "/var/lib/rig-autodispatch")
FILE = "nudge.json"

DEBOUNCE_S = float(os.environ.get("NUDGE_DEBOUNCE_S", str(_waits.NUDGE_DEBOUNCE_S)))        # the events of one ending arrive within seconds of each other
SPACING_S = float(os.environ.get("NUDGE_SPACING_S", str(_waits.NUDGE_SPACING_S)))          # two passes this module started are never closer than this
BUSY_RECHECK_S = float(os.environ.get("NUDGE_BUSY_RECHECK_S", str(_waits.NUDGE_BUSY_RECHECK_S)))  # how often it asks whether the running pass has ended
MAX_WAIT_S = float(os.environ.get("NUDGE_MAX_WAIT_S", str(_waits.NUDGE_MAX_WAIT_S)))       # past this a nudge is dropped; the timer is the fallback
POST_TIMEOUT_S = 5
REASONS_KEPT = 6
STALE_S = _waits.NUDGE_STALE_S                                                       # a nudge file older than this was never consumed in time: said, not trusted

_LOCAL = [False]
_FAILED_AT = [0.0]
_POSTS = []                  # the posts in flight: a short-lived process (a goal-watch job) must not exit under one


def _drain():
    """At exit, wait for the posts still in flight (each is bounded by `POST_TIMEOUT_S`): a daemon thread dies with its process."""
    for poster in list(_POSTS):
        poster.join(POST_TIMEOUT_S + 1)


atexit.register(_drain)


def clean_reason(reason):
    """A reason as one short line of plain words: no control characters, no secret-shaped long tokens."""
    text = re.sub(r"[^\w .:/()+,-]", " ", str(reason or "")).strip()
    text = re.sub(r"\s+", " ", text)
    return re.sub(r"[A-Za-z0-9_-]{32,}", "<id>", text)[:80] or "unspecified"


class Nudger:
    """Coalesces requests and starts the dispatcher unit. `run(argv) -> (rc, stdout)` and `clock()` are replaceable, so the rules are
    testable without a thread, a systemd or a sleep: `schedule` records, `fire` acts when `due_in()` says it is time."""

    def __init__(self, run=None, clock=time.time, state_dir=None, debounce_s=None, spacing_s=None, busy_recheck_s=None, max_wait_s=None,
                 say=None):
        self.run = run or self._systemctl
        self.clock = clock
        self.state_dir = state_dir or STATE_DIR
        self.debounce_s = DEBOUNCE_S if debounce_s is None else debounce_s
        self.spacing_s = SPACING_S if spacing_s is None else spacing_s
        self.busy_recheck_s = BUSY_RECHECK_S if busy_recheck_s is None else busy_recheck_s
        self.max_wait_s = MAX_WAIT_S if max_wait_s is None else max_wait_s
        self.say = say or (lambda text: _common.log("dispatch-nudge:", text))
        self.cond = threading.Condition()
        self.pending = None          # {"due": epoch, "first": epoch, "reasons": [str]}
        self.last_start = 0.0
        self.started = 0
        self.thread = None

    @staticmethod
    def _systemctl(argv):
        try:
            done = subprocess.run(["systemctl"] + list(argv), capture_output=True, text=True, timeout=30)
            return done.returncode, (done.stdout or "").strip()
        except Exception as error:                                # noqa: BLE001
            return 1, str(error)[:120]

    def schedule(self, reason):
        """Record one wish for a pass. Returns the seconds until it is due. The first wish of a window fixes the due time, later ones
        join it (the due time never moves later, so a steady trickle cannot postpone the pass forever)."""
        reason = clean_reason(reason)
        with self.cond:
            now = self.clock()
            if self.pending is None:
                self.pending = {"first": now, "due": max(now + self.debounce_s, self.last_start + self.spacing_s), "reasons": []}
            if reason not in self.pending["reasons"] and len(self.pending["reasons"]) < REASONS_KEPT:
                self.pending["reasons"].append(reason)
            self.cond.notify_all()
            return max(0.0, self.pending["due"] - now)

    def due_in(self):
        """Seconds until the pending pass is due (0: now), or None when nothing is wanted."""
        with self.cond:
            return None if self.pending is None else max(0.0, self.pending["due"] - self.clock())

    def fire(self):
        """Act on the pending wish if it is due. Returns what happened: "idle", "wait", "started", "timer-off", "dropped" or "failed"."""
        with self.cond:
            pending = self.pending
            now = self.clock()
            if pending is None:
                return "idle"
            if now < pending["due"]:
                return "wait"
        rc, state = self.run(["is-active", TIMER])
        if state != "active":
            with self.cond:
                self.pending = None
            self.say("dropped (%s): %s is %s - the timer is off on purpose or a ship is in progress" % (", ".join(pending["reasons"]), TIMER, state or "unknown"))
            return "timer-off"
        rc, state = self.run(["is-active", SERVICE])
        if state in ("active", "activating", "reloading", "deactivating"):
            with self.cond:
                if now - pending["first"] > self.max_wait_s:
                    self.pending = None
                    self.say("dropped (%s): a pass was still running after %d s; the timer is the fallback" % (", ".join(pending["reasons"]), self.max_wait_s))
                    return "dropped"
                pending["due"] = now + self.busy_recheck_s
            return "wait"
        reasons = pending["reasons"]
        self.leave(reasons, pending["first"])
        rc, out = self.run(["start", "--no-block", SERVICE])
        with self.cond:
            self.pending = None
            if rc == 0:
                self.last_start = self.clock()
                self.started += 1
        if rc != 0:
            try:
                os.unlink(os.path.join(self.state_dir, FILE))          # a note for a pass that was never started would mislabel the next tick
            except OSError:
                pass
            self.say("could not start %s: %s" % (SERVICE, out[:120]))
            return "failed"
        self.say("started %s: %s" % (SERVICE, ", ".join(reasons)))
        return "started"

    def leave(self, reasons, first):
        """The note the dispatcher reads (`take_nudge_note`): why this pass runs now. Written before the start, so the pass finds it."""
        try:
            _fs.write_json(os.path.join(self.state_dir, FILE),
                           {"at": round(self.clock(), 3), "first": round(first, 3), "reasons": list(reasons)}, keep=False)
        except OSError as error:
            self.say("note not left: %s" % str(error)[:100])

    def loop(self):
        """The worker: sleep until something is due, then `fire`. Never raises."""
        while True:
            try:
                with self.cond:
                    wait = None if self.pending is None else max(0.0, self.pending["due"] - self.clock())
                    if wait is None or wait > 0:
                        self.cond.wait(timeout=wait)
                        continue
                self.fire()
            except Exception as error:                            # noqa: BLE001
                self.say("worker: %s" % str(error)[:120])
                time.sleep(5)

    def ensure_thread(self):
        with self.cond:
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self.loop, name="dispatch-nudge", daemon=True)
                self.thread.start()


_NUDGER = [None]


def nudger():
    if _NUDGER[0] is None:
        _NUDGER[0] = Nudger()
    return _NUDGER[0]


def serve_nudges_here():
    """Called once by the process that owns the unit (the panel): `nudge()` then schedules directly instead of posting to itself."""
    _LOCAL[0] = True


def schedule_pass(reason):
    """The panel side of a nudge: record it and make sure the worker runs. Returns the seconds until the pass is due."""
    n = nudger()
    due = n.schedule(reason)
    n.ensure_thread()
    return due


def nudge_action(data):
    """`POST /api/dash/dispatch-nudge` (the bridge, goal-watch): body `{"reason": str}`. Answers `(body, status)`."""
    due = schedule_pass((data or {}).get("reason"))
    return {"ok": True, "due_in": round(due, 1)}, 200


def _post(url, token, reason):
    try:
        request = urllib.request.Request(url.rstrip("/") + "/api/dash/dispatch-nudge", data=json.dumps({"reason": reason}).encode("utf-8"),
                                         method="POST", headers={"Content-Type": "application/json", "X-Panel-Token": token})
        with urllib.request.urlopen(request, timeout=POST_TIMEOUT_S) as response:
            response.read(256)
    except Exception as error:                                    # noqa: BLE001 - a nudge is a convenience; the timer still runs
        now = time.time()
        if now - _FAILED_AT[0] > 300:                             # said once per five minutes, not once per event
            _FAILED_AT[0] = now
            _common.log("dispatch-nudge:", "the panel did not take it (%s); the timer will pick the work up" % str(error)[:100])


def nudge(reason):
    """A seat or a lock may just have been freed (a room ended, a merge landed, a room was deleted, requeued or abandoned): ask for one
    dispatcher pass soon. Never raises, never waits on the network. True when the request was handed on."""
    try:
        reason = clean_reason(reason)
        if _LOCAL[0]:
            schedule_pass(reason)
            return True
        url = _config.PANEL_BASE_URL
        if not url:
            return False
        try:
            with open(_config.PANEL_TOKEN_FILE, encoding="utf-8") as handle:
                token = handle.read().strip()
        except OSError:
            token = ""
        if not token:
            return False
        poster = threading.Thread(target=_post, args=(url, token, reason), name="dispatch-nudge-post", daemon=True)
        poster.start()
        _POSTS[:] = [t for t in _POSTS if t.is_alive()] + [poster]
        return True
    except Exception:                                             # noqa: BLE001
        return False


def take_nudge_note(state_dir=None, now=None):
    """The dispatcher's side: read and consume the note the panel left. Returns a one-line sentence for the journal, or "" when no
    pass was asked for (a timer tick or a manual run). A note older than `STALE_S` is consumed and said to be stale."""
    path = os.path.join(state_dir or STATE_DIR, FILE)
    note = _fs.read_json(path, None, dict)
    try:
        os.unlink(path)
    except OSError:
        pass
    if not isinstance(note, dict):
        return ""
    now = time.time() if now is None else now
    age = max(0, int(now - float(note.get("first") or note.get("at") or now)))
    reasons = ", ".join(str(r) for r in (note.get("reasons") or [])[:REASONS_KEPT]) or "unspecified"
    if now - float(note.get("at") or now) > STALE_S:
        return "triggered by: a stale nudge (%s, %d min old) - treated as a timer tick" % (reasons, age // 60)
    return "triggered by: %s (first asked %d s ago)" % (reasons, age)


__all__ = ["Nudger", "clean_reason", "nudge", "nudge_action", "nudger", "schedule_pass", "serve_nudges_here", "take_nudge_note"]
