"""`rigcore.common.redgatedue` - does the rig owe a room a red-gate fix round, has the bridge found that round a place, and does it keep a lane: read
from the goal record alone, the same way by every process.

`review.redgate` sends the round (the bridge). The dispatcher's hold (`dispatcher.eligibility.same_task_cooloff` -> `cooloff.cooloff_hold`), the
reservation of a freed lane (`parked.waiting_rounds` -> `places.admit` `fix_first`, in the dispatcher, the panel's gate and the bridge's `may_start`)
and the panel's choice of the branch a new room continues (`panel.worktrees.redispatch_base`) read the answers here. None of them asks the canvas
(2026-11-22, the review of 072572fb: its hold asked the canvas per red task and per dispatcher pass, lifted exactly when a place freed so the
dispatcher took that place before the hourly red-gate sweep, and the new room it then opened was cut fresh from the base).

The bridge's place poll (`review.sweeps.sweep_red_gate_places`) writes `red_gate_wait` on the record of a room whose round is due:
`{"key", "seen", "polled", "place"}` - `key` the measured state the round answers (`red_gate_key`), `seen` the first poll that saw it due, `polled`
the last poll that confirmed it still due (refreshed every `RED_GATE_KEEP_S / 3`), `place` the first poll that found it a free place (0 until then).
A stamp of another key is no stamp: a new measured state waits, and is timed, afresh.
"""
import time

import rigcore.common.cause as _cause
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.places as _places
import rigcore.common.prompts as _prompts
import rigcore.common.taskconflict as _taskconflict

WAIT = "red_gate_wait"
RED_GATE_KEEP_S = 900      # a due red-gate round keeps a lane (`fix_first`) while the bridge confirmed it waiting this recently, and this long after it first had a place
RED_GATE_LINES = 20
RED_GATE_EXCERPT_CHARS = 1200
_NL = "\n"


BASE_CARRIED = ("The base branch changed the same files after this branch was cut: the branch is behind the base and the two disagree there. Bring the base in "
                "(merge or rebase it into your branch), reconcile your versions with the base's keeping both intents, and commit the result")


def red_gate_note(reasons, carried=False):
    """The text of a red-gate fix round: one numbered item per failing source (`cause.red_gate_reason`), each with the failing lines
    (validate: `file:line: code message`; check or run: the output excerpt), cut to `RED_GATE_LINES` lines / `RED_GATE_EXCERPT_CHARS` characters.
    `carried`: the note goes to a NEW room that continues the branch (`panel.worktrees.red_gate_carry`), not to the room whose tree the rig started a merge
    in: a `base` reason then says the branch is behind the base, not that a merge with markers is waiting in the tree (the new room's tree is a clean checkout)."""
    what = {"validate": "validate_code fails on the files you changed, and that blocks the merge",
            "check": "The task check is red, and that blocks the merge",
            "run": "The test run is red, and that blocks the merge",
            "base": ("The base branch changed the same files after you branched - reconcile your versions with the base's, keeping both intents. The rig has started "
                     "the merge of the base into your branch in your tree: the files below hold conflict markers (`<<<<<<<`, `=======`, `>>>>>>>`). "
                     "Resolve every marker with your file editor, in those files only. Run no git merge or commit: the rig commits the merge once no marker is left")}
    if carried:
        what["base"] = BASE_CARRIED
    items, blocks = [], []
    for source, line, excerpt in (tuple(r[:3]) for r in reasons):
        items.append("%s: %s" % (what.get(source, source), str(line or "")[:200]))
        text = _NL.join(str(excerpt or "").splitlines()[:RED_GATE_LINES])[:RED_GATE_EXCERPT_CHARS].strip()
        if text:
            blocks.append(text)
    note = _prompts.numbered(items)
    if blocks:
        note += _NL + "```" + _NL + (_NL + _NL).join(blocks) + _NL + "```"
    return note


def red_gate_key(prow):
    """The measured state a red-gate round answers: the heads the failing validate and check were measured on, and the merge conflict (its
    `<branch>:<base>` key) when the merge found one nobody has in hand. The same key is never sent twice."""
    key = "v:%s|c:%s" % (prow.get("validate_head") or "", prow.get("check_head") or "")
    merged = sorted(str(entry.get("key") or "") for _project, entry in _cause.open_merge_conflicts(prow))
    return key + ("|m:%s" % ",".join(merged) if merged else "")


def reconcile_only(reasons):
    """True for a round that only reconciles the branch with the base (every item `base`): bounded by `review.redgate.RECONCILE_ROUNDS` and its one
    owner card (`block_on_moving_base`), not by the `check` side budget - two rounds of that budget ended before the third reconcile could (2026-11-03)."""
    return bool(reasons) and all(r[0] == "base" for r in reasons) and _taskconflict.on()


def check_spent(prow, reasons):
    """Whether the `check` side budget stops this round (`fixbudget.spent`); never a reconcile-only round (`reconcile_only`)."""
    return not reconcile_only(reasons) and _fixbudget.spent(prow, "check")


def round_pending(prow, reasons=None):
    """True while the rig owes this room a red-gate round or has one out for it: a red reason (`cause.red_gate_reason`), not a reviewer's, a merged
    or a parked record, the `check` budget not spent, the ladder not ended (split, park).

    Such a room did not END BADLY: its work is unverified, not rejected - the rig's own round is still to tell it what is red. A new room for its task
    (the dispatcher lets one go when the round had a place for `cooloff.FIX_FIRST_MAX_H` and did not go) continues its branch
    (`panel.worktrees.redispatch_base`), it is not cut fresh from the base (2026-11-21: four rooms, four fresh branches, the same spec four times).
    Once the budget is spent the ladder decides, and the room's end is judged as any other (`outcome.attempt_ended_badly`)."""
    prow = prow or {}
    if prow.get("review_of") or _mergetruth.is_merged(prow) or prow.get("task_parked"):
        return False
    reasons = reasons if reasons is not None else _cause.red_gate_reason(prow)
    if not reasons or check_spent(prow, reasons):
        return False
    ladder_state = prow.get("ladder_state") if isinstance(prow.get("ladder_state"), dict) else {}
    return ladder_state.get("rung") not in ("split", "park")


def round_due(prow, reasons=None):
    """True when the rig itself owes this room a red-gate round (a red check, a base that conflicts, a merge conflict nobody has in hand) and will
    send it once the room has a place: `round_pending` and this measured state not answered yet (`red_gate_key`). THE reading the sweep
    (`sweeps.red_gate_candidates`), its place poll, the panel's card (`panel.rooms.task_cause_fields`), the dispatcher's hold and the lane reservation share."""
    prow = prow or {}
    reasons = reasons if reasons is not None else _cause.red_gate_reason(prow)
    return round_pending(prow, reasons) and prow.get("red_gate_told") != red_gate_key(prow)


def round_waits(prow, reasons=None):
    """`round_due` for a room whose work is not over by its record: it has a branch, is not merged, closed or retired (`places.ended_reason`), carries
    no mark that its work is over (`places.OVER_FLAGS`: abandoned, superseded, handed over, parked) and its branch was not declined (`parked`). THE
    predicate the bridge's place poll stamps, the reservation keeps a lane for and the dispatcher holds a task on: a hold never waits for a stamp
    nobody writes (the hourly sweep skips such a room too)."""
    prow = prow or {}
    if not prow.get("branch") or prow.get("parked") or _places.ended_reason(prow) or any(prow.get(flag) for flag in _places.OVER_FLAGS):
        return False
    return round_due(prow, reasons)


def wait_of(prow):
    """The bridge's stamp (`WAIT`) of the round due now; {} when there is none for this measured state."""
    prow = prow or {}
    wait = prow.get(WAIT) if isinstance(prow.get(WAIT), dict) else {}
    return wait if wait and wait.get("key") == red_gate_key(prow) else {}


def place_h(prow, now=None):
    """Hours since the bridge's poll first found the due round a free place; None when it has not (every lane or the project's places taken
    since the round fell due, or the poll has not run yet). `cooloff.FIX_FIRST_MAX_H` is timed from here, never from the dispatch."""
    at = float(wait_of(prow).get("place") or 0)
    if not at:
        return None
    return max(0.0, ((time.time() if now is None else now) - at) / 3600.0)


POLL_STALE_S = 2 * RED_GATE_KEEP_S      # the bridge's place poll is taken as stopped when it has not confirmed the round for this long (it refreshes every KEEP/3)


def poll_stale(prow, now=None):
    """True when the bridge's place poll is not confirming this round: no stamp for the measured state AND the gate red for `POLL_STALE_S` (`red_since`), or the last confirmation (`polled`) is older than
    `POLL_STALE_S`. The no-clock hold ("waits for a place") is only honest while the poll runs - a bridge that is down, a sweep that raises, or places that
    cannot be read would hold the task for ever - so the dispatcher falls back to the old dispatch-timed net (`cooloff.FIX_FIRST_MAX_H`) then."""
    now = time.time() if now is None else now
    wait = wait_of(prow)
    if not wait:
        # no stamp is NOT a stopped poll: a gate that just turned red has none until the first poll (within `RED_GATE_PLACE_POLL_S`), and the hold must keep
        # meanwhile - a room dispatched hours ago would otherwise be released to a new room on a fresh branch in that window. It is stale only once the gate
        # has been red for `POLL_STALE_S` with still no stamp; when no time of the measurement is on the record either, nothing proves it is young.
        since = red_since(prow)
        return since is None or now - since >= POLL_STALE_S
    return now - float(wait.get("polled") or 0) >= POLL_STALE_S


def red_since(prow):
    """Epoch of the latest measurement the red gate rests on (`validate_at`, `check_at`: the gate's own records, UTC ISO stamps), None when the record has none."""
    seen = [_places.epoch(prow.get(key)) for key in ("validate_at", "check_at")]
    seen = [at for at in seen if at]
    return max(seen) if seen else None


def reserves(prow, now=None):
    """True while the due red-gate round keeps a lane: `parked.waiting_rounds` lists it, so `places.admit` refuses a new room (`fix_first`) the lane
    that frees, and the bridge's next place poll sends the round there. Bounded twice by `RED_GATE_KEEP_S`: the bridge confirmed it waiting that
    recently (a bridge that stopped polling keeps no lane for anybody), and a round that already had its place keeps the lane only that long after
    it - one that did not go in that time runs when a lane frees, as every round does, and keeps none."""
    if not round_waits(prow):
        return False
    wait = wait_of(prow)
    if not wait:
        return False
    now = time.time() if now is None else now
    if now - float(wait.get("polled") or 0) >= RED_GATE_KEEP_S:
        return False
    place = float(wait.get("place") or 0)
    return not place or now - place < RED_GATE_KEEP_S


def stamp_wait(row, placed, now):
    """The bridge's place poll on the record `row` of a due round, in place (under `records.update_goal`): a new measured state starts a new stamp,
    the first free place (`placed`) is kept, `polled` is refreshed every `RED_GATE_KEEP_S / 3`. True when something changed (only then is it written)."""
    key = red_gate_key(row)
    wait = dict(row.get(WAIT)) if isinstance(row.get(WAIT), dict) else {}
    if wait.get("key") != key:
        row[WAIT] = {"key": key, "seen": now, "polled": now, "place": now if placed else 0}
        return True
    changed = False
    if placed and not wait.get("place"):
        wait["place"], changed = now, True
    if now - float(wait.get("polled") or 0) >= RED_GATE_KEEP_S / 3.0:
        wait["polled"], changed = now, True
    if changed:
        row[WAIT] = wait
    return changed


__all__ = ["BASE_CARRIED", "POLL_STALE_S", "RED_GATE_EXCERPT_CHARS", "RED_GATE_KEEP_S", "RED_GATE_LINES", "WAIT", "check_spent", "place_h", "poll_stale", "reconcile_only", "red_since",
           "red_gate_key", "red_gate_note",
           "reserves", "round_due", "round_pending", "round_waits", "stamp_wait", "wait_of"]
