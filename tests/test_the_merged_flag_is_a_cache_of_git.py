"""rig-records-2026-10-13-the-merged-flag-misses-merges-made-outside-the-merge-step.

One function decides "merged" from git (`rigcore.common.mergetruth.merged_in_git`): the room's branch tip or a head its record
measured is reachable from the base, or the base carries the task-close commit. A merge a person made sets no flag; the stored
`merged` flag is a cache of this function (`merge-crosscheck --apply` refreshes it).
"""
import subprocess

import rigcore.common.mergetruth as truth
from test_a_merge_leaves_a_record_of_its_gate import _branch_and_merge, _crosscheck, _git, _repo


# ---- merged, from git
def _probe(root, row, slug="", cid=""):
    out = subprocess.run(["bash", "-c", "true"], capture_output=True)
    assert out.returncode == 0
    run = lambda script: subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout
    base_cmd = 'BASE=master; '
    return truth.merged_in_git(row, str(root), run, base_cmd, slug, cid)


def test_a_branch_merged_by_hand_is_counted_as_merged(tmp_path):
    root = _repo(tmp_path)
    tip, _m = _branch_and_merge(root, "task/by-hand", "2026-10-02T10:00:00")
    _git(root, "branch", "-q", "-D", "task/by-hand")                     # a merged branch is deleted, its recorded head stays
    row = {"created": "2026-10-01T00:00:00Z", "branch": "task/by-hand", "review_head": tip, "merged": False}
    assert _probe(root, row) == (True, "head")
    assert truth.is_merged(row, True) and not truth.is_merged(row, False)


def test_an_unmerged_or_empty_branch_is_not_merged(tmp_path):
    root = _repo(tmp_path)
    tip, _m = _branch_and_merge(root, "task/open", "2026-10-02T10:00:00", merge=False)
    row = {"created": "2026-10-01T00:00:00Z", "branch": "task/open", "review_head": tip}
    assert _probe(root, row) == (False, "no")
    base_tip = _git(root, "rev-parse", "master~0")
    empty = {"created": "2026-10-01T00:00:00Z", "branch": "task/never-committed", "test_head": _git(root, "rev-list", "--max-parents=0", "HEAD")}
    assert _probe(root, empty) == (False, "no")                        # the base's own old tip says nothing
    assert base_tip


def _close_commit(root, slug, when, rooms):
    """The commit that closes a task: the task file moves to done/ with an Outcome section whose `rooms:` line names the rooms."""
    (root / "done").mkdir(exist_ok=True)
    (root / "done" / (slug + ".md")).write_text("## Outcome (rig, 2026-10-06)\n\n- how: merged\n- rooms: %s\n" % ", ".join("`%s`" % r for r in rooms))
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "file: %s merged, task moved to done/" % slug, env={"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when})
    return _git(root, "rev-parse", "HEAD")


def test_the_task_close_commit_counts_only_when_it_is_newer_and_names_the_room(tmp_path):
    root = _repo(tmp_path)
    _close_commit(root, "pie-js-13", "2026-10-06T10:00:00", ["4a4224e9"])
    cid = "4a4224e9-1111-2222-3333-444455556666"
    assert _probe(root, {"created": "2026-10-01T00:00:00Z"}, "pie-js-13", cid) == (True, "task")
    assert _probe(root, {"created": "2026-10-01T00:00:00Z"}, "pie-js-14", cid) == (False, "no")
    assert _probe(root, {"created": "2026-10-01T00:00:00Z"}, "pie-js-13") == (False, "no"), "no room id: the route is dropped"


def test_an_earlier_rooms_close_commit_does_not_mark_a_later_room_merged(tmp_path):
    """Live dry run: rooms 0f8744c9 and b76e2cec (vicus-e2e-60 s0, created 2026-10-09) were marked merged because of bf405fc, a close
    commit of 2026-10-06 whose `rooms:` line names 4a4224e9."""
    root = _repo(tmp_path)
    _close_commit(root, "vicus-e2e-60", "2026-10-06T10:00:00", ["4a4224e9"])
    for cid in ("0f8744c9-0000-0000-0000-000000000000", "b76e2cec-0000-0000-0000-000000000000"):
        assert _probe(root, {"created": "2026-10-09T00:00:00Z"}, "vicus-e2e-60", cid) == (False, "no")
    # newer than the room but naming another room: still not this one; naming this room but older than it: not either
    _close_commit(root, "vicus-e2e-61", "2026-10-10T10:00:00", ["4a4224e9"])
    assert _probe(root, {"created": "2026-10-09T00:00:00Z"}, "vicus-e2e-61", "0f8744c9-0") == (False, "no")
    _close_commit(root, "vicus-e2e-62", "2026-10-06T11:00:00", ["0f8744c9"])
    assert _probe(root, {"created": "2026-10-09T00:00:00Z"}, "vicus-e2e-62", "0f8744c9-0") == (False, "no")
    _close_commit(root, "vicus-e2e-63", "2026-10-10T12:00:00", ["0f8744c9"])
    assert _probe(root, {"created": "2026-10-09T00:00:00Z"}, "vicus-e2e-63", "0f8744c9-0") == (True, "task")


def test_a_branch_tip_that_is_a_base_commit_is_not_a_merge(tmp_path):
    root = _repo(tmp_path)
    (root / "later.txt").write_text("later")
    _git(root, "add", "-A")
    stamp = {"GIT_AUTHOR_DATE": "2026-10-02T10:00:00", "GIT_COMMITTER_DATE": "2026-10-02T10:00:00"}
    _git(root, "commit", "-q", "-m", "plain base commit", env=stamp)
    _git(root, "branch", "task/cut-never-committed", "master")           # cut from the base, never committed: its tip IS the base's
    tip = _git(root, "rev-parse", "master")
    row = {"created": "2026-10-01T00:00:00Z", "branch": "task/cut-never-committed", "review_head": tip}
    assert _probe(root, row) == (False, "no"), "newer than the room, in the base - and still no merge"


def test_a_missing_created_is_unknown_not_zero(tmp_path):
    root = _repo(tmp_path)
    tip, _m = _branch_and_merge(root, "task/by-hand", "2026-10-02T10:00:00")
    for row in ({"review_head": tip}, {"review_head": tip, "created": ""}, {"review_head": tip, "created": "garbage"}):
        assert _probe(root, row) == (None, "unknown")
    assert truth._created_epoch(None) is None and truth._created_epoch("2026-10-01T00:00:00Z") > 0


def test_an_unreadable_repository_is_unknown_never_not_merged(tmp_path):
    assert truth.merged_in_git({"review_head": "a" * 40}, str(tmp_path), lambda s: None, "BASE=master; ")[0] is None
    assert truth.is_merged({"merged": True}, None)                      # no git answer: the cached flag stands


def test_the_split_comparison_through_the_function_matches_git(tmp_path):
    root = _repo(tmp_path)
    rows = []
    for index, merge in enumerate([True, True, False]):
        tip, _m = _branch_and_merge(root, "task/t%d" % index, "2026-10-0%dT10:00:00" % (index + 2), merge=merge)
        rows.append({"created": "2026-10-01T00:00:00Z", "review_head": tip, "merged": index == 0})   # only the first set the flag
    by_flag = sum(1 for r in rows if truth.is_merged(r))
    by_git = sum(1 for r in rows if truth.is_merged(r, _probe(root, r)[0]))
    assert (by_flag, by_git) == (1, 2)


# ---- the nightly check: report-only fields, the slug, the window
def _goal_run(tmp_path, monkeypatch, root, row, args):
    module = _crosscheck(tmp_path, monkeypatch, root, [])
    monkeypatch.setattr(module._records, "iter_goals", lambda: iter([("4a4224e9-1111-2222-3333-444455556666", row)]))
    monkeypatch.setattr(module._records, "update_goal", lambda cid, fn: fn(row))
    monkeypatch.setattr(module, "notify", lambda text: None)
    assert module.main(args) == 0
    return row


def test_apply_writes_report_only_fields_and_never_the_merged_flag(tmp_path, monkeypatch, capsys):
    root = _repo(tmp_path)
    tip, _m = _branch_and_merge(root, "task/x", "2026-10-02T10:00:00")
    row = {"projects": [root.name], "task": "t", "created": "2026-10-01T00:00:00Z", "review_head": tip}
    _goal_run(tmp_path, monkeypatch, root, row, ["--all"])
    assert "merged" not in row and "merged_git" not in row, "no --apply: nothing is written"
    _goal_run(tmp_path, monkeypatch, root, row, ["--all", "--apply"])
    assert "merged" not in row, "about thirty readers trust `merged`: this check does not set it"
    assert row["merged_git"] is True and row["merged_via"] == "git:head"
    assert "marked merged_git" in capsys.readouterr().out


def test_the_check_passes_the_task_slug_and_the_room_id_not_the_title(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    _close_commit(root, "pie-js-13", "2026-10-10T10:00:00", ["4a4224e9"])
    row = {"projects": [root.name], "task": "pie-js-13", "title": "A human title of the task", "created": "2026-10-09T00:00:00Z",
           "branch": "task/pie-js-13-4a4224e9"}
    _goal_run(tmp_path, monkeypatch, root, row, ["--all", "--apply"])
    assert row.get("merged_via") == "git:task" and row.get("merged_git") is True


def test_a_closed_gate_record_warns_inside_the_window_and_an_acknowledgement_closes_it():
    old = {"at": 100.0, "path": "panel", "shas": ["a" * 40], "gate": {"validate_ok": False}}
    new = {"at": 5000.0, "path": "panel", "shas": ["b" * 40, "c" * 40], "gate": {"test_green": False}}
    assert truth.closed_gates([old, new], since=1000.0) == [new]
    assert truth.closed_gates([old, new]) == [old, new]
    ack = {"at": 6000.0, "path": "operator", "shas": ["c" * 40], "gate": {"why": "recorded after the fact"}}
    assert truth.closed_gates([old, new, ack]) == [old]


def test_the_nightly_check_does_not_repeat_an_old_closed_gate(tmp_path, monkeypatch, capsys):
    root = _repo(tmp_path)
    line = {"v": 1, "at": 1.0, "project": root.name, "cid": "aa", "path": "panel", "shas": ["a" * 40], "gate": {"validate_ok": False}}
    module = _crosscheck(tmp_path, monkeypatch, root, [line])
    assert module.main([]) == 0
    assert "0 record(s) whose gate was closed" in capsys.readouterr().out
    module.main(["--all"])
    assert "1 record(s) whose gate was closed" in capsys.readouterr().out
