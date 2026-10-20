"""How long the dispatcher keeps its hands off a task it already sent a room for - decided by how that room ended.

A flat window held tasks whose cause was already gone (2026-10-12: a room ended `partial` because the BASE had a syntax error; the
base was fixed hours later and the task still waited out 24 h). One pure function, so each rule is a unit test:

    cooloff_hold(room, ago_h, base_broken, base_red, bad_start, full_h, partial_h) -> the sentence that holds the task, or "".
"""
import re

import rigcore.common.cause as _cause
import rigcore.common.fixbudget as _fixbudget

REJECTED_VERDICTS = ("changes", "diagnosis")      # parked.REJECTED_VERDICTS: the review asked for changes or rejected
GOOD_OUTCOMES = ("done",)
_BASE_NOTE = re.compile(r"\bbase\b[^.\n]{0,60}\b(red|broken|fail\w*)\b|\b(red|broken|failing)\b[^.\n]{0,20}\bbase\b", re.I)
_TRUE = ("1", "true", "yes", "y")
FIX_FIRST = "the room's gate is red: its fix round comes first, no new room is sent meanwhile"     # ends with the round's budget, a green gate, or FIX_FIRST_MAX_H
FIX_FIRST_MAX_H = 3.0      # safety net: the bridge's fix sweep (`sweeps.sweep_red_gate_rounds`) sends the round within the hour; if none came by now a new room continues the branch


def _said_base(room):
    return bool(_BASE_NOTE.search(str(room.get("outcome_note") or room.get("outcomenote") or "")))


def cooloff_hold(room, ago_h, base_broken=False, base_red=False, bad_start=False, full_h=24.0, partial_h=6.0, released=False, fix_startable=True):
    """`room`: the task's newest room record (or None). `ago_h`: hours since it was dispatched. `base_broken`: the project's base
    does not load its suite now; `base_red`: its base has failing tests now (each record is dropped when the base is green again).
    A red base holds the task only when the room itself blamed the base: rooms are measured against the base's own red line, so
    unrelated base failures do not stop other work. `bad_start`: the failure breaker's verdict for the room (error, finished with
    no commit, or barely started with no commit). `released`: the cause rules (`rigcore.common.cause`) already decided what happens next for this room - a
    fix round, the next rung, one retry of an empty room, the owner - so no clock stands in the way; a gate that is red or not measured is read from the
    room's own `check_*` fields and has no clock either (retry-by-cause, docs/research/2026-10-15).
    """
    full = "dispatched %.1f h ago (cool-off %.0f h) - a machine does not re-send the same task the same day" % (ago_h, full_h)
    if released:
        return ""                                                                # the cause rules decided what happens next: no clock
    if not isinstance(room, dict) or not room:
        return full if ago_h < full_h else ""                                    # unknown: fail closed
    if str(room.get("review_verdict") or "") in REJECTED_VERDICTS:
        return ""                                                                # the cause rules, the ladder and rejected_hold decide, not a clock
    # BEFORE the "review ok / merge_ok" branch below: a room whose review is green but whose own check is red (or named a test nobody wrote) is a fix round, not a
    # window - it used to hold 24 h as "waits on review or merge"
    gate = _cause.gate_of(room)
    if gate in (_cause.RED, _cause.NAMED_TEST_MISSING):
        # the room's own fix round is next, in the SAME room: a new room waits until that kind's budget is spent (then the ladder decides)
        if not fix_startable:                    # the round never starts (another attempt is the recommended one, the task is done on the base): no hold on it
            return ""
        if ago_h >= FIX_FIRST_MAX_H:             # no round came in time: a new room continues the same branch (the work is kept) instead of waiting for ever
            return ""
        spent = _fixbudget.spent(room, "check") or (gate == _cause.RED and _fixbudget.spent(room, _fixbudget.REVIEW))   # a red gate: the bridge's red-gate round is of kind `check`
        return "" if spent else FIX_FIRST
    if gate == _cause.RIG_UNMEASURED:
        return "the task check could not be run (the rig's fault); it is measured again, and nothing is re-sent meanwhile"   # no clock: until the gate changes
    outcome = str(room.get("outcome") or "")
    if (outcome in GOOD_OUTCOMES or str(room.get("review_verdict") or "") == "ok" or room.get("merge_ok") is True
            or str(room.get("merged") or "").strip().lower() in _TRUE):
        return full if ago_h < full_h else ""                                    # waits on review or merge: ready_unmerged holds it
    if base_broken or _said_base(room):
        held = base_broken or base_red
        return "the room ended on a red base; re-sent when the base is green" if held else ""
    if bad_start:
        return ("the room made no commit or barely started %.1f h ago (cool-off %.0f h)" % (ago_h, full_h)) if ago_h < full_h else ""
    if outcome in ("partial", "blocked", "wrong-task"):
        return ("partial work %.1f h ago (cool-off %.0f h)" % (ago_h, partial_h)) if ago_h < partial_h else ""
    return full if ago_h < full_h else ""                                        # anything else: fail closed
