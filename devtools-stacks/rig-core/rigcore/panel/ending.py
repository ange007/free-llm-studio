"""`rigcore.panel.ending` - what really happened to a task the rig gave up on, as a code the page words.

`states.task_state` says a task is given up and why the rig stopped: a park the owner decides (`owner_park`: retry-by-cause,
docs/research/2026-10-15, the park carries its own reason and way out) or a room that died. Neither says how the task's *last* room
ended: a room that finished and was sent back by the review, one that said `partial`, and one whose run came out red are all different
ends, and an error is not a verdict on the task. `ended()` reads the facts in the order of how much they are worth:

    1. the last room's own end: it died on an error (`fail_kind` of the last error: an unknown model is the rig's own
       fault, a spent quota is the provider's, an auth failure is a key's) - the park is then history
    2. what the room itself reported: `partial` or `blocked` (its own words stay on the card, folded and scrubbed)
    3. the review: it returned changes for the room's branch - a room that has a review verdict wrote code
    4. the run: the room's merge answer says the run, or validate, came out red

The answer is `{code, vars}`, never a sentence (the page owns the wording, in both languages). The room's own words are
not here: `card.why` carries them scrubbed, and the page folds them.

Pure rules, no I/O.
"""
import re

import rigcore.common.scrub as _scrub

RIG_FAULT = ("model",)                      # kinds of error that no task could have caused
REPORTED = ("partial", "blocked")           # what a finished room may say of its own work
RED = re.compile(r"(?i)червон|\bFAIL\b|\bred\b")        # the bridge's merge answer for a run or a validate that failed


def _error(last, status):
    detail = last.get("fail_detail")
    if not detail and status not in ("error", "stuck"):
        return None
    kind = _scrub.fail_kind(detail) if detail else "other"
    return {"code": "error", "vars": {"kind": kind, "fault": "rig" if kind in RIG_FAULT else "", "status": status}}


def ended(last, answer):
    """How a given-up task's last attempt ended, or None when the state's own reason already says it.

    `last` is the task's newest room (`/api/dash/rooms` row, or the task row's room), `answer` the `task_state` answer.
    A park (`owner_park`) names its own reason, so only a fact above is added to it; the other reasons (out of steps, review exhausted ...)
    already name the end, and a room error without a readable cause says nothing new."""
    reason = (answer or {}).get("reason") or {}
    if (answer or {}).get("state") != "gaveup" or reason.get("code") not in ("owner_park", "room_error", "room_stuck", "gave_up"):
        return None
    last = last or {}
    status = str(last.get("status") or "").lower()
    got = _error(last, status)
    if got:
        return None if reason.get("code") != "owner_park" and got["vars"]["kind"] == "other" else got
    if reason.get("code") != "owner_park":
        return None
    outcome = str(last.get("outcome") or "").lower()
    if outcome in REPORTED:
        return {"code": outcome, "vars": {}}
    if str(last.get("review_verdict") or "") == "changes":
        return {"code": "review", "vars": {"rounds": int(last.get("review_rounds") or 0)}}
    if RED.search(str(last.get("merge_why") or "")):
        return {"code": "red", "vars": {}}
    return None
