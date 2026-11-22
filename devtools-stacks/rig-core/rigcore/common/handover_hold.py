"""`rigcore.common.handover_hold` - when a room that wants to hand its task to a new room must wait, and for what. The rule has no I/O;
the one small store of the per-branch memory (`branch_record`, `branch_update`) is the only file it touches.

Two paths make a room hand a task to an heir (`handover._hand_over`): the ceiling handover (the room's history has grown)
and the clean round (a fix round in a fresh room). Both create the heir first and put it on the predecessor's branch
afterwards. When that fails - the heir stayed on its own `openhands/<cid>` branch, the predecessor's tree would not let
go, the canvas did not know the heir - the heir is deleted and the predecessor goes on as it was. Nothing in that
changed the reason, so the next pass opened the next heir. The only memory of the failure was a ten-minute timer held
in the bridge's process memory (gone at every restart): on 2026-10-04 room 70993e8b (php-foundation, task pf-03) opened
six heirs in eight hours, each deleted within minutes, and `rigcore.common.places` did not see them because an heir is
not a second room but a replacement.

The memory now lives in the predecessor's goal record, as two keys:

    handover_fails  [{at, kind, branch, why}, ...]  the failures of this predecessor, newest last (at most FAILS_KEPT)
    handover_hold   {kind, branch, why, since, n}   set when the last HOLD_AFTER failures are the same kind on the same branch

`ready(row, now)` is the whole decision. A failure is retried once, after RETRY_SECONDS; the same failure twice holds the
handover until the reason changes: the predecessor's branch is another one, a handover succeeds (`cleared`), the branch is found free
(`lift`, only for a hold set because another tree held it: `about_holder`; any other hold is TTL-only), or BRANCH_HOLD_SECONDS pass (then one more trial; if it fails, the hold is set again from that moment). A failure that opened no room
(the canvas refused to create the heir) never holds: nothing is lost by trying again, and the delay is the retry.

The same two keys are also kept PER BRANCH (`<snapshots>/handover-branches.json`, `{branch: {handover_fails, handover_hold}}`), because
the failure is a property of the branch and not of the predecessor (2026-11-21: two rooms of one task stood on one branch,
each its own predecessor, each burned its own pair of heirs - four deleted heirs for one `already used by worktree`). `ready` and
`failed` take the branch's record as `shared`: the failures of every predecessor on the branch are counted together, so one task
makes at most HOLD_AFTER dead heirs, whoever the predecessor is.
"""
import os

import rigcore.common.filestore as _fs

RETRY_SECONDS = 600.0
BRANCH_HOLD_SECONDS = 6 * 3600.0  # a hold lapses after this: a hold only a successful hand-over clears is a hold nothing can lift, since the hold prevents exactly that (6 h: the span a paused room keeps its place)
BRANCH_HELD_NOTICE_AFTER = 3      # the owner is told, once, at the Nth BRANCH_HELD delay in a row on one branch: a holder that never lets go is not a silent retry for ever
HOLD_AFTER = 2
FAILS_KEPT = 6
BRANCH_FILE = "handover-branches.json"
BRANCHES_KEPT = 64                # the branches with the newest failures are kept, the rest forgotten
# the failures that leave a deleted heir behind; the creation failure leaves nothing and is only delayed
OPENS_ROOM = ("handover_switch_failed", "handover_release_failed", "handover_heir_missing")
# the branch is held by ANOTHER room's tree: no heir is created at all, so it only delays (RETRY_SECONDS), it never holds
BRANCH_HELD = "handover_branch_held"


def ready(row, now, shared=None):
    """`(True, "")` when a handover may be tried now, else `(False, "held" | "wait")`. `shared` is the branch's own record
    (`branch_record`): a hold or a recent failure of ANOTHER predecessor on the same branch counts as this row's own."""
    row = row or {}
    if row.get("task_parked"):
        return False, "parked"                                    # given to the owner (`rigcore.common.parked`): no heir, no clean round
    shared = shared or {}
    for source in (row, shared):
        if _hold_live(source.get("handover_hold"), row.get("branch"), now):
            return False, "held"
    newest = 0.0
    if row.get("handover_fails"):
        newest = float(row["handover_fails"][-1].get("at") or 0)
    for fail in shared.get("handover_fails") or []:
        if fail.get("branch") == row.get("branch"):
            newest = max(newest, float(fail.get("at") or 0))
    if newest and newest + RETRY_SECONDS > now:
        return False, "wait"
    return True, ""


def _hold_live(hold, branch, now):
    """True when `hold` is a hold on `branch` that has not lapsed (`BRANCH_HOLD_SECONDS` after it was set)."""
    return bool(hold) and hold.get("branch") == branch and float(hold.get("since") or 0) + BRANCH_HOLD_SECONDS > now


def hold_live(hold, branch, now):
    """`_hold_live`, public: a hold on `branch` that has not lapsed."""
    return _hold_live(hold, branch, now)


# what git says when a checkout is refused because another tree has the branch (the wording differs between git versions)
HOLDER_WORDS = ("already used by worktree", "already checked out", "held by ")


def about_holder(hold):
    """True when the hold was set because ANOTHER tree held the branch (the switch git refused for it) - a hold the branch being free again ends.
    A hold about anything else (the predecessor's tree that would not let go, a heir the canvas did not know) is TTL-only."""
    hold = hold or {}
    if hold.get("kind") == BRANCH_HELD:
        return True
    return hold.get("kind") == "handover_switch_failed" and any(word in str(hold.get("why") or "") for word in HOLDER_WORDS)


def held_streak(rec, branch):
    """How many BRANCH_HELD delays in a row (newest last) the record has for `branch`: another kind of failure ends the streak."""
    count = 0
    for fail in reversed(list((rec or {}).get("handover_fails") or [])):
        if fail.get("kind") != BRANCH_HELD or fail.get("branch") != branch:
            break
        count += 1
    return count


def lift(rec):
    """The branch has no other holder: its hold and its BRANCH_HELD delays mean nothing now (in place). Failures of other kinds stay, as their own delay.
    The caller lifts a LIVE hold only when it `about_holder`; a lapsed hold is lifted whatever it was about."""
    rec.pop("handover_hold", None)
    kept = [f for f in (rec.get("handover_fails") or []) if f.get("kind") != BRANCH_HELD]
    if kept:
        rec["handover_fails"] = kept
    else:
        rec.pop("handover_fails", None)


def _note_failure(rec, kind, branch, why, now):
    """One failure into `rec` (a row or a branch record), in place; True when it is the one that sets the hold."""
    fails = list(rec.get("handover_fails") or [])
    fails.append({"at": now, "kind": kind, "branch": branch, "why": why})
    rec["handover_fails"] = fails[-FAILS_KEPT:]
    last = rec["handover_fails"][-HOLD_AFTER:]
    same = len(last) == HOLD_AFTER and kind in OPENS_ROOM and all(
        f.get("kind") == kind and f.get("branch") == branch for f in last)
    if not same or _hold_live(rec.get("handover_hold"), branch, now):
        return False
    rec["handover_hold"] = {"kind": kind, "branch": branch, "why": why, "since": now, "n": len(rec["handover_fails"])}
    return True


def failed(row, kind, branch, why, now, shared=None):
    """Record one failed handover in `row` (in place) and, with `shared`, in the branch's record (in place) too. True when this
    failure is the one that sets a hold: with `shared` the failures of every predecessor on the branch count together."""
    branch, why = str(branch or ""), str(why or "")[:160]
    mine = _note_failure(row, kind, branch, why, now)
    if shared is None:
        return mine
    theirs = _note_failure(shared, kind, branch, why, now)
    if _hold_live(shared.get("handover_hold"), branch, now) and not _hold_live(row.get("handover_hold"), branch, now):
        row["handover_hold"] = dict(shared["handover_hold"])      # the branch is held: so is this predecessor
        return True
    return mine or theirs


def cleared(row, shared=None):
    """A handover succeeded: the reason is gone, and so is the memory of it (in place; the branch's record too)."""
    for rec in (row, shared):
        if rec is not None:
            rec.pop("handover_fails", None)
            rec.pop("handover_hold", None)


# ------------------------------------------------------------------ the per-branch store

def _branch_path(snap_dir):
    return os.path.join(str(snap_dir), BRANCH_FILE)


def branch_record(snap_dir, branch):
    """A copy of the branch's record: `{}` when it has none, or the store is missing or unreadable (no memory is no hold)."""
    if not (snap_dir and branch):
        return {}
    data = _fs.read_json(_branch_path(snap_dir), default={}, want=dict)
    rec = data.get(str(branch))
    return dict(rec) if isinstance(rec, dict) else {}


def branch_update(snap_dir, branch, fn):
    """Read the branch's record fresh, apply `fn(record)` under the store's lock, write it back (an empty record is dropped, only the
    BRANCHES_KEPT branches with the newest failure are kept). Returns what `fn` returned, None when the store could not be written (never
    raises: a memory that cannot be kept must not stop the handover that reports into it)."""
    if not (snap_dir and branch):
        return None
    out = []

    def newest(rec):
        return max([float(f.get("at") or 0) for f in (rec.get("handover_fails") or [])] or [0.0])

    def go(data):
        rec = dict(data.get(str(branch)) or {})
        out.append(fn(rec))
        if rec:
            data[str(branch)] = rec
        else:
            data.pop(str(branch), None)
        for name in [n for n, r in data.items() if not isinstance(r, dict)]:
            data.pop(name, None)
        for name in sorted(data, key=lambda n: newest(data[n]), reverse=True)[BRANCHES_KEPT:]:
            data.pop(name, None)
        return data

    try:
        _fs.update_json(_branch_path(snap_dir), go, default={}, want=dict)
    except (OSError, ValueError, TimeoutError):
        return None
    return out[0] if out else None


__all__ = ["BRANCH_FILE", "BRANCHES_KEPT", "BRANCH_HELD", "BRANCH_HELD_NOTICE_AFTER", "BRANCH_HOLD_SECONDS", "FAILS_KEPT", "HOLD_AFTER", "OPENS_ROOM", "RETRY_SECONDS",
           "HOLDER_WORDS", "about_holder", "branch_record", "branch_update", "cleared", "failed", "hold_live", "held_streak", "lift", "ready"]
