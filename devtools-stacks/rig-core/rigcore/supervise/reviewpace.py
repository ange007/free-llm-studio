"""`rigcore.supervise.reviewpace` - tell a live reviewer where it stands, with the nudges a work room already gets.

A reviewer has no topic of its own, so the events loop never walks it (`review.watch`), and the two nudges that keep a work room from
burning its steps never reached it: the budget rungs (`nudges.nudge_budget`) and the loop advice for a repeated test run
(`testloop.nudge_repeated_tests`). Reviewer 180df90e used 80 of 80 steps on 97 terminal calls and 22 test runs and never submitted
(2026-10-18). This pass runs both for every reviewer that is `running`, with reviewer wording, keeping what it has said on the reviewer's
own goal record. A reviewer that has submitted its verdict, or is not running, is left alone: a message to a stopped room would resume it."""
import time

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.testruns as _testruns
from rigcore import notify as _notify
from rigcore import records as _records
import rigcore.review.spent as _revspent
import rigcore.review.verdict as _revverdict
import rigcore.supervise.nudges as _nudges
import rigcore.supervise.testloop as _testloop

_DUE = [0.0]


def pace_reviewer(rcid, parent):
    """One reviewer's pass: count its new steps, tell it where it stands, and say so about a repeated test run. True when it said something."""
    if str(_canvas.conversation_status(rcid) or "").lower() != "running":
        return False
    row = _records.recall_goal(rcid) or {}
    since = row.get("pace_ts")
    fresh = _canvas._newer_than(_canvas.fetch_events(rcid, since=since, kinds=["ActionEvent"], limit=100), since)
    if any(_revverdict.review_tool_call(e) for e in fresh):
        return False                                              # it has submitted: nothing is left to hurry
    newest = max([e.get("timestamp") or "" for e in fresh] or [""])
    if newest and newest != since:
        _records.update_goal(rcid, lambda fresh_row: fresh_row.__setitem__("pace_ts", newest) or fresh_row)
    key = "reviewer:" + str(rcid)
    chat_id, thread = _notify.conv_target(parent)
    said = bool(_nudges.nudge_budget(key, rcid, chat_id, thread, fresh, role=_nudges.ROLE_REVIEWER))
    if any(_testruns.is_test_call(e) for e in fresh):
        said = bool(_testloop.nudge_repeated_tests(key, rcid, chat_id, thread, _revspent.reviewer_events(rcid),
                                                   role=_nudges.ROLE_REVIEWER)) or said
    return said


def pace_reviewers(now=None):
    """Run `pace_reviewer` for every reviewer record that has not landed its verdict, at most every `REVIEWER_PACE_EVERY` seconds.
    One reviewer that cannot be read does not stop the rest. Returns how many were told something."""
    now = time.time() if now is None else now
    if now < _DUE[0]:
        return 0
    _DUE[0] = now + _config.REVIEWER_PACE_EVERY
    told = 0
    for rcid, row in list(_records.iter_goals()):
        parent = row.get("review_of")
        if not parent or row.get("verdict_taken"):
            continue
        try:
            told += 1 if pace_reviewer(str(rcid), parent) else 0
        except Exception as e:                                    # noqa: BLE001 - the next reviewer is still owed its pass
            _common.log("review pace:", "%s: %s" % (str(rcid)[:8], str(e)[:100]))
    return told


__all__ = ["pace_reviewer", "pace_reviewers"]
