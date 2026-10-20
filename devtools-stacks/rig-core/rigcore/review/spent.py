"""`rigcore.review.spent` - how a reviewer's steps went, and what the next reviewer inherits when they ran out.

Reviewer 180df90e (2026-10-18) spent its 80 steps on 97 terminal calls and 22 test runs and ended on `MaxIterationsReached` with no
verdict; a message sent to it afterwards gave it 39 more steps and still none, and the second reviewer started from zero and ran the
same suite. Two rules follow:

* a reviewer that ended on its step limit gave no verdict: its round is void (`landing.land_reviewer_verdict`), it is not nudged back to life;
* the first reviewer's last test run goes into the next one's brief (`carry_block`), for as long as the head has not moved.
"""
from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.i18n as _i18n
import rigcore.common.testruns as _testruns
from rigcore import records as _records
from rigcore import room as _room

CARRIED_KEY = "review_carried_test"         # on the task's record: {"head", "call", "exit_code", "output"}
_KINDS = ["ActionEvent", "ObservationEvent", "ConversationErrorEvent"]


def reviewer_events(rcid, limit=200):
    """The reviewer's actions, their observations and its errors, oldest first; [] when they cannot be read."""
    try:
        return _canvas.fetch_events(rcid, kinds=_KINDS, limit=limit) or []
    except Exception as e:                                        # noqa: BLE001
        _common.log("review:", "%s: its events cannot be read: %s" % (str(rcid)[:8], str(e)[:80]))
        return []


def ended_on_max_steps(rcid):
    """Whether this reviewer's newest act was reaching its step limit."""
    return _room.max_steps_stop(reviewer_events(rcid, limit=60))


def remember_last_test(parent, rcid, head):
    """Keep the last test run `rcid` made on the task's record, bound to the `head` it read. True when there was one to keep."""
    run = _testruns.last_run(reviewer_events(rcid))
    if not run or not parent or not head:
        return False
    _records.update_goal(parent, lambda row: row.__setitem__(CARRIED_KEY, dict(run, head=str(head))) or row)
    _common.log("review:", "%s: the last test run of reviewer %s is kept for the next one" % (str(parent)[:8], str(rcid)[:8]))
    return True


def carry_block(row, head):
    """The brief paragraph that hands the previous reviewer's last test run to this one - "" when none was kept or the head moved since."""
    kept = (row or {}).get(CARRIED_KEY) or {}
    if not kept.get("call") or not head or str(kept.get("head") or "") != str(head):
        return ""
    return _i18n.tr("review_prior_test", kept["call"], kept.get("exit_code") if kept.get("exit_code") is not None else "unknown",
                    kept.get("output") or "(no output)")


__all__ = ["CARRIED_KEY", "carry_block", "ended_on_max_steps", "remember_last_test", "reviewer_events"]
