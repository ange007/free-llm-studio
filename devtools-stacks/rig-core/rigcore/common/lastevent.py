"""The one reader of "what did the room last do": the newest event that is neither state noise nor a hook.

The canvas writes a `goal` state update right after a room's error event (995bacdd: error 06:20:35.589, goal .653), so
"the newest event" is never the error and a room that ended on a timeout reads as ending on nothing. Readers pass the
room's events newest first. A `running` update newer than the event means the room moved on, so there is no last event.
Stdlib only: review-server, infra_fault.py and room-outcome-audit all use it, so none keeps its own copy.
"""
NOISE_KINDS = ("conversationstateupdateevent", "hookexecutionevent")


def last_event(events):
    """The newest meaningful event of `events` (newest first), or `None`."""
    for item in events or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("kind") or "").lower() in NOISE_KINDS:
            if item.get("key") == "execution_status" and item.get("value") == "running":
                return None
            continue
        return item
    return None


def last_error_event(events):
    """`last_event(events)` when it is a `ConversationErrorEvent`, else `None` (the room moved past it, or never erred)."""
    event = last_event(events)
    return event if event and str(event.get("kind")) == "ConversationErrorEvent" else None
