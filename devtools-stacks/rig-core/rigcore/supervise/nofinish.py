"""`rigcore.supervise.nofinish` - a room whose turn ended without finishing its task is resumed ONCE, on the next link of its lane, before it
counts as an attempt.

Two endings are not the task's verdict but the model's: the room's last word is an agent message with no tool call and no finish (4b895b9d,
2026-10-31: three malformed tool calls, then a plan as prose - parked "empty on the top rung"), or the room went idle after its brief with at
most `CALLS_MAX` tool calls (2020406d, ebb293cb: one call). goal-watch asks `stop_kind` before it looks at the room's tree; a match is resumed
once (`resume_once`: the one start gate `admission.may_resume`, the switch to the next link of the lane, the `nofinish_resume` nudge) and the
record keeps `nofinish` = `{kind, at, resumed, from, to}`. Until that resume is spent the room is not judged (`cause.classify_end` reads it as
`deferred`), so neither the `empty` park nor the attempts cap counts it; after it, the room is judged like any other - once, never a loop."""
import time

from rigcore import admission as _admission
from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.cause as _cause
import rigcore.common.due as _due
import rigcore.common.hoststop as _hoststop
import rigcore.common.i18n as _i18n
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked
import rigcore.common.places as _places
import rigcore.common.waits as _waits
from rigcore import lanes as _lanes
from rigcore import records as _records

KEY = _cause.NOFINISH
CALLS_MAX = 2                  # an idle room with this many tool calls or fewer did nothing after its brief
QUIET_S = _waits.NOFINISH_QUIET_S      # a stop this fresh is left to the bridge's own turn nudges first
MESSAGE, IDLE_BRIEF = "message", "idle_brief"
WINDOW = 100                   # the events read (newest first): a room with more never counts as idle after its brief
_SPEAKS = ("MessageEvent", "ActionEvent", "AgentErrorEvent")


def stop_kind(events, status, now=None):
    """`message`, `idle_brief` or "": how a room in `status` with `events` (newest first, as the canvas serves them) ended its turn without
    finishing. "" for a room still working, one that called a tool last (a finish, an outcome, any action), one silent less than `QUIET_S`, or
    one that stopped longer than `cause.LOOK_GRACE_S` ago (the audit judges that one as it is: a ship never wakes the fleet's old rooms)."""
    if str(status or "").lower() not in ("finished", "idle"):
        return ""
    now = time.time() if now is None else now
    events = list(events or [])
    newest = max((_places.epoch(e.get("timestamp")) or 0.0 for e in events), default=0.0)
    quiet = _hoststop.quiet_age(newest, now) if newest else 0.0          # down time is not silence (`common.hoststop`)
    if not newest or quiet < QUIET_S or quiet > _cause.LOOK_GRACE_S:
        return ""                                                # too fresh, or old enough that the audit judges it as it is
    spoke = next((e for e in events if e.get("source") == "agent" and e.get("kind") in _SPEAKS), None)
    if spoke is not None and spoke.get("kind") == "MessageEvent":
        return MESSAGE
    calls = sum(1 for e in events if e.get("kind") == "ActionEvent" and e.get("source") == "agent")
    if len(events) < WINDOW and calls <= CALLS_MAX and str(status).lower() == "idle":
        return IDLE_BRIEF
    return ""


def eligible(row):
    """True when the goal record `row` is a task room's whose no-finish ending is the rig's to answer: a task branch, not a reviewer, not merged,
    handed over, parked, cut, stopped or abandoned, its tree not looked at yet (a looked-at ending is the audit's), its branch not waiting for a
    merge, and its one resume not spent."""
    row = row or {}
    if not str(row.get("branch") or "").startswith("task/") or row.get("review_of"):
        return False
    if _mergetruth.is_merged(row) or any(row.get(k) for k in ("handed_over", "task_parked", "ceiling_cut", "left_work_state")) or _places.rig_stopped(row):
        return False
    if _parked.waits_for_merge(row):
        return False
    return not (row.get(KEY) or {}).get("resumed")


def next_link(lane, chain):
    """The link after `lane` in its lane's chain (`lanes.tier_chain`), else `lane` itself (the last link, or a lane with no fallbacks)."""
    chain = list(chain or [])
    if lane in chain and chain.index(lane) + 1 < len(chain):
        return chain[chain.index(lane) + 1]
    return lane


def _note(cid, **fields):
    def put(fresh):
        mark = dict(fresh.get(KEY) or {})
        mark.update(fields)
        fresh[KEY] = mark
        return fresh
    _records.update_goal(cid, put, light=True)


def _not_taken(cid, row, error):
    """The resume message was refused (2026-11-02 23:16, c9f38cdb: `POST .../events -> 500` "Profile store lock acquisition timed out" while
    the canvas was loaded after a gateway restart). "Asked again next pass" was the plan, but the next pass of ONE room comes when goal-watch-run
    reaches it among every unmerged record (that night 59 jobs an hour): c9f38cdb was never served again, its one resume never made, and the
    audit read it as "not judged yet" until its task was closed an hour later. The first refusal marks the room due (`common.due`), so the
    next goal-watch tick serves it again first; the second is said in the journal and on the record, and the room is left to its normal turn."""
    fails = int(((row or {}).get(KEY) or {}).get("fails") or 0) + 1
    _note(cid, waits="the message was not taken: %s" % str(error)[:160], fails=fails)
    if fails == 1:
        _due.mark_due(cid)
        return "not resumed (asked again on the next tick): %s" % str(error)[:120]
    return "[!!] not resumed, refused %d times in a row - left to its next turn: %s" % (fails, str(error)[:120])


def resume_once(cid, row, kind, now=None):
    """Resume the room once (`kind` from `stop_kind`): the start gate first (a resume is a start: lanes, places), then the next link of its lane,
    then the nudge. Returns what happened in a line for the journal. A refused gate records the wait and resumes nothing: asked again next pass."""
    now = time.time() if now is None else now
    if not (row.get(KEY) or {}).get("at"):
        _note(cid, kind=kind, at=now, resumed=False)
    ok, why = _admission.may_resume(cid)
    if not ok:
        _note(cid, waits=str(why)[:200])
        return "waits for a lane to be resumed once (%s)" % str(why)[:120]
    lane = _lanes.lane_now(cid)
    to = next_link(lane, _lanes.tier_chain(lane)) if lane else ""
    if to and to != lane:
        held = _lanes.paid_switch_hold(cid, to)
        if held:                                                 # the next link may be a paid rung: the run's budget decides first (4c); the room resumes where it is
            _common.log("no finish:", "%s: not moved to %s - %s" % (str(cid)[:8], to, held))
            to = lane
        elif not _lanes.switch_and_verify(cid, to):
            to = lane                                            # the switch did not stick: resumed on the link it had
    what = {MESSAGE: "your last message called no tool and did not finish", IDLE_BRIEF: "you stopped right after the brief"}.get(kind, kind)
    try:
        _canvas.send_message(cid, _i18n.tr("nofinish_resume", what))
    except Exception as error:                                   # noqa: BLE001 - not resumed: asked again
        return _not_taken(cid, row, error)
    _note(cid, resumed=True, resumed_at=now, lane_from=lane, lane_to=to)
    _common.log("no finish:", "%s ended without finishing (%s) - resumed once on %s" % (str(cid)[:8], kind, to or "its lane"))
    return "ended without finishing (%s) - resumed once on %s" % (kind, to or "its lane")


__all__ = ["CALLS_MAX", "IDLE_BRIEF", "KEY", "MESSAGE", "QUIET_S", "WINDOW", "eligible", "next_link", "resume_once", "stop_kind"]
