"""What keeps the dispatcher's hands off a task it already sent a room for - decided by how that room ended, never by "the same day".

The cool-off predates the escalation ladder (`rigcore.common.ladder`). With the ladder the runaway guard is the ladder's own end (split, park) plus
the failure breaker, so a clock is only the answer to two questions:

    - the next attempt would be THE SAME one (the same rung, the same brief: an infra end that credited nothing, a room that made no commit, partial work
      nobody reviewed): a short guard, `same_rung_min` minutes, so a tick that sees it again does not open a room every three minutes;
    - somebody else is already acting on the room's result (its review runs, its merge is pending): it is said so, in those words, and nothing is re-sent
      meanwhile - bounded by `review_wait_h`, because a review that never comes back must not hold a task for ever.

When the previous attempt FAILED (`moved`: its own review rejected it, or it was cut at its step limit or by the calls ceiling - the ladder credited its lane),
or the cause rules already decided the next step (`released`), or the owner changed the task file (the caller's levers), there is no clock at all: the next
attempt goes on its rung - a higher lane, a refreshed plan, a re-split, the second free strong-class attempt - right away.

One pure function, so each rule is a unit test:

    cooloff_hold(room, ago_h, base_broken, base_red, bad_start, review_wait_h, same_rung_min, released, fix_startable, moved, round_due, place_h) -> the sentence that holds the task, or "".
"""
import re

import rigcore.common.cause as _cause
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.mergetruth as _mergetruth

REJECTED_VERDICTS = ("changes", "diagnosis")      # parked.REJECTED_VERDICTS: the review asked for changes or rejected
GOOD_OUTCOMES = ("done",)
_BASE_NOTE = re.compile(r"\bbase\b[^.\n]{0,60}\b(red|broken|fail\w*)\b|\b(red|broken|failing)\b[^.\n]{0,20}\bbase\b", re.I)
FIX_FIRST = "the room's gate is red: its fix round comes first, no new room is sent meanwhile"     # ends with the round's budget, a green gate, or FIX_FIRST_MAX_H
FIX_FIRST_MAX_H = 3.0      # the net for a red-gate round that does not go: timed from the first free place the bridge found it (`redgatedue.place_h`), from the dispatch for a round already out
FIX_WAITS_PLACE = ("the room's gate is red: its fix round comes first and waits for a free place (every lane or the project's places are taken) - "
                   "no new room is sent meanwhile, it would need the same place and redo the work on a new branch")     # no clock: a place ends it (then FIX_FIRST_MAX_H)
SAME_RUNG = "the same rung on the same brief is not re-sent at once"        # what the short guard says it is for


def _said_base(room):
    return bool(_BASE_NOTE.search(str(room.get("outcome_note") or room.get("outcomenote") or "")))


def _same_rung(what, ago_h, same_rung_min):
    """The short guard: `what` ("dispatched", "partial work", ...) `N min ago (cool-off M min) - ...`, "" once `same_rung_min` minutes have passed."""
    minutes = ago_h * 60.0
    return "%s %.0f min ago (cool-off %.0f min) - %s" % (what, minutes, same_rung_min, SAME_RUNG) if minutes < same_rung_min else ""


def _on_review(room, ago_h, review_wait_h):
    """The room finished, its verdict is not in: the task is on review (the review runs, or has not started), nothing is re-sent meanwhile."""
    cid = str(room.get("_cid") or "")[:8] or "?"
    if ago_h >= review_wait_h:
        return ""                                                                # a review that never came back: a new room may go on
    if room.get("review_cid"):
        return "on review: room %s finished %.1f h ago and its review is running - no new room meanwhile" % (cid, ago_h)
    return ("on review: room %s finished %.1f h ago and its review has not started yet - no new room meanwhile (at most %.0f h)"
            % (cid, ago_h, review_wait_h))


def _waiting_merge(room, ago_h, review_wait_h):
    """The room's work is approved (or the merge gate is open): the branch waits for its merge, which is somebody else's step."""
    cid = str(room.get("_cid") or "")[:8] or "?"
    if ago_h >= review_wait_h:
        return ""
    return ("waiting for its merge: room %s was approved %.1f h ago and the task is not closed yet - no new room meanwhile (at most %.0f h)"
            % (cid, ago_h, review_wait_h))


def cooloff_hold(room, ago_h, base_broken=False, base_red=False, bad_start=False, review_wait_h=6.0, same_rung_min=45.0, released=False,
                 fix_startable=True, moved=False, round_due=False, place_h=None, poll_stale=False):
    """`room`: the task's newest room record (or None). `ago_h`: hours since it was dispatched. `base_broken`: the project's base
    does not load its suite now; `base_red`: its base has failing tests now (no caller sets it since 2026-11-03: the note it came from, `base-red.json`,
    is gone - the per-head base failures are `gate.basered.base_failures`, read where a run is judged).
    A red base holds the task only when the room itself blamed the base: rooms are measured against the base's own red line, so
    unrelated base failures do not stop other work. `bad_start`: the failure breaker's verdict for the room (error, finished with
    no commit, or barely started with no commit). `released`: the cause rules (`rigcore.common.cause`) already decided what happens next for this room - a
    fix round, the next rung, one retry of an empty room, the owner - so no clock stands in the way; a gate that is red or not measured is read from the
    room's own `check_*` fields and has no clock either (retry-by-cause, docs/research/2026-10-15). `moved`: the newest attempt FAILED on its rung (rejected by
    its own review, or cut at the step limit or the calls ceiling: `parked.failed_attempts`), so the ladder's next step is a different one - a higher lane, a
    refreshed plan, a re-split - and it goes at once. `review_wait_h` bounds a hold for somebody else's step (the review, the merge); `same_rung_min` is the
    short guard of a repeat of the same attempt. `round_due`: the rig owes the red gate a round it has not sent (`redgatedue.round_waits`); `place_h`: hours
    since the bridge's place poll first found that round a free place (`redgatedue.place_h`), None while it has had none. Such a round is QUEUED, not
    stuck: it holds the task with no clock while no place has come (`FIX_WAITS_PLACE` - a new room would be refused the same place), and once one has,
    `FIX_FIRST_MAX_H` is timed from that place, never from the dispatch (2026-11-21: the lanes were full for 4.5 h, the 3 h net from the dispatch
    opened a new room on a fresh branch, three times). A round already out for this measured state keeps the net from the dispatch.
    `poll_stale` (`redgatedue.poll_stale`): the bridge's place poll is not confirming the round (no stamp, or none for twice `RED_GATE_KEEP_S`): the no-clock
    wait would never end, so a round with no place falls back to the net from the dispatch, as a round already out does.
    """
    if released:
        return ""                                                                # the cause rules decided what happens next: no clock
    if not isinstance(room, dict) or not room:
        return _same_rung("dispatched", ago_h, same_rung_min)                    # unknown: fail closed, but only for the short guard
    if str(room.get("review_verdict") or "") in REJECTED_VERDICTS:
        return ""                                                                # the cause rules, the ladder and rejected_hold decide, not a clock
    # BEFORE the "review ok / merge_ok" branch below: a room whose review is green but whose own check is red (or named a test nobody wrote) is a fix round, not a
    # window - it used to hold 24 h as "waits on review or merge"
    gate = _cause.gate_of(room)
    if gate in (_cause.RED, _cause.NAMED_TEST_MISSING):
        # the room's own fix round is next, in the SAME room: a new room waits until that kind's budget is spent (then the ladder decides)
        if not fix_startable:                    # the round never starts (another attempt is the recommended one, the task is done on the base): no hold on it
            return ""
        spent = _fixbudget.spent(room, "check") or (gate == _cause.RED and _fixbudget.spent(room, _fixbudget.REVIEW))   # a red gate: the bridge's red-gate round is of kind `check`
        if spent:
            return ""
        if round_due and not (poll_stale and place_h is None):   # owed and not sent: the wait is for a place, and the net is timed from the place
            if place_h is None:
                return FIX_WAITS_PLACE           # no place has come: no clock - the bridge's place poll sends the round on the first one (a reserved lane)
            return "" if place_h >= FIX_FIRST_MAX_H else FIX_FIRST    # it had a place and did not go: stuck - a new room continues its branch
        if ago_h >= FIX_FIRST_MAX_H:             # a round already out for this measured state that brought nothing: a new room goes on instead of waiting for ever
            return ""
        return FIX_FIRST
    if gate == _cause.RIG_UNMEASURED:
        return "the task check could not be run (the rig's fault); it is measured again, and nothing is re-sent meanwhile"   # no clock: until the gate changes
    if moved:
        return ""                                                                # the ladder moves on: the next attempt is on another rung or a refreshed plan
    outcome = str(room.get("outcome") or "")
    if str(room.get("review_verdict") or "") == "ok" or room.get("merge_ok") is True or _mergetruth.is_merged(room):
        return _waiting_merge(room, ago_h, review_wait_h)
    if outcome in GOOD_OUTCOMES:
        return _on_review(room, ago_h, review_wait_h)
    if base_broken or _said_base(room):
        held = base_broken or base_red
        return "the room ended on a red base; re-sent when the base is green" if held else ""
    if bad_start:
        return _same_rung("the room made no commit or barely started", ago_h, same_rung_min)
    if outcome in ("partial", "blocked", "wrong-task"):
        return _same_rung("partial work", ago_h, same_rung_min)
    return _same_rung("dispatched", ago_h, same_rung_min)                        # anything else: the short guard


__all__ = ["FIX_FIRST", "FIX_FIRST_MAX_H", "FIX_WAITS_PLACE", "GOOD_OUTCOMES", "REJECTED_VERDICTS", "SAME_RUNG", "cooloff_hold"]
