"""`rigcore.loop` - what the bridge process runs: the events loop, the webhook listener, the auto-merge thread and `main`.

`events_loop` is one cycle, forever: `_fast_passes` (state, reviewers, sweeps, conflict resolvers, cards), a wait for the
webhook, `_slow_passes` (orphans, forgotten records, outbox, spool), then `_poll_bindings`, which walks every binding and every
room supervised without one and runs `_poll_one` on each. A binding's turn is a fixed order of named phases over a `_Poll`:
`_read_events`, `_read_fresh`, `_watch_tool_errors`, `_relay_to_topic`, `_read_status`, `_watch_run`, `_settle_turn`,
`_push_finished_turn`, `_offer_decisions`, `_kick_watchdog`, `_close_finished_turn`, `_recover_failed`, `_save_cursor`. Each
phase keeps its own guard (`_guard` logs what a pass raised and the cycle goes on), as the one long function did.

`adopt_rooms` and `supervised_rooms` bring rooms no topic watches under supervision, `hook_server` and `hook_touch` take the
canvas's webhooks, `wake_watcher` marks a room due for goal-watch, `poll_backoff` says when a binding is read next.

Layer 13, the top of the package: `bridge.py` is the entry point that wires it up.
"""
import json
import threading
import time
import traceback
from datetime import datetime, timedelta

from rigcore import admission as _admission
from rigcore import canvas as _canvas
from rigcore import cards as _cards
from rigcore import common as _common
import rigcore.common.actionbudget as _actions
import rigcore.common.backend as _backend
import rigcore.common.config as _config
import rigcore.common.dispatchnudge as _dispatchnudge
import rigcore.common.due as _due
import rigcore.common.hooks as _hooks
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.places as _places
import rigcore.common.state as _state
import rigcore.common.text as _text
from rigcore import decide as _decide
import rigcore.gate.tests as _tests
import rigcore.gate.tree as _tree
from rigcore import handover as _handover
from rigcore import lanes as _lanes
import rigcore.merge.conflicts as _conflicts
import rigcore.merge.policy as _policy
from rigcore import notify as _notify
from rigcore import presses as _presses
from rigcore import records as _records
import rigcore.review.parkhold as _parkhold
import rigcore.review.claim as _revclaim
import rigcore.review.landing as _revlanding
import rigcore.review.watch as _revwatch
import rigcore.review.watchdog as _revwatchdog
import rigcore.review.sweeps as _sweeps
from rigcore import room as _room
import rigcore.supervise.needtools as _needtools
import rigcore.supervise.nudges as _nudges
import rigcore.supervise.reviewpace as _reviewpace
import rigcore.supervise.stall as _stall
import rigcore.supervise.testloop as _testloop
import rigcore.telegram.ask as _ask
import rigcore.telegram.media as _media
import rigcore.telegram.poller as _poller
import rigcore.telegram.stream as _stream
import rigcore.telegram.topicgc as _topicgc
import rigcore.telegram.topicicons as _topicicons
import rigcore.telegram.topics as _topics
import rigcore.telegram.transport as _transport


_ROOMS_DUE = [0.0]

_ROOMS_BORN = time.time()


def _room_ts(stamp, back=0.0):
    """A canvas timestamp (or now) minus `back` seconds, in the form the event cursor uses."""
    when = None
    if stamp:
        try:
            when = datetime.fromisoformat(str(stamp).replace("Z", "").split("+")[0])
        except ValueError:
            when = None
    when = when or datetime.utcnow()
    return (when - timedelta(seconds=back)).isoformat()


def _room_age(stamp):
    try:
        when = datetime.fromisoformat(str(stamp).replace("Z", "").split("+")[0])
    except (TypeError, ValueError):
        return None
    return (datetime.utcnow() - when).total_seconds()


def adopt_rooms():
    """Bring every room of ours that no topic watches under supervision; let go of the ones that ended."""
    items = _places.every_room(lambda params: _canvas.oh_get("/conversations/search", **params))     # every room, fresh: one past the first page is still ours
    bound = _poller.bound_conversation_ids()
    listed, changed = {}, []
    with _state.LOCK:
        rooms = _state.STATE.setdefault("rooms", {})
        watched = {str((v or {}).get("conversation_id") or ""): k for k, v in rooms.items()}
    for item in (items or []):
        cid = str(item.get("id") or "")
        if not cid:
            continue
        listed[cid] = item
        tags = item.get("tags") if isinstance(item.get("tags"), dict) else {}
        status = str(item.get("execution_status") or "")
        key = watched.get(cid)
        if status == "running" and tags.get("reviewof"):
            try:                          # a reviewer is no supervised room, so the fail-closed pass never saw it: ask here (2026-10-14)
                _tree.fail_closed_child(cid, tags.get("reviewof"))
            except Exception as e:                                # noqa: BLE001
                _common.log("fail-closed:", str(e)[:140])
        if cid in bound or item.get("parent_conversation_id") or tags.get("reviewof"):
            if key:
                changed.append(("drop", key, "a topic watches it now" if cid in bound else "not a room"))
            continue
        row = _records.recall_goal(cid) or {}
        ours = bool(row.get("objective") or row.get("branch") or tags.get("source") == "panel-dispatch"
                    or tags.get("branch"))
        if not ours or row.get("review_of") or row.get("conflict_of"):
            continue
        if _mergetruth.is_merged(row) or row.get("handed_over"):
            if key:
                changed.append(("drop", key, "merged" if _mergetruth.is_merged(row) else "handed over"))
            continue
        stamp = item.get("updated_at") or item.get("created_at")
        if key:
            idle = _room_age(stamp)
            if status == "finished" and idle is not None and idle > _config.ROOM_IDLE_DROP:
                changed.append(("drop", key, "finished, untouched for %d h" % int(idle // 3600)))
            continue
        idle = _room_age(stamp)
        if status == "finished" and idle is not None and idle > _config.ROOM_IDLE_DROP:
            continue                                  # the drop rule above would let it go on the next pass: adopting it is the flap
        born = _room_age(item.get("created_at"))
        new_here =born is not None and born < time.time() - _ROOMS_BORN
        errored = status in ("error", "stuck") and (_room_age(stamp) or 1e9) < _config.ROOM_ERROR_FRESH
        if status == "running":
            since = _room_ts(None, 120)
        elif errored:
            since = _room_ts(stamp, 300)
        elif new_here:
            since = _room_ts(item.get("created_at"), 1)
        else:
            continue                                  # found already finished: goal-watch owns its ending
        projects = _records.row_projects(row) or [p for p in str(tags.get("projects") or tags.get("project") or "")
                                         .split(",") if p]
        entry = {"conversation_id": cid, "last_ts": since, "named": True,
                 "backend": "canvas" if "canvas" in _config.BACKENDS else _config.DEFAULT_BACKEND,
                 "projects": projects, "adopted": datetime.utcnow().isoformat() + "Z",
                 "title": " ".join(str(tags.get("task") or row.get("title") or item.get("title") or "").split())[:120],
                 "why": status if status in ("running", "error", "stuck") else "new"}
        changed.append(("add", _config.ROOM_CHAT + ":" + cid, entry))
    for cid, key in watched.items():
        if cid and cid not in listed and len(listed) < 100:
            changed.append(("drop", key, "the canvas no longer lists it"))
    if not changed:
        return 0
    with _state.LOCK:
        rooms = _state.STATE.setdefault("rooms", {})
        for what, key, arg in changed:
            if what == "add":
                rooms[key] = arg
            else:
                rooms.pop(key, None)
        _state.save_state(_state.STATE)
    for what, key, arg in changed:
        if what == "add":
            _common.log("кімнати:", "%s під наглядом без топіка (%s, %s)" % (key[5:13], arg["why"], arg["title"][:50]))
        else:
            _common.log("кімнати:", "%s: нагляд знято - %s" % (key[5:13], arg))
    return len(changed)


def supervised_rooms():
    """(key, entry) for every room supervised without a binding - refreshed from the canvas every 30 s."""
    now = time.time()
    if now >= _ROOMS_DUE[0]:
        _ROOMS_DUE[0] = now + _config.ROOMS_EVERY
        try:
            adopt_rooms()
        except Exception as e:                                    # noqa: BLE001
            _common.log("кімнати:", "список не прочитався: %s" % str(e)[:120])
    with _state.LOCK:
        return [(k, v) for k, v in (_state.STATE.get("rooms") or {}).items() if (v or {}).get("conversation_id")]


SPOOL = "/canvas/notify-spool"             # what `rig-notify --room/--task` on 109 leaves for the bridge to say (rigcore.notify.drain_spool)

# Who is at work right now: the interval grows with their number, so one conversation stays fast while five
# do not clog the server while the agents are busy with a step anyway.
_ACTIVE = set()

# Whom we are already asking: while the previous request is on its way, we do not send a second. Without this,
# slowness multiplied the requests instead of reducing them.
_IN_FLIGHT = set()

_LAST_EVENT = {}   # binding key -> when this binding last produced a new event
_QUIET_SINCE = {}  # binding key -> when it was first seen quiet in a state nothing moves (`SETTLED_STATES`); a new event or a working state clears it
SETTLED_STATES = _places.SETTLED_STATES


def settled_gap(quiet, base, cap):
    """How long until a room that has been quiet for `quiet` seconds in a settled state is polled again: half the quiet time, between `base` and `cap`."""
    return min(cap, max(base, quiet / 2.0))


def poll_backoff(key, status, fresh):
    """How long until this binding is polled again, counting quiet time as evidence.

    The status field is authoritative when it says something: running gets the short interval, finished the long one.
    When the server reports nothing — which is what our canvas does — the fallback used to be four seconds for ever.
    Now silence counts: five minutes without a new event and the binding is treated as done until something happens.
    """
    now = time.time()
    if status in ("running", "waiting_for_confirmation"):
        _ACTIVE.add(key)
    else:
        _ACTIVE.discard(key)
    busy = max(1, len(_ACTIVE))
    running_gap = max(_config.POLL_RUNNING, _config.POLL_PER_ACTIVE * busy)
    if fresh or status in ("running", "waiting_for_confirmation"):
        _QUIET_SINCE.pop(key, None)                       # it moved: the quiet clock starts over
    if fresh:
        _LAST_EVENT[key] = now
        return running_gap
    if status in ("running", "waiting_for_confirmation"):
        return running_gap
    if status in SETTLED_STATES:
        # Nothing moves it: a finished, errored, stuck or paused room is asked again after half the time it has been quiet (`settled_gap`),
        # not every POLL_DONE for ever - each ask is up to four pages of events, and a webhook wakes the room at once when something happens.
        return settled_gap(now - _QUIET_SINCE.setdefault(key, now), _config.POLL_DONE, _config.POLL_SETTLED_CAP)
    quiet = now - _LAST_EVENT.get(key, now)
    if quiet >= _config.QUIET_SECONDS:
        return _config.POLL_DONE
    return _config.POLL_IDLE


# The last seen state of each conversation: the watchdog's trigger must fire on a change, not on every poll of
# the same state.
_STATUS_SEEN = {}

_HOOKED = [0]                      # скільки партій подій прийняли - видно, чи вебхук живий

_HOOK_DROPPED = [0]                # скільки прийняли й відкинули, поки немає TG_BOT_TOKEN

# When each room last woke the watchdog - so that a batch of one room's events does not mark it ten times, and so that
# one room's wake-up never swallows another's.
_WATCH_WOKE = {}


def wake_watcher(why):
    """Ask for the room's pass right now: mark the room as due (`rigcore.common.due`), nothing more.

    The pipeline moves in steps, and otherwise each step waits for the next tick. goal-watch-run serves due rooms first
    in its next refill (the timer fires every 30 s), as one of its counted jobs. This used to start a `goal-watch.py`
    per waking room, holding only that room's lock: 525 in 24 h, up to ~40 at once, uncounted and invisible to
    goal-watch-quiesce. The first word of `why` is the room's id, whole or its first eight characters; none: the work
    no room owns, which every tick starts anyway.
    """
    who = str(why or "").split()[0] if why else ""
    if _due.wake_too_soon(_WATCH_WOKE, who, _handover.WATCH_DEBOUNCE):
        return False
    _due.mark_due(who)
    _common.log("наглядач:", "прохід за подією (%s): кімнату позначено до обслуговування" % why)
    return True


def hook_touch(cid, why):
    """Mark a conversation as having something new, and wake the loop.

    We reproduce nothing here: everything that turns an event into a card, a message or a run record lives in
    `events_loop`. A second implementation of the same would be a second set of bugs.
    """
    try:
        chat_id, thread = _notify.conv_target(cid)
    except Exception:                                            # noqa: BLE001
        chat_id, thread = None, None
    if chat_id is not None:
        _common.poll_now(_text.bkey(chat_id, thread))
    _common.wake_poller()

    # The turn is over — the watchdog decides next. But canvas must NOT be asked HERE: at this moment it is
    # waiting for this very handler's answer, and the request queues behind itself. Measured: a batch with one
    # real event hung for 30 s while an empty one answered instantly; after four attempts canvas dropped events
    # and clogged its pool, and from the chat that looked like hung conversations with no conclusions. The handler
    # answers at once, and the work goes into a thread.
    def _late_watch():
        try:
            status = str((_canvas.oh_get("/conversations/" + str(cid)) or {}).get("execution_status") or "")
            settled = status in ("running", "waiting_for_confirmation") and bool(
                (_records.recall_goal(str(cid)) or {}).get("settled_head"))
            if status in ("finished", "error", "idle") or settled:
                wake_watcher("%s %s" % (str(cid)[:8], status))
        except Exception:                                        # noqa: BLE001
            pass

    threading.Thread(target=_late_watch, daemon=True).start()
    _HOOKED[0] += 1
    # The first batch is an event in itself: it proves the path works. After that every fiftieth, so that this
    # stays visible without becoming a stream.
    if _HOOKED[0] == 1 or _HOOKED[0] % 50 == 0:
        _common.log("вебхук:", "партія %d (%s, розмова %s)" % (_HOOKED[0], why, str(cid)[:8]))


def hook_server():
    """The webhook listener: the docker network only, and only with the token."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _done(self, code=204):
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_POST(self):                                       # noqa: N802
            token = self.headers.get("X-Bridge-Token") or ""
            if _config.WEBHOOK_TOKEN and token != _config.WEBHOOK_TOKEN:
                self._done(403)
                return
            if not _config.TOKEN:
                # Listening is unconditional (see `main()`); acting on what arrives is not. With no
                # bot token there is no chat to tell and `events_loop` is not running, so the batch is
                # answered and dropped. Nothing is lost by dropping it: a hook says only "something
                # happened, go and read it" - the events themselves stay on the canvas, and the first
                # run that has a token reads them from there. What is saved is the four failed
                # attempts per event the canvas was paying.
                _HOOK_DROPPED[0] += 1
                if _HOOK_DROPPED[0] == 1 or _HOOK_DROPPED[0] % 200 == 0:
                    _common.log("вебхук:", "прийняв і відкинув %d партій — TG_BOT_TOKEN не заданий"
                                   % _HOOK_DROPPED[0])
                self._done()
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
            except Exception:                                    # noqa: BLE001
                self._done(400)
                return
            path = str(self.path or "")
            if path.startswith("/hook/events/"):
                cid = _text._dashed(path.rsplit("/", 1)[-1])
                hook_touch(cid, "події")
                self._done()
                return
            if path.startswith("/hook/conversations"):
                # A conversation's state: the fact of the change is what is useful here — the loop will read the details itself.
                cid = ""
                try:
                    body = json.loads(raw.decode("utf-8")) if raw else {}
                    if isinstance(body, list):
                        body = body[0] if body else {}
                    cid = str((body or {}).get("id") or "")
                except Exception:                                # noqa: BLE001
                    pass
                if cid:
                    hook_touch(cid, "стан")
                else:
                    _common.wake_poller()
                self._done()
                return
            self._done(404)

        def log_message(self, *_args):                           # noqa: N802
            return                                              # свій журнал, не чужий шум

    try:
        server = ThreadingHTTPServer(("0.0.0.0", _config.WEBHOOK_PORT), Handler)
    except Exception as e:                                       # noqa: BLE001
        _common.log("вебхук:", "слухач не піднявся на %d: %s" % (_config.WEBHOOK_PORT, str(e)[:90]))
        return
    _common.log("вебхук:", "слухаю порт %d%s" % (_config.WEBHOOK_PORT,
                                        "" if _config.WEBHOOK_TOKEN else " (БЕЗ токена - задай WEBHOOK_TOKEN)"))
    server.serve_forever()


AUTOMERGE_EVERY = 300                                             # five-minute sleep between passes cuts empty branch probes


def auto_merge_loop():
    """an-auto-merge-project-merges-a-rooms-branch-by-itself: schedule, run or cancel an automatic merge for
    whichever rooms belong to a project at that level - off everywhere else.

    Its own thread, not a step of `events_loop`: the pass asks each room's sandbox about its branch (up to
    60 s a call), and measured 2026-10-05 (py-spy, 48 samples over 4 min) the events loop sat in it the whole
    time - a panel "allow" waited 2 min to be read, and no waiting room was ever auto-confirmed.
    """
    while True:
        try:
            _decide.auto_merge_pass()
        except Exception as e:                                    # noqa: BLE001
            _common.log("автозлиття:", str(e)[:120])
        time.sleep(AUTOMERGE_EVERY)


TOPIC_PASSES_GAP = 60                                             # seconds between looks at the topics' own passes (each keeps its own, longer gap)


def topic_loop():
    """The topics of rooms: the one of a deleted room goes (`topicgc`), the icon of each follows its room's state (`topicicons`). Its own thread, not a
    step of `events_loop`: a cycle of that loop walks every binding and takes minutes, and an icon that changes a room's state ten minutes late says nothing."""
    while True:
        for label, call in (("topic-gc:", _topicgc.gc_tick), ("topic-icons:", _topicicons.icon_tick)):
            _guard(label, 120, call, say="pass failed: %s")
        time.sleep(TOPIC_PASSES_GAP)


def start_work_loops():
    """The events loop, the automatic merge and the owner's mailbox (`presses.serve_forever`: a lane per file, projects side by side), each
    in its own thread: a pressed "merge" never waits behind a gate run or another project's merge (2026-10-25, 2026-10-31)."""
    threading.Thread(target=events_loop, daemon=True).start()
    threading.Thread(target=auto_merge_loop, daemon=True).start()
    threading.Thread(target=topic_loop, daemon=True).start()
    threading.Thread(target=_presses.serve_forever, daemon=True).start()


def _guard(label, cut, call, *args, say="%s"):
    """One pass of the loop: whatever it raises is logged under `label` (`say` shapes the text, `cut` is its length) and the
    cycle goes on. The arguments are evaluated before the call, so a call whose arguments can raise goes in a `lambda`."""
    try:
        return call(*args)
    except Exception as e:                                    # noqa: BLE001
        _common.log(label, say % str(e)[:cut])


class _Poll:
    """One binding's read in one cycle: who it is, what was read, what its status was. The phases below hand it on."""

    def __init__(self, key, b):
        self.key, self.b = key, b
        self.room = _canvas.is_room_key(key)
        self.chat_id, self.thread = _text.split_bkey(key)
        self.cid, self.since = b.get("conversation_id"), b.get("last_ts")
        self.ids = (key, self.cid, self.chat_id, self.thread)      # the first four arguments of every nudge
        self.evs = self.hook_evs = self.fresh = self.batch = self.tool_events = ()
        self.newest = self.since
        self.status = None
        self.spoke = False


def events_loop():
    """The bridge's main cycle: the fast passes, a wait for the webhook, the slow passes, then every binding and supervised room."""
    while True:
        _fast_passes()
        # The automatic-merge pass runs in its own thread (`auto_merge_loop`), not here - see there.
        # We wait to be woken by a webhook, but no longer than the net allows: an event arrives milliseconds after
        # an action, and the timeout is left for what the webhook did not bring.
        _common._WAKE.wait(timeout=(_config.HOOK_IDLE if _HOOKED[0] else min(_config.POLL_SECONDS, _config.POLL_RUNNING)))
        _common._WAKE.clear()
        _slow_passes()
        try:
            _poll_bindings()
        except Exception:
            _common.log("events loop:", traceback.format_exc()[-500:])
        finally:
            # The mark has to be cleared even after a failure: otherwise the conversation stays "on its way" forever
            # and is never polled again.
            _IN_FLIGHT.clear()


# ---------------------------------------------------------------- the passes that belong to no one conversation


def _fast_passes():
    """State, reviewers, sweeps, conflict resolvers and cards: the work that does not wait for a conversation."""
    # The review page leaves files in the bridge's directory — we collect them in the same cycle as the events.
    # First pick up what others wrote: a topic created by the watchdog otherwise stays invisible, and
    # everything meant for it flies into the group's root.
    _guard("стан:", 100, _state.refresh_state)
    # The panel's decisions are carried out by `presses.serve_forever`, in their own threads.
    # The reviewers' work goes into their tasks' topics: otherwise a review looks like silence.
    _guard("рев'ю:", 100, _revwatch.follow_reviewers, say="трансляція: %s")
    # A reviewer has no topic, so the loop never walked it: it gets the budget rungs and the repeated-test advice of a work room here
    # (rig-review-2026-10-18: reviewer 180df90e used 80 of 80 steps on tests and never submitted).
    _guard("review pace:", 100, _reviewpace.pace_reviewers, say="the reviewer pace pass failed: %s")
    # rig-canvas-25: the verdict itself - follow_reviewers only relays tool-call events into
    # the task's topic while a reviewer is still reading; nothing before this collected the
    # answer once it finished.
    _guard("рев'ю:", 100, _revlanding.collect_reviewer_verdicts, say="вердикт не зібрав: %s")
    # rig-bridge-2026-09-27-old-changes-verdicts-never-loop: a `changes` verdict recorded before
    # the fix loop existed sits still forever otherwise - collect_reviewer_verdicts() above only
    # ever acts on a *new* verdict. Gated to once at start and hourly inside the call itself, so
    # this fast poll (every few seconds while a room runs) does not repeat it that often.
    _guard("правки:", 120, _sweeps.maybe_sweep_stale_changes_verdicts, say="розгортка не пройшла: %s")
    # A red gate's round that waits for a place gets the first one: asked every few minutes while one is due, not hourly (the dispatcher, nudged when a
    # room ends, took every lane that freed before the hourly sweep came - 2026-11-21).
    _guard("правки:", 120, _sweeps.maybe_sweep_red_gate_places, say="місця для раундів червоних гейтів не прочитались: %s")
    # A change in a main tree that nobody can be named for, days old: said once, patch saved, nothing deleted.
    _guard("dirt:", 120, _sweeps.maybe_sweep_unknown_dirt, say="розгортка не пройшла: %s")
    # rig-bridge-2026-09-29-a-fix-that-failed-once-goes-to-a-smarter-model (second half): a room
    # that gave up within its first ~30 calls, with zero commits, gets one push on a stronger lane
    # instead of sitting there. Same once-an-hour gate as the sweep just above.
    _guard("здався рано:", 120, _sweeps.maybe_sweep_gave_up_early, say="розгортка не пройшла: %s")
    # rig-bridge-2026-09-29 (operator addendum, item 3b): a branch whose head moved past its
    # measured run sat stale forever otherwise. Same once-an-hour gate as the sweeps just above.
    _guard("прогін:", 120, _sweeps.maybe_sweep_stale_runs, say="перегейт-розгортка не пройшла: %s")
    # A task parked for the owner stops spending: a room still running on it is paused (not abandoned), the card says why.
    _guard("park:", 120, _parkhold.maybe_sweep_parked_rooms, say="the parked-rooms sweep failed: %s")
    _guard("resume:", 60, _parkhold.maybe_resume_expired_pauses, say="the resume sweep failed: %s")
    # a-reviewer-is-created-idle-and-never-runs: an `idle`/`error`'d reviewer that
    # collect_reviewer_verdicts() cannot see as terminal (it only knows `finished`) is retried once,
    # then dropped, freeing the parent's `review_cid` for another attempt.
    _guard("рев'ю:", 100, _revwatchdog.reviewer_watchdog, say="вартовий не пройшов: %s")
    # rig-bridge-62: a conflict resolver is also created with no_topic=True and is invisible to
    # the per-binding poll loop for the same reason a reviewer is - this is its own collector.
    _guard("конфлікт:", 100, _conflicts.collect_conflict_resolutions, say="пропозицію не зібрав: %s")
    # a-room-ends-with-a-card-the-owner-can-open: merge check, preview build / removal / expiry.
    _guard("картка:", 120, _cards.drive_cards)


def _slow_passes():
    """What runs once per wake-up: orphans, forgotten records, the outbox and the spool."""
    # A conversation created past the bridge (from the canvas web interface or by a script) works fine and is
    # visible to nobody here. Saying so is cheap; binding it ourselves would mean guessing the topic.
    _guard("orphans:", 140, _poller.announce_orphans)
    # A room the canvas has forgotten is dropped by us, not by a restart: see `sweep_gone_records`
    # for the five-day, 14,784-request measurement and for which process was really asking.
    _guard("записи:", 140, _records.sweep_gone_records)
    # rig-bridge-2026-09-27-a-lane-wait-outlives-its-own-hour: the companion leak
    # `sweep_gone_records()` does not reach - a `lane_wait` row for a room nothing here polls
    # any more, so its own already-agreed hour is never actually applied.
    _guard("lane wait:", 140, _lanes.reap_stale_lane_waits)
    # The files an agent put into its outbox reach whichever topic is working now: describing a screenshot
    # costs more than sending it, and the user cannot open a file from the sandbox.
    _guard("outbox:", 140, _drain_outbox)
    # What the host scripts have to say about a room or a task (rig-notify --room/--task): into that task's topic.
    _guard("spool:", 140, _drain_spool)


def _drain_outbox():
    if _media.outbox_has_files():
        sent = _media.drain_outbox()
        if sent:
            _common.log("outbox: надіслано %d файл(ів)" % sent)


def _drain_spool():
    said = _notify.drain_spool(SPOOL)
    if said:
        _common.log("spool: сказано %d сповіщень" % said)


# ---------------------------------------------------------------- one cycle over the bindings and the supervised rooms


def _poll_bindings():
    with _state.LOCK:
        items = _records.binding_rows()
    if items:
        _guard("budget watch:", 140, _lanes.budget_watch)
    # rig-bridge-2026-09-24: every room is supervised, bound to a topic or not.
    try:
        items = items + supervised_rooms()
    except Exception as e:                                # noqa: BLE001
        _common.log("кімнати:", str(e)[:140])
    for key, b in items:
        # one cycle walks bindings from both backends
        _backend.use_backend(b.get("backend") or _config.DEFAULT_BACKEND)
        # a finished conversation does not need the same attention as a working one
        # While this conversation's previous request is on its way, we do not send a second: otherwise
        # slowness multiplies simultaneous requests and slows the server further, until the chat falls silent.
        if key in _IN_FLIGHT:
            continue
        if time.time() < _common._DUE.get(key, 0.0):
            continue
        _IN_FLIGHT.add(key)
        p = _Poll(key, b)
        if not p.cid:
            continue          # topic remembers its backend and preferences, has no conversation
        if _read_events(p):
            _poll_one(p)


def _poll_one(p):
    """Everything one binding's cycle does once its events are read, in the order it has always run."""
    _read_fresh(p)
    _watch_tool_errors(p)
    if not p.room:                               # chat-only: the topic relay
        _relay_to_topic(p)
    _read_status(p)
    _watch_run(p)
    _settle_turn(p)
    _push_finished_turn(p)
    # new events mean something is happening: look again soon regardless, and silence is
    # evidence too — a conversation nobody is working on need not be asked every 4 s.
    _common._DUE[p.key] = time.time() + poll_backoff(p.key, p.status, p.fresh)
    _IN_FLIGHT.discard(p.key)
    _offer_decisions(p)
    _kick_watchdog(p)
    _close_finished_turn(p)
    # The permission question is asked by `offer_confirmation` above — it has been in the bridge from the
    # start, has protection against repeats and withdraws the request when the wait is over. My second
    # mechanism gave a second message about the same decision.
    _recover_failed(p)
    _save_cursor(p)


def _read_events(p):
    """Read the binding's events into `p`; False when the read failed (the cycle skips the binding)."""
    try:
        evs = _canvas.fetch_events(p.cid, since=p.since, kinds=list(_canvas.INTERESTING) + ["HookExecutionEvent"], limit=100)
    except Exception as e:
        _read_failed(p, e)
        return False
    # Hook events are read for the fail-closed check only: they are taken out of what the relay and the nudges see.
    p.hook_evs = [e for e in evs if e.get("kind") == "HookExecutionEvent"]
    p.evs = [e for e in evs if e.get("kind") != "HookExecutionEvent"]
    return True


def _read_failed(p, e):
    key, cid, chat_id, thread = p.ids
    msg = str(e)
    _common.log("events", cid[:8], msg[:140])
    if "404" in msg and "not found" in msg.lower():
        # A 404 from reading events means "the read failed", not "there is no conversation":
        # the server restarted, the sandbox is still coming up, the request was cut off. So we ask
        # about the conversation itself — and only if it really is gone do we drop the binding.
        alive = True
        try:
            _canvas.oh_get("/conversations/" + str(cid))
        except Exception as probe:               # noqa: BLE001
            alive = "404" not in str(probe)
        if alive:
            _common.log("events", str(cid)[:8], "читання не вдалось, привʼязку лишаю")
            return
        if p.room:
            with _state.LOCK:
                (_state.STATE.get("rooms") or {}).pop(key, None)
                _state.save_state(_state.STATE)
            _common.log("кімнати:", "%s: розмови немає - нагляд знято" % str(cid)[:8])
            return
        # the conversation lives on another backend (or was deleted there)
        with _state.LOCK:
            cur = _records.binding_entry(key)
            if cur and cur.get("conversation_id") == cid:
                # remember it: /sync must reuse this topic, not add a second one
                cur["prev_conversation_id"] = cid
                cur["conversation_id"] = None
                cur["last_ts"] = None
                cur["named"] = False
                _state.save_state(_state.STATE)
        _notify.say2(chat_id, thread,
             "Розмови `%s` немає на бекенді **%s** — відвʼязав топік.%s"
             "Так буває після /backend: розмова лишається там, де створена. "
             "/new щоб почати тут, або /backend %s і /use %s щоб вернутись до неї."
             % (cid[:8], _backend.cur_backend(), _common.NL,
                "app" if _backend.cur_backend() == "canvas" else "canvas", cid[:8]))


def _read_fresh(p):
    """Split the new events into the lines for the topic and the tool calls for its action card; note the newest timestamp."""
    key, cid, chat_id, thread = p.ids
    # timestamp__gte is inclusive, so drop the boundary once — and use the same
    # filtered list everywhere, or the stream re-consumes history every cycle
    p.fresh = _canvas._newer_than(p.evs, p.since)
    # actions and thoughts share one card, or their order cannot be trusted
    p.batch, p.tool_events = [], []
    for ev in p.fresh:
        ts = ev.get("timestamp")
        tool = (ev.get("tool_name") or (ev.get("action") or {}).get("kind") or "").lower()
        asked = _ask.ask_tool_call(ev)
        if asked:
            # the agent asked properly: its own options, no guessing
            if not p.room:
                _ask.offer_asked(key, chat_id, thread, *asked)
            continue
        if ev.get("kind") == "ActionEvent" and not tool.startswith("finish"):
            # the task list gets its own message, so it does not need a trail line
            if "task_tracker" not in tool:
                p.tool_events.append(ev)
        else:
            out = None if _canvas.think_only(ev) else _stream.render(ev)
            if out:
                p.batch.append(out)
        if ts and (not p.newest or ts > p.newest):
            p.newest = ts


def _watch_tool_errors(p):
    # a burst of rejected tool calls arrives mid-run and is gone from `fresh` by the time
    # the conversation finishes: check it on every cycle, where it can still be seen
    if p.fresh:
        try:
            if not _nudges.escalate_broken_tools(*p.ids, p.fresh):
                if not _nudges.nudge_language(*p.ids, p.fresh):
                    _nudges.batching_hint(*p.ids, p.fresh)
        except Exception as e:
            _common.log("tool errors:", str(e)[:140])


def _relay_to_topic(p):
    key, cid, chat_id, thread = p.ids
    _stream.tasks_apply(key, chat_id, thread, p.fresh)
    _stream.progress_apply(key, chat_id, thread, p.fresh, p.tool_events)
    # one poll, one message: keeps the topic readable and stays well
    # under the group rate limit
    _stream.stream_apply(key, chat_id, thread, p.fresh)
    batch = _canvas.collapse_tools(p.batch)
    if batch:
        text = (_common.NL + _common.NL).join(batch)
        if any(x.startswith("🤖") for x in batch):
            _stream.stream_finish(key, chat_id)
            _stream.tools_clear(key, chat_id)
        _notify.say(chat_id, text, thread=thread)
    # the generated title is better than the task text, but only exists later
    if thread and not p.b.get("named"):
        conv = _canvas.find_conversation(cid[:8]) or {}
        title = _text.clean_title(conv)
        if title and _topics.rename_topic(chat_id, thread, title):
            with _state.LOCK:
                cur = _records.binding_entry(key)
                if cur:
                    cur["named"] = True
                    _state.save_state(_state.STATE)
    _stream.stream_expire(key, chat_id)


# Rooms this process has seen `running`. A room that is `finished` the first time it is looked at (the bridge just started, or a room long
# over was adopted) frees nothing; only a room seen running and then not has just given up its lane.
_SEEN_RUNNING = set()
LEFT_RUNNING = _places.LEFT_RUNNING        # `idle` and `waiting_for_confirmation` come and go within a turn: no nudge for those


def note_room_left_running(key, status, nudge=_dispatchnudge.nudge):
    """A room that was running is now finished, errored, stuck or paused: its lane (and, for a finished one, its project) is free, so ask
    the host for one dispatcher pass now rather than at the timer's next tick (`rigcore.common.dispatchnudge`). True when it asked."""
    if status == "running":
        _SEEN_RUNNING.add(key)
        return False
    if key in _SEEN_RUNNING and status in LEFT_RUNNING:
        _SEEN_RUNNING.discard(key)
        nudge("room ended (%s)" % status)
        return True
    return False


def _read_status(p):
    """One status read per binding per cycle, shared by every check after it."""
    try:
        p.status = _canvas.conversation_status(p.cid)
    except Exception as e:
        _common.log("status:", str(e)[:120])
    _canvas.track_run(p.key, p.status)
    note_room_left_running(p.key, p.status)
    try:
        _tree.fail_closed(p.cid, p.hook_evs, running=(p.status == "running"))     # hooks that could not start, or a working_dir that is gone: stop at once
    except Exception as e:                                # noqa: BLE001
        _common.log("fail-closed:", str(e)[:140])


def _projects(p):
    return (_records.binding(p.chat_id, p.thread) or {}).get("projects") or []


def _watch_run(p):
    """The guards that read the events of a running or just-ended turn: announcements, handover, loops, refusals, screenshots."""
    key, cid, chat_id, thread = p.ids
    status, fresh, evs = p.status, p.fresh, p.evs
    # A stalled conversation produces no fresh events, so this cannot sit behind `if fresh:` —
    # that was the one condition under which it would never run. Needs `status`, hence here.
    # rig-prompts-2026-10-04-injected-hints-contradict-the-brief: what it said is this cycle's one
    # model-facing message, so the `finished` cascade below stays quiet when it spoke.
    p.spoke = False
    if status in ("finished", "idle"):
        p.spoke = bool(_guard("announced nudge:", 140, _nudges.nudge_announced, *p.ids, evs))
    # A handover was requested: start the next conversation as soon as it is written.
    if fresh and not p.room:
        _guard("handoff:", 140, _nudges.handoff_ready, *p.ids, evs)
    # Re-reading the same files is a compaction loop; break it before it eats the hour.
    if fresh and status == "running":
        _guard("reread:", 140, _nudges.rereading, *p.ids, evs)
    # The same test run again with nothing changed between is a loop the SDK's own detector never names (rig-review-2026-10-18:
    # 22 `run_tests` calls in one reviewer, 13 for one filter): tell the room to use the result it has.
    if fresh and status == "running":
        _guard("repeat tests:", 140, _testloop.nudge_repeated_tests, *p.ids, evs)
    # A room that is `running`, healthy, and simply never commits is a different failure
    # from a loop: every guard above keys on repetition, none on lack of progress
    # (rig-canvas-2026-09-16 - measured on `a82e6190`, 315 calls, 0 commits, never `stuck`).
    if fresh and status == "running":
        _guard("commit guard:", 140, lambda: _stall.commit_progress_recover(*p.ids, fresh, _projects(p)))
    # A room cannot see its step limit or call ceiling (rig-canvas-2026-09-22): tell it where it stands, once per rung of
    # `BUDGET_RUNGS`. Counts the fresh action events, so it runs on every cycle that has any; a work room only - one the bridge supervises, or a
    # task room a topic watches (2026-10-24: 2e79ccc0 and ae9e1bc3 were watched by topics and never stamped, told or held to the action budget).
    if fresh and status == "running" and (p.room or _actions.works_a_task(_records.peek_goal(p.cid))):
        _guard("budget:", 140, _nudges.nudge_budget, *p.ids, fresh)
        # The same rooms are asked to run their check when they have edited and gone on for as many actions as merged rooms needed (`common.teststretch`): it
        # counts the fresh actions too, and it replaced the finished-turn nudge for a room that changed code and ran no test.
        _guard("test stretch:", 140, _nudges.nudge_test_stretch, *p.ids, fresh)
    # A refusal streak on one model burns calls without progress and without an error event
    # to hang a retry off of - rig-bridge-2026-09-27: move to another lane before it costs
    # double digits, the way `1e162f29` (113/570) and `decbf9ea` (64/228) did with nothing
    # here reacting to it.
    if fresh and status == "running":
        _guard("refusal streak:", 140, _handover.refusal_streak_recover, *p.ids, evs)
    # A room that asked for a tool set it was not built with (`need_tools_v1`): hand the task to an heir that has it, or say why not
    # (rig-canvas-2026-10-06-tools-on-demand). Any status: a room may call it and end its turn in the same breath.
    if fresh:
        _guard("need tools:", 140, _needtools.serve, *p.ids, evs)
    # A screenshot the agent made exists only in its event stream — forwarding it is cheaper than
    # relying on the model to recall the rule about the outbox exactly when it is needed.
    # Recent events only: over the whole polling window the same snapshots came up again, and after
    # a restart of the bridge the memory of what had been sent was empty — so the chat got the same
    # picture a second and a third time.
    if not p.room:
        _guard("screenshots:", 140, _media.relay_screenshots, *p.ids, fresh if fresh else [])
    # A compaction can leave the summary describing an older goal — restate it once.
    if fresh and status == "running":
        try:
            if _nudges.goal_after_condense(key, cid, evs):
                _common.log("goal restated after condensation", cid[:8])
        except Exception as e:
            _common.log("goal pin:", str(e)[:140])


def _settle_turn(p):
    """What a conversation that moved on, or ended its turn quietly, leaves behind."""
    key, cid, chat_id, thread = p.ids
    status, fresh = p.status, p.fresh
    # the conversation moved on by itself: an offer to retry no longer applies
    if fresh and status not in ("error", "stuck"):
        if not p.room:
            _ask.clear_retry(key, chat_id)
        # and so does a lane wait: the room is making calls again, so the next time a
        # lane goes missing it gets its own full hour rather than the tail of this one.
        _lanes._clear_lane_wait(cid)
    # a recovered conversation should not carry its loop ladder into the next hour
    if status not in ("stuck", "error") and fresh:
        _nudges.note_progress(key, cid, chat_id, thread, fresh)
    # An escalated tier goes back between rounds: a room that ended its turn healthy has nothing
    # mid-step to disturb, and `note_progress` (which needs fresh events) may never see it again.
    if status in ("finished", "idle") and (_state.STATE.get("escalations") or {}).get(key):
        _nudges.revert_escalation(key, cid, chat_id, thread, status)
    # Silence produces no events, so this is separate: a finished conversation that has stood for a few
    # minutes and said nothing must still be asked for a report. A per-task flag keeps this one-shot.
    idle = _nudges.event_age((p.b or {}).get("last_ts")) or 0
    if status == "finished" and not fresh and idle > 120:
        _guard("silent idle:", 120, _nudges.nudge_silent_finish, *p.ids, p.evs)


def _push_finished_turn(p):
    """A finished turn with new events: one nudge at most, the first of these that has something to say."""
    if not (p.status == "finished" and p.fresh and not p.spoke):
        return
    evs = p.evs
    acted = False
    # a model that cannot form a valid tool call needs a better model, and that check
    # comes first: the ladder would otherwise read the same run as ordinary progress
    try:
        acted = _nudges.escalate_broken_tools(*p.ids, evs)
    except Exception as e:
        _common.log("tool errors:", str(e)[:140])
    # plan -> detail -> code -> review, driven here so the browser gets it too
    if not acted:
        acted = _guard("ladder:", 140, _handover.tier_ladder, *p.ids, evs)
    # a task is not done because the agent stopped talking; one injection per cycle,
    # or the ladder's own step and this one arrive as two conflicting instructions
    if not acted:
        acted = bool(_guard("unfinished:", 120, _nudges.push_unfinished, *p.ids))
    # It finished silently — ask for a report, because silence in the chat is indistinguishable from hanging.
    if not acted:
        acted = _guard("silent finish:", 120, _nudges.nudge_silent_finish, *p.ids, evs)
    # A heavy context — the conversation is idle, so the warning interrupts nobody.
    if not acted:
        acted = _guard("heavy context:", 120, _nudges.nudge_heavy_context, *p.ids)
    # a long task that learned the project and wrote none of it down makes the next one
    # start from exploration again
    # the build is a fact, and the rule had already been written in prose (the tests are asked for while the room runs: `nudge_test_stretch`)
    if not acted:
        acted = _guard("stale build:", 120, lambda: _nudges.nudge_stale_build(*p.ids, _projects(p), evs))
    if not acted:
        _guard("map notes:", 120, lambda: _nudges.nudge_project_notes(*p.ids, _projects(p)))


def _offer_decisions(p):
    """The questions and notices a turn's end can raise: a permission, an answer, a sandbox, a lost call, a handover, a merge card."""
    key, cid, chat_id, thread = p.ids
    status, evs = p.status, p.evs
    # the API says when the agent is blocked; guessing from text does not.
    # rig-panel-confirm: unlike the Telegram-only nudges below, this one is not skipped
    # for a `room:` key (`say_kb`'s ROOM_CHAT branch already gives it a safe destination -
    # see `offer_confirmation`'s own docstring) - a panel-dispatched room must not wait on
    # a decision with nothing anywhere saying so.
    try:
        _ask.offer_confirmation(key, chat_id, thread, cid, status=status, evs=evs)
    except Exception as e:
        _common.log("confirmation:", str(e)[:120])
    if not p.room:
        _guard("ask buttons:", 120, _ask.offer_answer, key, chat_id, thread, cid, status, evs)
        _guard("sandbox notice:", 120, _room.report_sandbox, key, chat_id, thread, cid)
    # A tool call that arrived as text is a lost step. We say so once, and on the third time we move
    # the conversation onto the measured tier.
    _guard("виклик текстом:", 100, lambda: _nudges.nudge_lost_call(*p.ids, _room.last_agent_text(cid, evs)))
    # A history costs money and attention: when it has grown, the work goes to a successor by itself.
    _guard("передача:", 120, _handover.maybe_auto_handover, *p.ids, status)
    _guard("злиття:", 120, _decide.maybe_reraise_merge_card, cid)
    # A run's outcome is written by the tool, not by the agent — which is what makes it evidence, unlike
    # a tick in the plan, which is put there by the same one whose work it judges.
    _guard("прогін:", 120, _tests.note_test_result, cid, evs)


def _kick_watchdog(p):
    # The turn is over — we push the watchdog now. The timer stays as a net for what events do not
    # bring: a restart, a break in the middle of a pass, a conversation nobody polls.
    # The boundary is a change of state, not the fact that we see "finished" again: otherwise every
    # poll of a finished conversation would look like a new event, and the watchdog would walk in
    # circles every half minute.
    was = _STATUS_SEEN.get(str(p.cid))
    _STATUS_SEEN[str(p.cid)] = p.status
    if p.status == "finished" and was != "finished":
        _guard("сторож:", 100, _handover.kick_watchdog, "%s завершила хід" % str(p.cid)[:8])


def _close_finished_turn(p):
    """A finished turn: record what the room said it achieved, bring the goal back while the plan is open, ask about the merge when it closed."""
    if p.status != "finished":
        return
    key, cid, chat_id, thread = p.ids
    # rig-bridge-37: the call site `rig/bridge-task-outcome.py` section 4 meant to
    # install and never did - its guard was a substring of what its own section 1
    # had just inserted, so it skipped itself silently on the first run and the
    # function sat here with zero callers. Before deciding anything about the turn:
    # if the room said what it achieved, that is the one account of the work written
    # by the room itself, and it is worth having whether or not the plan still has
    # open items. `chat_id`/`thread` are passed so the claim reaches the topic and
    # not only the tags, which nothing on this side reads.
    _guard("підсумок:", 120, _revclaim.capture_outcome, cid, chat_id, thread)
    # A finished turn does not mean a finished task: while the plan has a `- [ ]`, the goal returns.
    redrive = False
    try:
        redrive = False if p.room else _stall.maybe_redrive_goal(key, cid, chat_id, thread)
    except Exception as e:
        _common.log("ціль повернути не вийшло:", str(e)[:140])
    # The plan closing is the one outcome worth asking about next: ask_merge existed
    # with zero callers (rig-canvas-19) until this patch, and this is the only place
    # that now calls it, guarded by the branch's real state.
    if redrive == "plan_closed":
        _guard("злиття:", 140, _decide.maybe_offer_merge, key, cid, chat_id, thread)


def _recover_failed(p):
    if p.status not in ("error", "stuck"):
        return
    key, cid, chat_id, thread = p.ids
    # First try by ourselves: a quota is cured by another model, not by a report of death. Not for a room the operator stopped (or the rig stopped for its
    # task): every automatic resume of it is refused at the gate, and each try only logged that refusal - 1,309 lines in 24 h for the same few rooms.
    stopped = _places.operator_stopped(_records.peek_goal(cid))
    lifted = None if stopped else _guard("recovery:", 160, _stall.recover_conversation, *p.ids, p.evs, p.status)
    if not lifted:
        def tell():
            conv = _canvas.find_conversation(cid[:8]) or {}
            _stall.report_finished(key, chat_id, thread, cid, _text.clean_title(conv), evs=p.evs, status=p.status)
        _guard("failure notice:", 120, tell)


def _save_cursor(p):
    if p.newest != p.since:
        with _state.LOCK:
            cur = (_records._bindings_of(p.key) or {}).get(p.key)
            if cur and cur["conversation_id"] == p.cid:
                cur["last_ts"] = p.newest
                _state.save_state(_state.STATE)


def main():
    # The listener goes up first, and it does not wait for Telegram.
    #
    # `rig-host-02` measured what the old order cost. `agent-canvas` posts every event to
    # `http://studio-bridge:8099/hook` unconditionally (`OH_WEBHOOKS` in its compose file), and that
    # configuration exists whether or not this bridge has a bot token - it is a contract between two
    # containers on one docker network, carrying its own `WEBHOOK_TOKEN`, and Telegram is not a party
    # to it. Gating it on an unrelated credential is the defect. A refused connection costs the canvas
    # four attempts at five-second intervals, so on a rig with no token yet every event cost about
    # twenty seconds: `66 events x 20 s ~ 22 minutes`, which is precisely the "22 minutes, 66 events,
    # never finished" this rig recorded on LXC 122 and could not explain.
    #
    # It is not only a fresh-rig fault. Measured on 109, which has a token: the container starts, and
    # `set_commands()`, `getMe` and `prune_dead_topics()` for every allowed chat all run before the
    # listener binds - `StartedAt 04:24:56.304` against `вебхук: слухаю порт 8099` at `04:24:58.388`,
    # a 2.08 s window on every restart in which the canvas's posts are refused and cost 20 s each. A
    # wrong token makes that window permanent, because `getMe` raises and `main()` never reaches the
    # listener at all.
    #
    # Accepting a hook is free - it marks a conversation due and sets an event, and everything it
    # needs (`STATE`, line 331) is built at import - so there is nothing to gain by refusing one. The
    # *processing* is what needs a token, and that is gated in `do_POST` instead.
    threading.Thread(target=hook_server, daemon=True).start()
    # This container has no projects tree (`/workspace` is the canvas's): a task file is read through the canvas shell (`parked.cut_state`).
    _hooks.set_task_file_reader(_admission.task_file_remote)
    _hooks.set_task_sig_reader(_admission.task_sig_remote)
    # Rooms whose gate was published before it carried a code get one now (once, beside the work loops): the panel reads the code only.
    threading.Thread(target=_guard, args=("gate:", 120, _policy.republish_unpublished_gates), daemon=True).start()
    if not _config.TOKEN:
        _common.log("TG_BOT_TOKEN не заданий — місток не може працювати.")
        _common.log("Візьми токен у @BotFather, впиши у " + _config.bridge_dir(".env") + " і перезапусти.")
        _common.log("Вебхук усе одно слухає: канвас не платить ~20 с за кожну подію, поки токена немає.")
        # the-panel-is-where-a-card-lives: the rooms' endings, the panel's decisions and the cards do not
        # need Telegram - only the messages do.
        _common.log("Працюю без Telegram: картки, кнопки й результати - у панелі.")
        start_work_loops()
        while True:
            time.sleep(3600)
    if not _notify.allowed_chats():
        _common.log("Жоден чат не має доступу. Надішли боту /pair — перший, хто це зробить,")
        _common.log("привʼяже його до себе, після чого парування закривається.")
    _topics.set_commands()      # so the chat shows what the bot can do
    me = _transport.tg("getMe").get("result") or {}
    _common.log("бот:", me.get("username"), "| бекенди:",
    ", ".join("%s=%s" % (n, b["base"]) for n, b in _config.BACKENDS.items()),
    "| типовий:", _config.DEFAULT_BACKEND,
        "| дозволені чати:", sorted(_notify.allowed_chats()) or "немає (відкрите парування)")
    _topics.prune_duplicate_bindings()
    # The bridge already has `prune_dead_topics(chat_id)` — its own, with a different signature; we call it for
    # each allowed chat rather than inventing a second one.
    # work-loop-starts-before-the-topic-prune: the work loop first - rooms, cards and the panel's decisions
    # do not need Telegram, and probing every topic under Telegram's pacing held them back for many
    # minutes after each restart (py-spy, 2026-09-28). The prune runs beside it.
    # `hook_server` is started at the top of `main()` now, before the token gate - the note is there.
    start_work_loops()

    def _prune_all_topics():
        for chat in sorted(_notify.allowed_chats()):
            try:
                _topics.prune_dead_topics(chat)
            except Exception as e:                   # noqa: BLE001
                _common.log("prune:", str(e)[:120])
        try:
            _notify.gate_destination()          # the rig topic exists from the first start: the panel carries it to every host's rig-notify
        except Exception as e:                       # noqa: BLE001
            _common.log("rig topic:", str(e)[:120])
    threading.Thread(target=_prune_all_topics, daemon=True).start()
    _poller.telegram_loop()


__all__ = ['AUTOMERGE_EVERY', 'SETTLED_STATES', '_QUIET_SINCE', 'settled_gap', 'SPOOL', '_ACTIVE', '_HOOKED', '_HOOK_DROPPED', '_IN_FLIGHT', '_LAST_EVENT', '_ROOMS_BORN', '_ROOMS_DUE', '_STATUS_SEEN', '_WATCH_WOKE', '_room_age', '_room_ts', 'adopt_rooms', 'auto_merge_loop', 'events_loop', 'hook_server', 'hook_touch', 'main', 'poll_backoff', 'start_work_loops', 'supervised_rooms', 'wake_watcher']
