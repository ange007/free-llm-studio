"""The one reader of "what did the room last do": the newest event that is neither state noise nor a hook.

The canvas writes a `goal` state update right after a room's error event (995bacdd: error 06:20:35.589, goal .653), so
"the newest event" is never the error and a room that ended on a timeout reads as ending on nothing. Readers pass the
room's events newest first. A `running` update newer than the event means the room moved on, so there is no last event.

A room the host stopped ends on the host (2026-11-01, fac0a94c: the canvas came up after an unclean stop and wrote `error` over the
room it found running, with no error event of the room's own): `rigcore.common.hoststop.interrupted` reads that shape, and the
last event is then an error event made here, coded `hoststop.HOST_STOP` and classified retryable. Every reader of a room's end asks
this function, so none needs a rule of its own for it.
Stdlib only: review-server, infra_fault.py and room-outcome-audit all use it, so none keeps its own copy.
"""
import time

import rigcore.common.hoststop as _hoststop

NOISE_KINDS = ("conversationstateupdateevent", "hookexecutionevent")


def host_stop_event(events, starts=None):
    """The error event of a room the host stopped (`hoststop.interrupted` over `events`, any order), else None. `starts`: the canvas starts
    (the record's when None)."""
    stop = _hoststop.interrupted(events, starts)
    if not stop:
        return None
    error_at, start = stop
    return {"kind": "ConversationErrorEvent", "source": "environment", "code": _hoststop.HOST_STOP, "synthetic": True,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(error_at)),
            "detail": "the canvas came up at %s UTC after the host stopped and ended the room's run: no error of the room's own"
                      % time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(start)),
            "classification": {"kind": "transient", "retryable": True, "user_action": "retry"}}


def last_event(events, starts=None):
    """The newest meaningful event of `events` (newest first), or `None`; for a room the host stopped, its `host_stop_event`."""
    stopped = host_stop_event(events, starts)
    if stopped:
        return stopped
    for item in events or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("kind") or "").lower() in NOISE_KINDS:
            if item.get("key") == "execution_status" and item.get("value") == "running":
                return None
            continue
        return item
    return None


def last_error_event(events, starts=None):
    """`last_event(events)` when it is a `ConversationErrorEvent`, else `None` (the room moved past it, or never erred)."""
    event = last_event(events, starts)
    return event if event and str(event.get("kind")) == "ConversationErrorEvent" else None
