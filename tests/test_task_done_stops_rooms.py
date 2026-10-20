"""A task whose file is under docs/TASKS/done/ on the project's base branch gets no room, and rooms already on it are closed.

rig-autodispatch-2026-10-11: three rooms worked pie-js-23 after its file had moved to done/ on `future`. One rule
(`rigcore.common.taskdone`, run by `rigcore.git.task_done_check`) is asked by the start/resume gate (`rigcore.admission`)
and by the sweep (`rigcore.superseded.run_done`). The probe below runs against a real repository.
"""
import datetime
import os
import subprocess

import pytest

import rigcore.admission as admission
import rigcore.common.hooks as hooks
import rigcore.common.taskdone as taskdone
import rigcore.git as rgit
import rigcore.superseded as sup

NOW = 1_800_000_000.0


def _run(root, *args):
    subprocess.run(["git", "-C", str(root)] + list(args), check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))


def _write(root, rel, text="x\n"):
    path = os.path.join(str(root), rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        handle.write(text)


@pytest.fixture
def repo(tmp_path):
    """A project whose working branch is `future` (named in .freellm/branch) with one open and one done task."""
    root = tmp_path / "proj"
    root.mkdir()
    _run(root, "init", "-q", "-b", "future")
    _write(root, ".freellm/branch", "future\n")
    _write(root, "docs/TASKS/t-open.md")
    _write(root, "docs/TASKS/done/t-done.md")
    _write(root, "docs/TASKS/t-moved.md")
    _run(root, "add", "-A")
    _run(root, "commit", "-q", "-m", "base")
    _run(root, "rm", "-q", "docs/TASKS/t-moved.md")
    _run(root, "commit", "-q", "-m", "moved away")
    return root


def _check(root, task, branch=""):
    return rgit.task_done_check("p", task, branch, root=str(root))[0]


def test_the_probe_reads_the_base_branch_only(repo):
    assert _check(repo, "t-open") == taskdone.OPEN
    assert _check(repo, "t-done") == taskdone.DONE
    assert _check(repo, "t-moved") == taskdone.DONE          # was on the base once, gone now
    assert _check(repo, "never-existed") == taskdone.OPEN    # never judged: no file, no history
    assert _check(repo, "has a space") == taskdone.UNKNOWN   # a title, not a task name


def test_the_base_branch_is_the_projects_own_not_a_hardcoded_one(repo):
    _run(repo, "checkout", "-q", "-b", "master")             # another branch exists and is checked out
    _run(repo, "rm", "-q", "-f", "docs/TASKS/done/t-done.md")
    _run(repo, "commit", "-q", "-m", "master lost it")
    assert _check(repo, "t-done") == taskdone.DONE           # `.freellm/branch` says future, and future has it in done/


def test_the_room_whose_branch_is_in_the_base_is_not_obsolete(repo):
    _run(repo, "branch", "task/t-done-aaaaaaaa", "future")   # its work is contained in the base
    assert _check(repo, "t-done", "task/t-done-aaaaaaaa") == taskdone.OWN
    _write(repo, "x.txt")
    _run(repo, "checkout", "-q", "-b", "task/other-bbbbbbbb")
    _run(repo, "add", "-A")
    _run(repo, "commit", "-q", "-m", "work not in the base")
    assert _check(repo, "t-done", "task/other-bbbbbbbb") == taskdone.DONE


def test_the_gate_refuses_a_done_task_and_exempts_reviewers_and_merged_rooms(monkeypatch):
    seen = []
    monkeypatch.setattr(hooks, "_task_done", lambda projects, task, branch: seen.append((projects, task, branch)) or "task is done")
    monkeypatch.setattr(admission._records, "recall_goal", lambda cid: {"branch": "task/t-aaaa"} if cid == "r1" else {"merged": True})
    assert admission.task_done_refusal(["p"], "t") == "task is done"
    assert admission.task_done_refusal(["p"], "t", replaces="r1") == "task is done" and seen[-1] == (["p"], "t", "task/t-aaaa")
    assert admission.task_done_refusal(["p"], "t", reviewer=True) == ""        # a reviewer/resolver serves a merge
    assert admission.task_done_refusal(["p"], "t", replaces="r2") == ""        # the merged room closed the task itself
    assert admission.task_done_refusal(["p"], "") == "" and admission.task_done_refusal([], "t") == ""


def test_may_start_and_may_resume_stop_before_asking_for_a_place(monkeypatch):
    monkeypatch.setattr(hooks, "_task_done", lambda projects, task, branch: "task is done")
    monkeypatch.setattr(admission, "rooms", lambda task="": (_ for _ in ()).throw(AssertionError("asked for places")))
    assert admission.may_start(["p"], "t", replaces="c1") == (False, "task is done")
    monkeypatch.setattr(admission._canvas, "oh_get", lambda path, **kw: {"execution_status": "paused", "tags": {"task": "t", "project": "p"}})
    monkeypatch.setattr(admission._records, "recall_goal", lambda cid: {})
    assert admission.may_resume("c1") == (False, "task is done")


def test_a_failing_probe_stops_nothing(monkeypatch):
    def boom(projects, task, branch):
        raise RuntimeError("canvas down")
    monkeypatch.setattr(hooks, "_task_done", boom)
    assert hooks.task_done_why(["p"], "t") == ""


def _stamp(hours_ago):
    return datetime.datetime.fromtimestamp(NOW - hours_ago * 3600, datetime.timezone.utc).isoformat()


def _room(cid, status, idle_h, task="t1", **tags):
    return {"id": cid, "execution_status": status, "created_at": _stamp(idle_h + 5), "updated_at": _stamp(idle_h),
            "tags": dict({"task": task, "project": "p"}, **tags)}


def test_the_sweep_closes_idle_rooms_of_a_done_task_and_nothing_else():
    rooms = [_room("pau11111", "paused", 3), _room("err22222", "error", 5), _room("run33333", "running", 0.1),
             _room("fin44444", "finished", 9), _room("mrg55555", "paused", 9), _room("rev66666", "paused", 9, reviewof="pau11111"),
             _room("oth77777", "paused", 9, task="t2"), _room("tag88888", "paused", 9, merged="true")]
    goals = {"mrg55555": {"merged": True}}
    abandoned = []
    closed, skipped = sup.run_done(rooms, goals, NOW, 1.0, lambda r: "done" if r["tags"]["task"] == "t1" else "",
                                   lambda r: False, abandoned.append, apply=True)
    assert sorted(abandoned) == ["err22222", "pau11111"] and not skipped
    assert all(c[1:] == ("p", "t1", "done") for c in closed)


def test_a_dry_run_abandons_nothing_and_a_dirty_tree_is_skipped():
    rooms = [_room("pau11111", "paused", 3), _room("dir22222", "paused", 3)]
    abandoned = []
    closed, skipped = sup.run_done(rooms, {}, NOW, 1.0, lambda r: "done", lambda r: r["id"] == "dir22222", abandoned.append)
    assert [c[0] for c in closed] == ["pau11111"] and [s[0] for s in skipped] == ["dir22222"] and abandoned == []
