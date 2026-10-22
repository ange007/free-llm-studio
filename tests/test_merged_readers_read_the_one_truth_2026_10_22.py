"""F1 step 3 of docs/research/2026-10-22-decisions-without-one-owner-audit.md: the readers that ACT on "merged" ask `common.mergetruth`.

About 35 readers of a goal record tested the raw `merged` flag (`row.get("merged")`): the flag the merge step sets about itself. A merge a
person, an operator branch or a cherry-pick made sets none (`merged_git` is where git's answer is written), so a reader that acted on the flag
alone treated a merged room as open: it parked it, swept its tree, handed it over, counted it as unmerged. `mergetruth.is_merged(row)` is the one
reading (the flag, or git's answer on the record); the readers below that decide something now ask it. A record git proved merged, with no flag
set, is the case each of these pins.
"""
import conftest  # noqa: F401
import rigcore.common.callceiling as ceiling
import rigcore.common.mergetruth as truth
import rigcore.common.places as places
import rigcore.review.parkhold as parkhold

GIT_ONLY = {"merged_git": True, "merged_via": "git:head"}          # git says merged; the merge step set no flag
OPEN = {}


def test_the_premise_a_git_proved_record_has_no_flag_and_is_merged():
    assert not GIT_ONLY.get("merged") and truth.is_merged(GIT_ONLY) and not truth.is_merged(OPEN)
    assert truth.is_merged({"merged": "false", "merged_git": "false"}) is False, "a flag written as the word false is not a yes"


def test_a_merged_room_is_its_own_work_for_the_parked_sweep():
    assert parkhold._own_work(GIT_ONLY) is True and parkhold._own_work(OPEN) is False


def test_a_git_proved_merged_task_counts_in_the_merged_task_statistics():
    load = lambda cid: {"ok_calls": 40}
    assert ceiling.merged_totals([("c1", GIT_ONLY)], load) == [40]
    assert ceiling.merged_totals([("c1", OPEN)], load) == []
    assert ceiling.merged_totals([("c1", dict(GIT_ONLY, review_of="x"))], load) == [], "a reviewer's own room is not a task"


def test_an_attempt_that_git_proved_merged_does_not_release_its_siblings_places_as_open():
    """`superseded_by_merge`: the rooms of a task a MERGED room finished hold no place. The merged room is read by `is_merged`."""
    rows = [{"cid": "aaaa", "task": "t", "project": "p", "status": "finished", "created": "2026-10-02T10:00:00Z", **GIT_ONLY},
            {"cid": "bbbb", "task": "t", "project": "p", "status": "error", "created": "2026-10-01T10:00:00Z"}]
    assert places.superseded_by_merge(rows) == {"bbbb"}
    assert places.superseded_by_merge([dict(rows[0], merged_git=False), rows[1]]) == set(), "no merge, nothing released"


def _goal(**fields):
    base = {"task": "git-truth-task", "projects": ["git-truth-project"], "branch": "task/x"}
    base.update(fields)
    return base


def test_a_sibling_git_proved_merged_is_not_superseded(monkeypatch):
    """`finish.sibling_attempts`: the other open attempts of a task, which a merge supersedes. One git proved merged is not open."""
    import rigcore.merge.finish as finish
    mine = _goal(branch="task/a-branch")
    goals = [("room-a", mine), ("room-b", _goal(branch="task/b-branch", **GIT_ONLY))]
    monkeypatch.setattr(finish._records, "iter_goals", lambda *a, **kw: iter(goals))
    assert finish.sibling_attempts("room-a", mine) == []
    goals.append(("room-c", _goal(branch="task/c-branch")))
    monkeypatch.setattr(finish._records, "iter_goals", lambda *a, **kw: iter(goals))
    assert [cid for cid, _row in finish.sibling_attempts("room-a", mine)] == ["room-c"]
