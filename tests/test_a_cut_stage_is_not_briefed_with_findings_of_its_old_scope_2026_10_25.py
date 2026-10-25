"""rig-bridge-2026-10-21-a-cut-stage-is-briefed-with-findings-against-its-old-scope.

2026-10-21 20:05 UTC: pie-js-30-s3 was cut by an operator commit to one helper; the room opened at 20:08 was briefed with the finding a room of the
wider brief had earned ("the several-object panel fails to show the tool's own fields ..."), the scope that had become s4 and s5. The findings a new room
reads (`parked.carried_findings`) are now those of the rooms made since the brief last changed (`parked.brief_since`, the one reading every burn decision
already uses), at every place that hands them on: the room's brief, the planner's failure text and the splitter's account of a burned stage.
Tier 1: goal-record fixtures and an `editsig` store, no host."""
import inspect

import conftest  # noqa: F401 - puts rigcore on the path
from rigcore.common import editsig, parked

from test_owner_turn_not_another_room import FINDING

LATER = 4102444800.0          # 2100-01-01: a review round that landed after any `created` below
OLD = dict(FINDING, what="The several-object panel fails to show the tool's own fields above the Layer group (requirements 2 and 3)")
NEW = dict(FINDING, what="sharedProps drops the stroke width")


def _room(cid, created, verdict=None, findings=(), task="pie-js-30-s3", project="components/pie-js"):
    row = {"_cid": cid, "task": task, "project": project, "created": created, "review_findings": list(findings)}
    if verdict:
        row.update(review_verdict=verdict, review_rounds_history=[{"round": 1, "at": LATER, "verdict": verdict}])
    return row


def _owner_cut(folder, at):
    """The task file's brief changed at `at` and no rig writer had registered its hash: an owner's edit (the operator's commit)."""
    editsig.observe(folder, "components/pie-js", "pie-js-30-s3", "wide-brief", now=at - 3600)
    editsig.observe(folder, "components/pie-js", "pie-js-30-s3", "cut-brief", now=at)


def test_a_room_made_before_the_cut_gives_no_finding_to_the_room_after_it(tmp_path):
    cut = parked._parks_epoch("2026-10-21T20:05:00Z")
    _owner_cut(str(tmp_path), cut)
    rows = [_room("433bdfc1", "2026-10-21T18:00:00Z", "changes", [OLD]), _room("7d6fae9d", "2026-10-21T20:08:00Z")]
    since = parked.brief_since(str(tmp_path), "components/pie-js", "pie-js-30-s3")
    assert since == cut
    assert parked.carried_findings(rows, "components/pie-js", "pie-js-30-s3") == ([OLD], rows[0]), "read without the brief's date, the old finding is still there"
    assert parked.carried_findings(rows, "components/pie-js", "pie-js-30-s3", since=since) == ([], None), "the cut stage is told none of the old scope"


def test_a_room_of_the_cut_brief_still_speaks_and_an_unedited_task_loses_nothing(tmp_path):
    cut = parked._parks_epoch("2026-10-21T20:05:00Z")
    _owner_cut(str(tmp_path), cut)
    rows = [_room("433bdfc1", "2026-10-21T18:00:00Z", "changes", [OLD]), _room("7d6fae9d", "2026-10-21T20:08:00Z", "changes", [NEW]),
            _room("aaaaaaaa", "2026-10-21T21:00:00Z")]
    since = parked.brief_since(str(tmp_path), "components/pie-js", "pie-js-30-s3")
    assert parked.carried_findings(rows, "components/pie-js", "pie-js-30-s3", since=since) == ([NEW], rows[1]), "only the room made after the cut"
    untouched = tmp_path / "none"
    untouched.mkdir()
    assert parked.brief_since(str(untouched), "components/pie-js", "pie-js-30-s3") is None
    assert parked.carried_findings(rows[:1], "components/pie-js", "pie-js-30-s3", since=parked.brief_since(str(untouched), "components/pie-js", "pie-js-30-s3")) == ([OLD], rows[0])


def test_every_place_that_hands_findings_on_reads_them_since_the_brief_changed():
    from rigcore.dispatcher import scouting, taskstate
    from rigcore.panel import dispatching
    for source in (inspect.getsource(dispatching), inspect.getsource(scouting), inspect.getsource(taskstate)):
        calls = [part for part in source.split("_parked.carried_findings(")[1:]]
        assert calls and all("since=_parked.brief_since(" in part.split("\n\n")[0] for part in calls), "a reader of carried findings that ignores the brief's date"
