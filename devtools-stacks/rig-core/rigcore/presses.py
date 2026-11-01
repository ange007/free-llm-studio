"""`rigcore.presses` - the owner's mailbox served as it is written: one worker thread in the bridge, a lane per file.

The panel leaves `reviews/<cid>.decision.json` (and `.ask.json`, `.confirm.json`, `.reviewer.json`, a note `<cid>.json`); `decide.take_reviews`
carries one file out. `serve_forever` scans the folder every `SCAN_S` (a listdir: the stdlib has no inotify, and 2 s is well inside the 10 s a
press may wait) and wakes at once when a lane ends. A file starts in its own thread as soon as its keys are free: its room (two files of one
room never run at once) and, for a decision, each of its projects (one project's merges in press order, different projects side by side).
At most `LANES` presses run at once and the notes have `NOTE_LANES` of their own, so a press never queues behind a retried note nor a note
behind a merge. A file put back (its room cannot take it yet) is looked at again after `RETRY_S`, or as soon as something new is posted to it. The claim (`common.mailbox`, a
rename) is what the card reads as taken (`panel.decisions`). 2026-10-31: four merges pressed at once landed 4-8 min apart, one at a time.
"""
import os
import threading
import time

from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.mailbox as _mailbox
from rigcore import admission as _admission
from rigcore import decide as _decide
from rigcore import records as _records

SCAN_S = 2.0
RETRY_S = 10                    # a press put back (its room cannot take it yet) is looked at again after this long
NOTE_RETRY_S = 60               # a note put back waits for a lane: asked again on the lane-free signal (`FREE_PROBE_S`), or after this long
FREE_PROBE_S = 10               # how often the lane-free signal is read while a note waits
LANES = max(1, int(os.environ.get("RIG_PRESS_LANES") or 2))
NOTE_LANES = 1                  # the notes go one at a time, as they always did
PRESSES = (".decision.json", ".ask.json", ".confirm.json", ".reviewer.json")     # the owner's acts on a card: first in line


def is_press(name):
    return name.endswith(PRESSES)


def keys_of(name, goal_of=None):
    """What a file must hold alone while it runs: `room:<cid>`, and for a decision `project:<p>` for each of the room's projects."""
    cid = name.split(".", 1)[0]
    keys = {"room:" + cid}
    if name.endswith(".decision.json"):
        try:
            row = (goal_of or _records.recall_goal)(cid) or {}
        except Exception:                                         # noqa: BLE001 - an unreadable record: the room alone
            row = {}
        keys |= {"project:" + p for p in _records.row_projects(row)}
    return keys


class Lanes:
    """The scheduler: `pump` starts what may start, a finished file frees its keys and wakes `serve`. `take(name)` carries one file out."""

    def __init__(self, review_dir, take=None, lanes=None, keys=keys_of, clock=time.time, lane_free=None):
        self.dir, self.lanes, self.keys, self.clock = review_dir, LANES if lanes is None else lanes, keys, clock
        self.take = take or (lambda name: _decide.take_reviews([name]))
        self.lane_free = lane_free or _admission.lane_free      # `(room ids) -> bool`: a lane is free, or one of those rooms holds one
        self.cond = threading.Condition()
        self.busy = {}                          # name -> its keys, while its thread runs
        self.later = {}                         # name -> (not before, mtime): put back, not asked again before then unless it changed
        self.back = {}                          # name -> (when, mtime): the last put-back; "taken after N s" counts from it, not from the file's time
        self.probed = 0.0                       # when the lane-free signal was last read
        self.was_free = False                   # ...and what it said: the notes are woken on the change to free, not on every read
        self._keys = {}                         # name -> (mtime, keys): a waiting file's record is read once, not every scan
        self.woke = False                       # a lane ended since the last pump: no wait

    def _mtime(self, name):
        try:
            return os.path.getmtime(os.path.join(self.dir, name))
        except OSError:
            return None

    def _keys_for(self, name, mtime):
        got = self._keys.get(name)
        if not got or got[0] != mtime:
            got = self._keys[name] = (mtime, self.keys(name))
        return got[1]

    def _lane_signal(self, names, stamps):
        """A note put back waits for a lane, quietly: it is asked again when the lane-free signal turns on (a lane is free, or its own room holds
        one - the owner-start queue served it) and otherwise only after `NOTE_RETRY_S`. The signal is read every `FREE_PROBE_S` while one waits."""
        now = self.clock()
        waiting = [n for n in names if not is_press(n) and n in self.later and now < self.later[n][0] and self.later[n][1] == stamps[n]]
        if not waiting or now - self.probed < FREE_PROBE_S:
            return
        self.probed = now
        try:
            free = bool(self.lane_free({n.split(".", 1)[0] for n in waiting}))
        except Exception:                                         # noqa: BLE001 - an unreadable signal wakes nobody: the recheck stands
            free = False
        if free and not self.was_free:
            with self.cond:
                for n in waiting:
                    self.later.pop(n, None)
        self.was_free = free

    def pump(self):
        """Start every waiting file whose keys are free, presses first and each class in press order. The names started."""
        names = _mailbox.waiting(self.dir)
        stamps = {n: self._mtime(n) for n in names}
        names = sorted((n for n in names if stamps[n] is not None), key=lambda n: (not is_press(n), stamps[n], n))
        self._lane_signal(names, stamps)
        started = []
        with self.cond:
            for gone in set(self._keys) - set(names):
                self._keys.pop(gone, None)
                self.back.pop(gone, None)
            held = set().union(*self.busy.values()) if self.busy else set()
            running = {True: sum(map(is_press, self.busy)), False: sum(not is_press(n) for n in self.busy)}
            for name in names:
                press = is_press(name)
                if name in self.busy or running[press] >= (self.lanes if press else NOTE_LANES):
                    continue
                later = self.later.get(name)
                if later and self.clock() < later[0] and later[1] == stamps[name]:
                    continue
                keys = self._keys_for(name, stamps[name])
                if keys & held:
                    held |= keys                # a later file of the same project waits behind this one: press order
                    continue
                self.busy[name] = keys
                running[press] += 1
                held |= keys
                started.append(name)
        for name in started:
            put_back = self.back.pop(name, None)
            since = put_back[0] if put_back and put_back[1] == stamps[name] else stamps[name]      # counted from the last put-back, not from the file's time
            _common.log("presses:", "%s taken after %d s (%d running)" % (name, max(0, self.clock() - since), len(self.busy)))
            threading.Thread(target=self._run, args=(name, stamps[name]), daemon=True).start()
        return started

    def _run(self, name, posted):
        try:
            self.take(name)
        except Exception as e:                                    # noqa: BLE001 - take_reviews guards its own files; this is the lane's
            _common.log("presses:", "%s: %s" % (name, str(e)[:160]))
        finally:
            mtime = self._mtime(name)
            with self.cond:
                self.busy.pop(name, None)
                if mtime is not None and mtime == posted:      # put back as it was (a rename keeps the time): not before RETRY_S (a note: NOTE_RETRY_S)
                    self.later[name] = (self.clock() + (RETRY_S if is_press(name) else NOTE_RETRY_S), mtime)
                    self.back[name] = (self.clock(), mtime)
                else:                                          # done, or something new was posted meanwhile: due now
                    self.later.pop(name, None)
                    self.back.pop(name, None)
                self.woke = True
                self.cond.notify_all()

    def serve(self, rounds=None):
        """Pump, then wait for a lane to end or `SCAN_S`; forever, or `rounds` times (tests)."""
        while rounds is None or rounds > 0:
            try:
                self.pump()
            except Exception as e:                                # noqa: BLE001
                _common.log("presses:", "scan failed - %s" % str(e)[:160])
            with self.cond:
                if not self.woke:
                    self.cond.wait(SCAN_S)
                self.woke = False
            if rounds is not None:
                rounds -= 1


def serve_forever():
    """The bridge's mailbox worker (`loop.start_work_loops`). A claim left at start is a process that died: put back first."""
    back = _mailbox.recover(_config.REVIEW_DIR)
    if back:
        _common.log("presses:", "put back %d file(s) a dead process had taken: %s" % (len(back), ", ".join(back)[:200]))
    Lanes(_config.REVIEW_DIR).serve()


__all__ = ["FREE_PROBE_S", "LANES", "Lanes", "NOTE_LANES", "NOTE_RETRY_S", "PRESSES", "RETRY_S", "SCAN_S", "is_press", "keys_of", "serve_forever"]
