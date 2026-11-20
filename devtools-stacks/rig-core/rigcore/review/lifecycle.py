"""`rigcore.review.lifecycle` - three small rules of a reviewer room's life (research 2026-10-04, why the review never
approves): what it is called, when a new one is not wanted, and what happens when it hangs.

* `room_title` - the room is named after the TASK, never after a canvas conversation title, which the canvas derives
  from the first user message (771df0f5 was titled with a whole fix block).
* `unchanged_head` - the branch head has not moved since the last verdict, so a new review would only repeat it:
  the verdict stands and the card says so (262ab040 was judged twice on head 528f215).
* `release_stuck` - a reviewer the watchdog retired for being stuck must not keep the parent's `review_cid` lock, and
  its lane is marked used so the one retry of that review round lands on another lane.
"""
import re

import rigcore.common.i18n as _i18n
from rigcore import records as _records

_TASK_BRANCH = re.compile(r"^task/(.+)-[0-9a-f]{8}$")
_TASK_ID = re.compile(r"\w[\w.-]{0,79}")


def room_title(cid, row, branch=None):
    """`review: <task id>` (the Ukrainian text is in the catalogue): the goal record's `task`, else the id inside the `task/<id>-<cid8>` branch name, else the
    first 8 characters of the cid. A value that is not a plain id (spaces, a message body) is not used."""
    name = str((row or {}).get("task") or "").strip()
    if not _TASK_ID.fullmatch(name):
        found = _TASK_BRANCH.match(str(branch or (row or {}).get("branch") or ""))
        name = found.group(1) if found and _TASK_ID.fullmatch(found.group(1)) else ""
    return _i18n.t("review.lifecycle.room_title", name=name or str(cid)[:8])


def unchanged_head(row, head):
    """"" when a review of `head` is new work; else the sentence that says the last verdict already covers it.

    Not for an heir that carries no verdict (2026-11-20, room 9f67880b): the fix round of cc56172c finished without moving the head, the heir's record had only the
    parent's `review_head`, so the merge gate said "the approval is not valid on this head - a new review is needed" and this said "no new review, the previous one
    stands (verdict in record)" - for 22 h, the verdict being nowhere in that record. The heir's head gets its own round."""
    row = row or {}
    if not head or not int(row.get("review_rounds") or 0):
        return ""
    if str(row.get("review_verdict") or "") == "no_verdict" and not (row.get("review_ok") or row.get("review_overruled")):
        return ""       # a round that ended with no verdict (the step limit, an empty answer) judged nothing: the head is still unread, and the retry the landing asks for must be allowed
    if row.get("inherit_of") and not (row.get("review_verdict") or row.get("review_ok") or row.get("review_overruled")):
        return ""       # an heir (a fix round's room) that holds no verdict of its own: the copied `review_head` is its parent's verdict, which this record cannot show
    if head in (row.get("review_head"), row.get("review_ok_head"), row.get("review_last_head")):
        return _i18n.t("review.lifecycle.unchanged_head", head=str(head)[:8],
                       verdict=row.get("review_verdict") or _i18n.t("review.lifecycle.verdict_in_record"))
    return ""


def duplicate_verdict(rrow, prow):
    """"" when a reviewer's verdict is a round of its own; else why it only repeats one: the head it read (`review_read_head`,
    written when it started) is the head the task's last landed verdict judged (`review_last_head`), and that verdict landed
    after this reviewer started. Measured 2026-10-10: three reviewers of a1f3492c, started side by side and retried by the
    watchdog, landed rounds 3, 4 and 5 on one head within seven minutes - the round count rose with no fix in between, and they
    held all three review lanes while other rooms' fix rounds waited for a place."""
    rrow, prow = rrow or {}, prow or {}
    read, judged = str(rrow.get("review_read_head") or ""), str(prow.get("review_last_head") or "")
    history = prow.get("review_rounds_history") or []
    last = history[-1] if history and isinstance(history[-1], dict) else {}
    try:
        started, landed = float(rrow.get("review_started") or 0), float(last.get("at") or 0)
    except (TypeError, ValueError):
        return ""
    if not (read and judged and started and landed) or read != judged or landed < started:
        return ""
    return _i18n.t("review.lifecycle.duplicate_verdict", head=read[:8], round=last.get("round") or "?")


def release_stuck(parent, rrow):
    """Unlink the retired reviewer (record `rrow`) from `parent` (`review_cid`) and mark its lane used. True when a retry on
    another lane may start: once per review round (`reviewer_retry_round`)."""
    lane = str((rrow or {}).get("review_lane") or "")
    out = {"retry": False}

    def apply(prow):
        prow.pop("review_cid", None)
        prow["review_rotate"] = True      # the retry must not keep the lane that just hung (`independence`)
        if lane and lane not in (prow.get("review_models") or []):
            prow["review_models"] = list(prow.get("review_models") or []) + [lane]
        rounds = int(prow.get("review_rounds") or 0)
        out["retry"] = prow.get("reviewer_retry_round") != rounds
        if out["retry"]:
            prow["reviewer_retry_round"] = rounds
        return prow
    _records.update_goal(parent, apply)
    return out["retry"]


SETTLED_KEYS = ("settled_head", "settled_at", "settled_sig", "merge_asked", "merge_asked_key")


def reopen_review(row):
    """Make a head that was settled WITHOUT ever being reviewed reviewable again, in place. True when it changed something.

    goal-watch settles a head once the merge question is asked; before the fix of 2026-10-12 it also did so when the reviewer could not
    start because every lane was busy (pf-04, room 6fa7fc88, head f18db42f: a strong attempt that was never read). Nothing reviews such a
    head afterwards. This clears the settling (and the merge question that followed it) so the next goal-watch pass starts the review.
    Idempotent: a head that a verdict already judged (`review_last_head`), an approved room, a room with a reviewer reading it, and a
    record with nothing settled are left exactly as they are."""
    head = str(row.get("settled_head") or "")
    if not head or head == "-" or row.get("review_ok") or row.get("review_cid"):
        return False
    if head == str(row.get("review_last_head") or ""):
        return False
    for key in SETTLED_KEYS:
        row.pop(key, None)
    row["review_reopened_head"] = head
    return True


__all__ = ["duplicate_verdict", "release_stuck", "reopen_review", "room_title", "unchanged_head"]
