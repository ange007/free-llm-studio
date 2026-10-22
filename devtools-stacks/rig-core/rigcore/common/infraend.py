"""`rigcore.common.infraend` - was the end of a room the fault of its lane or the gateway, not a failure of the lane at the task? One reading, for the outcome audit and the ladder.

A room that ran out of steps because its lane could not serve it (`audit.hold`: pie-js-16's rooms ended `MaxIterationsReached` while three of four lanes were dark)
has not shown the lane cannot do the task; crediting it a failure sends the next attempt up the ladder, and from the strong rung of a stage towards the paid one.
Whether ONE error event is infra is `infra_error` (`scrub.fail_kind` is the single code table; `INFRA_KINDS` says which codes are the lane's or the gateway's), and every reader asks it:
`infra_fault.classify` (the breaker, the auto-resume, the outcome credit), `room-failures` (the digest) and `mostly_llm_errors` below. Three questions are asked, here and nowhere else, and any yes means "an infra end": is the room's lane in `guard.json`'s `dead_lanes` (`lane_dead`: the very test
`audit.hold` holds a room by); does the audit hold the room (`held_by_audit`: its store, `room-audit.json`); and are the room's recent events mostly LLM or gateway errors
(`mostly_llm_errors`: `roomerrors` counts them by kind). Pure, standard library only; the caller reads the files and the events and hands them over.
"""
import io
import json
import os

import rigcore.common.ladder as _ladder
import rigcore.common.roomerrors as _roomerrors
import rigcore.common.scrub as _scrub

AUDIT_STATE = "/var/lib/review-server/room-audit.json"      # `audit.config.STATE`: the audit's mark store, `held` is {room id: why it is held}
INFRA_KINDS = ("auth", "quota", "rate_limit", "timeout", "model", "provider_down", "restart")      # `scrub.fail_kind` codes of a lane or gateway fault
TRANSIENT_KINDS = ("timeout", "rate_limit", "provider_down", "restart")      # the infra kinds that pass by themselves (an `auth`, `quota` or `model` fault stays until the rig or a person mends it); `restart`: the canvas restarted under the room
MIN_INFRA_ERRORS = 3                                          # fewer is a hiccup the room worked through
INFRA_SHARE = 0.5                                             # of the room's recent errors (its own step limit not counted) at least this share is infra


def error_kind(code, detail=""):
    """The `scrub.fail_kind` code of one error event's `code` and `detail`: the one reading of what a room's error says."""
    return _scrub.fail_kind("%s %s" % (code or "", detail or ""))


def infra_error(code, detail=""):
    """`(True, kind)` when one error event (a `ConversationErrorEvent`'s `code` and `detail`) is the lane's or the gateway's fault, else `(False, kind)`.
    The ONE answer to "was this error infra" - the failure breaker, the auto-resume, the outcome credit, the failure digest and the ladder's
    `mostly_llm_errors` all read it, so a 502 or an "overloaded" end is the same thing everywhere. A room's own step limit is not infra (`max_steps`)."""
    kind = error_kind(code, detail)
    return kind in INFRA_KINDS, kind


def lane_dead(lane, guard):
    """True when `guard` (guard.json as a dict) lists `lane` in `dead_lanes` - measured and not answering; unmeasured is not dead."""
    dead = {_ladder.base_lane(name) for name in (guard or {}).get("dead_lanes") or []}
    return bool(lane) and _ladder.base_lane(lane) in dead


def audit_state(path=None):
    """The audit's mark store as a dict, `{}` when it is not readable here (the bridge's container may not mount it): unread says nothing."""
    try:
        with io.open(path or os.environ.get("RIG_AUDIT_STATE") or AUDIT_STATE, encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def held_by_audit(cid, state):
    """True when the audit holds room `cid` on a dead lane (`audit.hold`: `held` maps the full room id)."""
    held = (state or {}).get("held")
    return isinstance(held, dict) and str(cid) in held


def mostly_llm_errors(events):
    """`(True, why)` when the errors among a room's recent `events` are mostly LLM or gateway ones: at least `MIN_INFRA_ERRORS` of the infra kinds and at least
    `INFRA_SHARE` of all the errors, the room's own step limit apart. Tool errors of the project's own (a rejected call, a missing tool) are the rest."""
    summary = _roomerrors.summarise(events)
    kinds = summary["fail_kinds"]
    infra = sum(kinds.get(kind, 0) for kind in INFRA_KINDS)
    rest = summary["total"] - infra - kinds.get("max_steps", 0)
    if infra >= MIN_INFRA_ERRORS and infra >= INFRA_SHARE * (infra + rest):
        return True, "%d of its last %d errors were LLM or gateway errors (%s)" % (infra, infra + rest, _roomerrors.short(summary, 80))
    return False, ""


def infra_reading(cid, lane, guard=None, events=None, state=None):
    """The sentence when the end of room `cid` (which ran on `lane`) was its lane's or the gateway's fault, else "": the first of the three questions above that
    answers yes. `guard`, `events` (newest first or any order) and `state` (`audit_state`) are what the caller read; an absent one answers no."""
    if lane_dead(lane, guard):
        return "its lane (%s) is dead by guard.json: the end is an infra end, not the lane's failure of the task" % _ladder.base_lane(lane)
    if held_by_audit(cid, state):
        return "the outcome audit holds it on a dark lane"
    trouble, why = mostly_llm_errors(events)
    return ("its last events are mostly LLM or gateway errors: " + why) if trouble else ""


__all__ = ["AUDIT_STATE", "INFRA_KINDS", "INFRA_SHARE", "MIN_INFRA_ERRORS", "TRANSIENT_KINDS", "audit_state", "error_kind", "held_by_audit", "infra_error", "lane_dead", "mostly_llm_errors",
           "infra_reading"]
