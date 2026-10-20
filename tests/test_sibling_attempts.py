"""Sibling attempts are superseded when one merges (bridge.py `sibling_attempts` /
`supersede_sibling_attempts`) - the legacy-facing half of "one branch per task": existing duplicates
from before the 2026-09-27 rule (pie-js-15's 902c23b8/0c6429f5 pair) are still read off disk directly,
and the moment either one merges the other is marked `superseded_by`, its project claim freed, and -
if still running - stopped.
"""


def _goal(**fields):
    base = {"task": "fix-thing", "projects": ["pie-js"], "branch": "task/x"}
    base.update(fields)
    return base


def test_sibling_attempts_finds_the_other_branch_on_the_same_task(bridge):
    bridge.module.save_goal("room-a", _goal(branch="task/a-branch"))
    bridge.module.save_goal("room-b", _goal(branch="task/b-branch"))
    siblings = bridge.module.sibling_attempts("room-a", bridge.module.recall_goal("room-a"))
    assert [cid for cid, _row in siblings] == ["room-b"]


def test_sibling_attempts_excludes_its_own_branch_a_reviewer_and_a_merged_or_superseded_one(bridge):
    row_a = _goal(branch="task/a-branch")
    bridge.module.save_goal("room-a", row_a)
    bridge.module.save_goal("room-same-branch", _goal(branch="task/a-branch"))       # this attempt's own continuation
    bridge.module.save_goal("room-reviewer", _goal(branch="task/rev-branch", review_of="room-a"))
    bridge.module.save_goal("room-merged", _goal(branch="task/merged-branch", merged=True))
    bridge.module.save_goal("room-already-superseded", _goal(branch="task/sup-branch", superseded_by="room-x"))
    bridge.module.save_goal("room-real-sibling", _goal(branch="task/real-sibling"))

    siblings = bridge.module.sibling_attempts("room-a", bridge.module.recall_goal("room-a"))
    assert [cid for cid, _row in siblings] == ["room-real-sibling"]


def test_supersede_sibling_attempts_marks_and_stops_a_running_sibling(bridge):
    bridge.module.save_goal("room-winner", _goal(branch="task/winner-branch"))
    bridge.module.save_goal("room-loser", _goal(branch="task/loser-branch"))

    stopped = []
    bridge.module.oh_get = lambda endpoint, **params: (
        {"execution_status": "running"} if endpoint == "/conversations/room-loser" else {})
    bridge.module.agent_control = lambda cid, action: stopped.append((cid, action))
    bridge.module.card_record_outcome = lambda *a, **kw: None
    bridge.module.release_claims = lambda cid: ["pie-js"]

    row = bridge.module.recall_goal("room-winner")
    superseded = bridge.module.supersede_sibling_attempts("room-winner", row)

    assert superseded == ["room-loser"]
    assert stopped == [("room-loser", "stop")]
    loser_row = bridge.module.recall_goal("room-loser")
    assert loser_row["superseded_by"] == "room-winner"[:8]
    assert loser_row["parked"] == "task/loser-branch"
    assert "branch" not in loser_row, "the branch is kept as `parked`, not left under the live key"


def test_supersede_sibling_attempts_does_not_stop_an_already_finished_sibling(bridge):
    bridge.module.save_goal("room-winner2", _goal(branch="task/winner-branch2"))
    bridge.module.save_goal("room-loser2", _goal(branch="task/loser-branch2"))

    stopped = []
    bridge.module.oh_get = lambda endpoint, **params: {"execution_status": "finished"}
    bridge.module.agent_control = lambda cid, action: stopped.append((cid, action))
    bridge.module.card_record_outcome = lambda *a, **kw: None
    bridge.module.release_claims = lambda cid: []

    row = bridge.module.recall_goal("room-winner2")
    superseded = bridge.module.supersede_sibling_attempts("room-winner2", row)
    assert superseded == ["room-loser2"]
    assert stopped == [], "a room that already finished must not be sent a stop command"
