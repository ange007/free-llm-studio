"""`rigcore.review.redgate` - an automatic fix round for a red gate under an ok (or absent) review.

The failing lines of validate, the task check and the run go to the room as numbered items (`red_gate_note`); the same failure twice
(`red_gate_signature`) blocks the room for the owner instead of sending a third round (`block_on_repeated_red_gate`), and
`red_gate_block_lifted` clears that block when its park is gone."""
import hashlib
import re

from rigcore import admission as _admission
from rigcore import common as _common
import rigcore.actions.result as _result
import rigcore.common.cause as _cause
import rigcore.common.config as _config
import rigcore.common.editsig as _editsig
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.i18n as _i18n
import rigcore.common.parked as _parked
import rigcore.common.redgatedue as _redgatedue
import rigcore.common.taskconflict as _taskconflict
import rigcore.gate.landing as _landing
import rigcore.gate.refresh as _refresh
from rigcore import notify as _notify
from rigcore import outcome as _outcome
from rigcore import records as _records
from rigcore import room as _room
import rigcore.review.carryblock as _carryblock
import rigcore.review.fixround as _revfixround


# moved to `common.redgatedue` (2026-11-22): the dispatcher's hold, the lane reservation and the panel read the same answers there, from the record alone
RED_GATE_LINES = _redgatedue.RED_GATE_LINES
RED_GATE_EXCERPT_CHARS = _redgatedue.RED_GATE_EXCERPT_CHARS
red_gate_note = _redgatedue.red_gate_note
red_gate_key = _redgatedue.red_gate_key
round_due = _redgatedue.round_due


RED_GATE_SAME_VERDICTS = 2                                      # the second identical red verdict is not answered with another round: it blocks the room


def _failure_identity(excerpt):
    """What fails, as text: the failing test names the runner printed (`result.failing_ids`), else a hash of the excerpt with colour codes, durations and
    whitespace removed. None when there is nothing to identify it by - that verdict is never "the same"."""
    ids = _result.failing_ids(excerpt) if excerpt else None
    if ids:
        return "ids:" + ";".join(sorted(ids))
    flat = re.sub(r"\b\d+(?:\.\d+)?\s*m?s\b", "", _outcome.squash(excerpt)).strip()
    return "x:" + hashlib.sha1(flat.encode("utf-8")).hexdigest()[:16] if flat else None


def red_gate_signature(reasons):
    """The identity of a red gate: for each source (validate, check, run) WHAT fails, never the summary line (a red check's line is its command and
    exit code, identical for every red run; validate's is `N ok, 1 FAIL (file)`). None when any part has no readable identity: real progress is not
    mistaken for a loop. A conflict with the base (`base`) is its conflict key (`cause.conflict_key`: the files AND the base head they conflicted
    against), so a base that moved is a new failure - the file list alone read a base moving twice on one hot file as "the same failure" (2026-11-03)."""
    parts = []
    for r in reasons:
        if r[0] == "base" and len(r) > 3 and r[3] and _taskconflict.on():
            parts.append("base:k:%s" % hashlib.sha1(str(r[3]).encode("utf-8")).hexdigest()[:16])
            continue
        identity = _failure_identity(r[2] if len(r) > 2 else "")
        if identity is None:
            return None
        parts.append("%s:%s" % (r[0], identity))
    return "|".join(parts) or None


def red_gate_repeated(prow, reasons):
    """Whether this very failure was already answered with a round (RED_GATE_SAME_VERDICTS - 1 times) and the room is not yet blocked for it."""
    same = prow.get("red_gate_same") if isinstance(prow.get("red_gate_same"), dict) else {}
    sig = red_gate_signature(reasons)
    return bool(sig) and same.get("sig") == sig and int(same.get("count") or 0) >= RED_GATE_SAME_VERDICTS - 1 and prow.get("red_gate_blocked") != sig


def block_on_repeated_red_gate(parent, prow, reasons):
    """The room was sent a round for this very failure and it is red with the identical failure again: stop, mark the room blocked with the
    failure for the owner (an owner park on its task, `PARK_RED_GATE_SAME`, and `task_parked` on the record). Room 3f81a39d looped 8 audits
    on a check that crashes on a file outside the task's FILES - no room edit can turn that green. Budget exhaustion with a changing failure
    is not this: the ladder decides it. True when the room was blocked."""
    if not red_gate_repeated(prow, reasons):
        return False
    sig = red_gate_signature(reasons)
    why = "the same failure again after a fix round: %s" % " - ".join(
        " ".join(str(part).split())[:100] for part in (reasons[0][2], reasons[0][1]) if part)
    project, task = (_records.row_projects(prow) or [""])[0], str(prow.get("task") or "")
    try:
        if task:
            _parked.park(_config.SNAP_DIR, project, task, _cause.PARK_RED_GATE_SAME, why, parent, str(prow.get("branch") or ""))
    except Exception as e:                                       # noqa: BLE001 - the blocked outcome below is still recorded
        _common.log("fixes:", "%s: the park was not written: %s" % (str(parent)[:8], str(e)[:100]))
    def mark(fresh):
        fresh["outcome"], fresh["outcome_note"] = "blocked", why[:200]
        fresh["red_gate_blocked"] = sig
        fresh["task_parked"] = _cause.PARK_RED_GATE_SAME
        return fresh
    _records.update_goal(parent, mark)
    try:
        _notify.card_note(parent, _i18n.t("review.reviewer.red_gate_blocked", why=why))
    except Exception:                                            # noqa: BLE001
        pass
    _common.log("fixes:", "%s: blocked - %s" % (str(parent)[:8], why))
    return True


RECONCILE_ROUNDS = 3                                            # reconcile rounds one branch gets against a base that keeps moving, then one owner card


_reconcile_only = _redgatedue.reconcile_only
_check_spent = _redgatedue.check_spent


def _reconciled(prow):
    """How many reconcile rounds (rounds with a `base` item) this room's branch has had (`reconcile_rounds`, kept per branch)."""
    seen = prow.get("reconcile_rounds") if isinstance(prow.get("reconcile_rounds"), dict) else {}
    return int(seen.get("count") or 0) if seen.get("branch") == str(prow.get("branch") or "") else 0


def block_on_moving_base(parent, prow, reasons):
    """The branch had `RECONCILE_ROUNDS` reconcile rounds and the base it must merge into has moved on again (a new conflict key: `round_due` only lets
    a new measured state through): the base moves faster than the branch, and a fourth round would chase it. One owner card - a park
    `PARK_BASE_MOVES` and `task_parked` on the record, lifted like the same-failure block (`red_gate_block_lifted`) - never one per round. True when
    the room was blocked now."""
    if not _taskconflict.on() or not any(r[0] == "base" for r in reasons) or _reconciled(prow) < RECONCILE_ROUNDS:
        return False
    if prow.get("task_parked") or prow.get("red_gate_blocked"):
        return False
    files = sorted({f for r in reasons if r[0] == "base" for f in str(r[2] or "").splitlines() if f})
    why = "the base moves faster than the branch: %d reconcile rounds and the base moved on again (%s) - rebase it by hand, cut the task smaller or park it" % (
        _reconciled(prow), ", ".join(files)[:200] or "?")
    project, task = (_records.row_projects(prow) or [""])[0], str(prow.get("task") or "")
    try:
        if task:
            _parked.park(_config.SNAP_DIR, project, task, _cause.PARK_BASE_MOVES, why, parent, str(prow.get("branch") or ""))
    except Exception as e:                                       # noqa: BLE001 - the blocked outcome below is still recorded
        _common.log("fixes:", "%s: the park was not written: %s" % (str(parent)[:8], str(e)[:100]))

    def mark(fresh):
        fresh["outcome"], fresh["outcome_note"] = "blocked", why[:200]
        fresh["red_gate_blocked"] = "base_moves:%s" % red_gate_key(fresh)
        fresh["task_parked"] = _cause.PARK_BASE_MOVES
        return fresh
    _records.update_goal(parent, mark)
    try:
        _notify.card_note(parent, _i18n.t("review.reviewer.red_gate_blocked", why=why))
    except Exception:                                            # noqa: BLE001
        pass
    _common.log("fixes:", "%s: blocked - %s" % (str(parent)[:8], why))
    return True


def close_done_conflicts(parent, prow):
    """The open merge conflicts of the room that name its task's own `done/` file and whose task the task-done probe finds done on the base
    (`landing.conflict_state`) are marked `task_done` on the record: nothing to resolve, no round - the task-done sweep (`superseded.run_done`) closes
    the room and keeps its branch. True when one was marked (the caller reads the record again)."""
    marked = {}
    for project, entry in _cause.open_merge_conflicts(prow):
        if _landing.conflict_state(prow, project, entry.get("files") or [], "") == _taskconflict.TASK_DONE_STATE:
            marked[project] = dict(entry, state=_taskconflict.TASK_DONE_STATE)
    if not marked:
        return False

    def put(fresh):
        fresh["conflicts"] = dict(fresh.get("conflicts") or {}, **marked)
        return fresh
    _records.update_goal(parent, put)
    _common.log("fixes:", "%s: the conflict names the task's own done/ file and the task is done on the base: no round, the branch is closed as done (%s)"
                % (str(parent)[:8], ", ".join(sorted(marked))))
    return True


def red_gate_block_lifted(cid, row):
    """True (and the block cleared from the record: `task_parked`, the `blocked` outcome, the identity counters) when this room's red-gate park
    (the same failure, or a base that moves faster than the branch: `cause.RED_GATE_BLOCKS`) is no longer in force: its entry is gone or replaced,
    or the owner's `cleared_on` is dated on or after it."""
    row = row or {}
    kind = row.get("task_parked")
    if kind not in _cause.RED_GATE_BLOCKS:
        return False
    project, task = (_records.row_projects(row) or [""])[0], str(row.get("task") or "")
    park = _parked.read_parks(_config.SNAP_DIR).get("%s/%s" % (project, task)) or {}
    if park.get("kind") == kind and park.get("cid") == str(cid)[:8]:
        fields = _admission.task_file_state(project, task)[0]
        if not _parked.lifted(park, _editsig.cleared_used(_config.SNAP_DIR, project, task, (fields or {}).get("cleared_on"))):
            return False
    def clear(fresh):
        fresh.pop("task_parked", None)
        if fresh.get("outcome") == "blocked" and fresh.get("red_gate_blocked"):
            fresh["outcome"], fresh["outcome_note"] = "", ""
        for key in ("red_gate_blocked", "red_gate_same", "reconcile_rounds"):
            fresh.pop(key, None)
        return fresh
    _records.update_goal(cid, clear)
    return True


def red_gate_fix_round(parent, prow=None, reasons=None):
    """One automatic fix round, in the room's own room, for a red gate under an ok (or absent) review - the cases the review sweep never sends.

    Counted in the `check` side budget (`fixbudget`, `SIDE_CAP`); a spent budget sends nothing and the ladder decides as before. At most one
    round per measured state (`red_gate_key`). Returns True when the note was delivered. No lane switch and no `fix_rounds_history`
    entry: this is not a rejection of the work by a review, so neither the ladder nor `settle_fix_round`'s refund of a review round applies."""
    prow = prow if prow is not None else (_records.recall_goal(parent) or {})
    reasons = reasons if reasons is not None else _cause.red_gate_reason(prow)
    if not reasons or prow.get("task_parked") or _records.project_policy(_records.row_projects(prow)) == "off":
        return False
    if close_done_conflicts(parent, prow):                       # the task is done on the base: its conflict is nobody's to resolve
        prow = _records.recall_goal(parent) or prow
        reasons = _cause.red_gate_reason(prow)
        if not reasons:
            return False
    if block_on_repeated_red_gate(parent, prow, reasons) or block_on_moving_base(parent, prow, reasons):
        return False
    if _check_spent(prow, reasons) or not prow.get("branch"):
        return False
    try:
        refreshed = _refresh.before_round(parent, prow)           # a branch far behind the base, red in a file it may not edit: the base comes in first
    except Exception as e:                                       # noqa: BLE001 - the round does not depend on it
        refreshed = ""
        _common.log("fixes:", "%s: the base refresh failed: %s" % (str(parent)[:8], str(e)[:100]))
    if refreshed == "merged":
        return False                                             # the head moved: the check is measured again, a round answers what is still red
    if refreshed:
        prow = _records.recall_goal(parent) or prow              # a conflict is on the record now: the round's brief names the files
        reasons = _cause.red_gate_reason(prow)
        if not reasons:
            return False
    key = red_gate_key(prow)
    if prow.get("red_gate_told") == key or not _revfixround.has_place(parent, prow):
        return False
    if any(r[0] == "base" for r in reasons):
        # the room may not run `git merge` (`deny-git-writes`): the rig starts the merge of the base in its tree and the round only resolves the markers
        if _refresh.reconcile_branch(parent, prow).get("state") != "marked":
            return False                                         # `merged`: the head moved, the gate measures again; else not now - the sweep asks again
        reasons = _cause.red_gate_reason(_records.recall_goal(parent) or prow) or reasons
    fresh = _records.recall_goal(parent) or {}
    note = red_gate_note(reasons)
    # studio-room-check-evidence (2026-11-29): the round that answers the red gate also carries the targeted check that proves it on
    # the new head, so a broad suite green never stands for the one line that was red (`review.carryblock`).
    carried = _carryblock.acceptance_note(fresh)
    if carried:
        note += _common.NL + _common.NL + carried
    if fresh.get("task_parked") or not _room.deliver_review(parent, prow["branch"], note):
        return False
    def count(fresh):
        if not _reconcile_only(reasons):                         # a reconcile round is bounded by RECONCILE_ROUNDS, not the check budget
            _fixbudget.bump(fresh, "check")
        fresh["red_gate_told"] = key
        same = fresh.get("red_gate_same") if isinstance(fresh.get("red_gate_same"), dict) else {}
        sig = red_gate_signature(reasons)
        fresh["red_gate_same"] = ({"sig": sig, "count": int(same.get("count") or 0) + 1 if same.get("sig") == sig else 1} if sig else {})
        if any(r[0] == "base" for r in reasons):                 # one more reconcile round of this branch (`block_on_moving_base` reads it)
            fresh["reconcile_rounds"] = {"branch": str(fresh.get("branch") or prow.get("branch") or ""), "count": _reconciled(dict(fresh, branch=fresh.get("branch") or prow.get("branch"))) + 1}
        return fresh
    _records.update_goal(parent, count)
    try:
        _notify.card_note(parent, _i18n.t("review.reviewer.red_gate_round", sources=", ".join(r[0] for r in reasons)))
    except Exception:                                            # noqa: BLE001
        pass
    _common.log("fixes:", "%s: automatic fix round for a red gate (%s)" % (str(parent)[:8], ", ".join(r[0] for r in reasons)))
    return True


__all__ = ['RECONCILE_ROUNDS', 'RED_GATE_EXCERPT_CHARS', 'RED_GATE_LINES', 'RED_GATE_SAME_VERDICTS', 'block_on_moving_base', 'block_on_repeated_red_gate', 'close_done_conflicts', 'round_due', 'red_gate_block_lifted', 'red_gate_fix_round', 'red_gate_key', 'red_gate_note', 'red_gate_repeated', 'red_gate_signature']
