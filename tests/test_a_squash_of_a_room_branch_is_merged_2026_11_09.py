"""A squash of a multi-commit room branch is merged, and the nightly cross-check asks again once the base moved (2026-11-09).

The operator squashed room branches by hand (vbb d48577a3 -> 948ca8e, b06a7cd8 -> 5c50e86, efi 6d6ed893 -> 80b304d) and `merge-crosscheck`
marked 0 rooms: it skipped every room whose "no" was on its record from the last day, and goal-watch had written that "no" BEFORE the squash
(the heads did not change, only the base did). And `mergetruth`'s squash test was one patch id: a squash onto a base that changed the lines
around the work has another id. Now `same()` also asks whether the base's tree takes the branch's whole diff in reverse (every change of the
branch is in the base), and a "no" older than the base's newest commit is asked again. Real git repositories throughout.
"""
import time

from test_a_merge_leaves_a_record_of_its_gate import _crosscheck, _git, _repo
from test_merged_from_git_all_routes_2026_10_18 import CREATED, _probe, _stamp

LINES = ["line %d" % n for n in range(1, 13)]


def _write(root, lines, name="code.txt"):
    (root / name).write_text("\n".join(lines) + "\n")


def _commit(root, message, when):
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message, env=_stamp(when))
    return _git(root, "rev-parse", "HEAD")


def _room_branch(root):
    """master holds code.txt; the room's branch changes lines 6 and 7 in two commits; then master changes line 4 (the context of both)."""
    _write(root, LINES)
    _commit(root, "code", "2026-09-30T10:00:00")
    _git(root, "checkout", "-q", "-b", "task/room")
    lines = list(LINES)
    lines[5] = "line 6 by the room"
    _write(root, lines)
    _commit(root, "room 1", "2026-10-02T10:00:00")
    lines[6] = "line 7 by the room"
    _write(root, lines)
    (root / "new.txt").write_text("a file the room added\n")
    tip = _commit(root, "room 2", "2026-10-02T11:00:00")
    _git(root, "checkout", "-q", "master")
    moved = list(LINES)
    moved[3] = "line 4 changed on the base meanwhile"
    _write(root, moved)
    _commit(root, "base moves around the work", "2026-10-03T10:00:00")
    return tip


def test_a_squash_of_two_commits_onto_a_base_that_moved_around_them_is_merged(tmp_path):
    root = _repo(tmp_path)
    tip = _room_branch(root)
    row = {"created": CREATED, "branch": "task/room", "test_head": tip}
    assert _probe(root, row) == (False, "no")
    _git(root, "merge", "-q", "--squash", "task/room")
    _commit(root, "the operator's squash of task/room", "2026-10-04T10:00:00")
    _write(root, ["line 1 changed later by somebody else"] + LINES[1:3] + ["line 4 changed on the base meanwhile"] + ["line 5"]
           + ["line 6 by the room", "line 7 by the room"] + LINES[7:])
    _commit(root, "the base moves on after the squash", "2026-10-05T10:00:00")
    assert _probe(root, row) == (True, "same")
    _git(root, "branch", "-q", "-D", "task/room")                          # the branch deleted after the squash: the recorded head still says it
    assert _probe(root, {"created": CREATED, "branch": "task/room", "test_head": tip}) == (True, "same")


def test_a_squash_that_left_part_of_the_work_out_is_not_merged(tmp_path):
    root = _repo(tmp_path)
    tip = _room_branch(root)
    row = {"created": CREATED, "branch": "task/room", "test_head": tip}
    _git(root, "checkout", "-q", "task/room", "--", "code.txt")             # only code.txt reached the base, new.txt never did
    _commit(root, "half of the room's work", "2026-10-04T10:00:00")
    assert _probe(root, row) == (False, "no")


def test_a_branch_that_only_deletes_lines_the_base_still_has_is_not_merged(tmp_path):
    """The merge of the branch into the base must change nothing: a deletion the base never made is not in the base."""
    root = _repo(tmp_path)
    _write(root, LINES)
    _commit(root, "code", "2026-09-30T10:00:00")
    _git(root, "checkout", "-q", "-b", "task/cut")
    _write(root, LINES[:4] + LINES[6:])
    tip = _commit(root, "the room deletes lines 5 and 6", "2026-10-02T10:00:00")
    _git(root, "checkout", "-q", "master")
    _write(root, ["line 1 changed on the base"] + LINES[1:])
    _commit(root, "the base moves", "2026-10-03T10:00:00")
    assert _probe(root, {"created": CREATED, "branch": "task/cut", "test_head": tip}) == (False, "no")


def _row(project, **extra):
    row = {"projects": [project], "branch": "task/room", "created": "2026-10-01T10:00:00"}
    row.update(extra)
    return row


def test_the_cross_check_asks_again_a_no_written_before_the_base_moved(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    module = _crosscheck(tmp_path, monkeypatch, root, [])
    calls = []
    monkeypatch.setattr(module._truth, "merged_in_git", lambda row, root, run, base_cmd, slug="", cid="": calls.append(cid) or (False, "no"))
    base_at = float(_git(root, "log", "-1", "--format=%ct", "master"))
    now = base_at + 7200
    before = _row(root.name)
    before.update(merged_git_key=module._seen.check_key(before), merged_git_at=base_at - 60)       # asked, then the base moved (a squash)
    after = _row(root.name)
    after.update(merged_git_key=module._seen.check_key(after), merged_git_at=base_at + 60)        # asked after the base's newest commit
    assert module.reconcile({"before": before, "after": after}, False, now=now) == []
    assert calls == ["before"]


def test_the_cross_check_marks_a_squashed_room_whose_no_came_before_the_squash(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    tip = _room_branch(root)
    module = _crosscheck(tmp_path, monkeypatch, root, [])
    row = _row(root.name, created=CREATED, test_head=tip)
    row.update(merged_git_key=module._seen.check_key(row), merged_git_at=time.time() - 3600)      # goal-watch's "no", before the squash
    _git(root, "merge", "-q", "--squash", "task/room")
    _git(root, "commit", "-q", "-m", "the operator's squash")                                       # committed now: after that "no"
    assert module.reconcile({"cid-squashed": row}, False) == [("cid-squa", root.name, "same")]
