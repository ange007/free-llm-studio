"""rig-canvas-2026-09-29 (operator addendum, item 3d): the panel's own `/api/tasks` labelled a room
`state=merged` off git ancestry alone (`merged_into_base`) - trivially true for a branch that never
diverged from its base at all (`ahead == 0`, the room committed nothing). Measured live: 6bd9c23a
(pie-js-14), f54fe6b0 (pf-03), 8f4423be (kontrl-ts-16e), c0c54265 (kontrl-e2e-61) and 6e1e5425
(pie-js-20) all read `state=merged` this way, none of them with a task file in `done/`. `item_of()` now
requires the goal record's own `merged` flag (bridge.py's `git_finish_branch()`, never inferred). A
related defect, same evidence (0b043ca4, 4e2992e4): a finished room with an empty branch read the
generic "агент ще працює" - `reason_of()` now says "порожньо - кімната нічого не зробила" instead,
without changing its chip/grouping.
"""
import conftest


def _branch_state(ahead=0, merged_into_base=True, dirty=0, exists=True):
    return {"base": "master", "exists": exists, "ahead": ahead, "behind": 3, "files": 0, "added": 0,
            "removed": 0, "dirty": dirty, "dirty_partial": False, "top": [],
            "merged_into_base": merged_into_base, "isolated": True, "tree_why": "", "shared_dirty": dirty or 0}


def test_item_of_never_merged_reads_working_not_merged(review_server):
    """The exact live shape: a branch that never diverged (ahead == 0) is trivially "an ancestor of
    its base" too - that alone must not read as a landed merge."""
    rs = review_server
    rs.branch_state = lambda project, branch, workdir="", idle=False: _branch_state(ahead=0, merged_into_base=True)
    row = {"branch": "task/x", "projects": ["demo"], "execution_status": "finished"}
    item = rs.item_of("cid-empty", row, 0, 0)
    assert item["state"] != "merged", item["state"]


def test_item_of_a_real_merge_flag_reads_merged(review_server):
    rs = review_server
    rs.branch_state = lambda project, branch, workdir="", idle=False: _branch_state(ahead=0, merged_into_base=True)
    row = {"branch": "task/x", "projects": ["demo"], "execution_status": "finished", "merged": True}
    item = rs.item_of("cid-real-merge", row, 0, 0)
    assert item["state"] == "merged"


def test_item_of_merged_flag_ignored_while_dirty(review_server):
    """Unchanged rule, still enforced: `merged` must never be claimed while something is uncommitted -
    the direction to be wrong in, per item_of()'s own docstring."""
    rs = review_server
    rs.branch_state = lambda project, branch, workdir="", idle=False: _branch_state(ahead=0, merged_into_base=True, dirty=3)
    row = {"branch": "task/x", "projects": ["demo"], "execution_status": "finished", "merged": True}
    item = rs.item_of("cid-dirty-merge", row, 0, 0)
    assert item["state"] != "merged"


def test_item_of_real_commits_ahead_still_reads_live(review_server):
    rs = review_server
    rs.branch_state = lambda project, branch, workdir="", idle=False: _branch_state(ahead=4, merged_into_base=False)
    row = {"branch": "task/x", "projects": ["demo"], "execution_status": "finished"}
    item = rs.item_of("cid-live", row, 0, 0)
    assert item["state"] == "live"


def test_reason_of_empty_finished_branch_says_so_not_working(review_server):
    rs = review_server
    item = {"state": "working", "execution_status": "finished", "ahead": 0, "dirty": 0, "shared_dirty": 0}
    text = rs.reason_of(item, {"status": "finished"})
    assert text == "порожньо - кімната нічого не зробила"
    assert item["reason_key"] == "reasonEmpty"


def test_reason_of_still_running_room_keeps_its_own_reason(review_server):
    """A room genuinely mid-turn must not be relabelled "empty" - it has not stopped."""
    rs = review_server
    item = {"state": "working", "execution_status": "running", "ahead": 0, "dirty": 0, "shared_dirty": 0}
    text = rs.reason_of(item, {"status": "running"})
    assert "канва каже" in text
    assert item["reason_key"] != "reasonEmpty"


def test_reason_of_finished_with_dirty_work_is_not_called_empty(review_server):
    """Uncommitted work in the tree is real work, even with zero commits - not "empty"."""
    rs = review_server
    item = {"state": "working", "execution_status": "finished", "ahead": 0, "dirty": 5, "shared_dirty": 0}
    text = rs.reason_of(item, {"status": "finished"})
    assert item["reason_key"] != "reasonEmpty"
