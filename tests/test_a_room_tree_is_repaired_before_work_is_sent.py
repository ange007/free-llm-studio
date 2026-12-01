"""rig-review-2026-10-04-a-fix-round-is-sent-into-a-broken-worktree.

A fix round or a goal went into a room whose tree was gone, a bare `git init` with the room's files in it (poster-gen:
branch head frozen for 7 hours, 2245 calls), a `.git` pointer the canvas could not open (262ab040) or a detached HEAD.
The rig only used to look at the tree to skip the room. Now every hand-off asks `gate.tree.room_tree_ready`, which
repairs from the branch ref (`git.restore_tree_script`: real bash and real git below, nothing is deleted) and, only when
that refuses, records a `tree_error` with the reason, says so under the card and holds the hand-off.
"""
import json
import os
import subprocess
import time

import conftest
import pytest


def _git(path, *args):
    got = subprocess.run(["git", "-C", str(path)] + list(args), capture_output=True, text=True)
    assert got.returncode == 0, got.stderr
    return got.stdout.strip()


def _write(path, text):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "w", encoding="utf-8") as fh:
        fh.write(text)


@pytest.fixture
def host(tmp_path, bridge):
    """A project repo on `main` with branch `task/x` carrying b.txt, and a path where its tree should be."""
    import rigcore.git as G
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    for key, value in (("user.email", "t@local"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(repo, "config", key, value)
    _write(repo / "a.txt", "a\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "checkout", "-q", "-b", "task/x")
    _write(repo / "b.txt", "branch work\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "branch work")
    _git(repo, "checkout", "-q", "main")
    (tmp_path / "trees" / "room").mkdir(parents=True)

    def run(path):
        script = G.restore_tree_script(str(repo), str(path), "task/x")
        got = subprocess.run(conftest.bash_argv(script), capture_output=True, text=True, timeout=60)
        marks = [line for line in got.stdout.splitlines() if line.startswith("RIG_TREE:")]
        assert marks, got.stdout + got.stderr
        return marks[-1][len("RIG_TREE:"):]
    return repo, tmp_path / "trees" / "room" / "proj", run


def test_a_healthy_tree_on_its_branch_is_left_alone(host):
    repo, path, run = host
    _git(repo, "worktree", "add", "-q", str(path), "task/x")
    assert run(path) == "healthy"


def test_a_released_tree_is_re_added_from_the_branch_even_when_git_still_lists_it(host):
    repo, path, run = host
    _git(repo, "worktree", "add", "-q", str(path), "task/x")
    subprocess.run(["rm", "-rf", str(path)], check=True)          # released: the directory is gone, the entry stays
    assert run(path) == "restored"
    assert _git(path, "symbolic-ref", "HEAD") == "refs/heads/task/x" and os.path.isfile(str(path / "b.txt"))


def test_a_git_init_skeleton_that_holds_the_rooms_files_is_rebuilt_and_the_files_are_kept(host):
    """poster-gen 030c6e08: own `.git` (master, no commits) and 5 dirty files. They are the room's work."""
    repo, path, run = host
    os.makedirs(str(path))
    _git(path, "init", "-q", "-b", "master")
    _write(path / "demo" / "ajax.php", "<?php // the room's own file\n")
    _write(path / "notes.txt", "wip\n")
    said = run(path)
    assert said.startswith("restored:aside "), said
    aside = said[len("restored:aside "):]
    assert _git(path, "symbolic-ref", "HEAD") == "refs/heads/task/x"
    assert _git(path, "rev-parse", "HEAD") == _git(repo, "rev-parse", "task/x"), "on the branch's own commits"
    assert open(str(path / "b.txt"), encoding="utf-8").read() == "branch work\n"
    assert open(str(path / "demo" / "ajax.php"), encoding="utf-8").read() == "<?php // the room's own file\n"
    assert os.path.isdir(os.path.join(aside, ".git")) and os.path.isfile(os.path.join(aside, "notes.txt")), \
        "nothing was deleted: the old directory is kept beside"


def test_a_dangling_gitfile_pointer_is_rebuilt_the_same_way(host):
    """262ab040: `.git` points to a repository the canvas cannot open."""
    repo, path, run = host
    os.makedirs(str(path))
    _write(path / ".git", "gitdir: /mnt/mega/components/pie-js/.git/worktrees/gone\n")
    _write(path / "work.txt", "uncommitted\n")
    assert run(path).startswith("restored:aside ")
    assert _git(path, "symbolic-ref", "HEAD") == "refs/heads/task/x" and os.path.isfile(str(path / "work.txt"))


def test_a_detached_head_the_branch_already_contains_is_put_back_on_the_branch(host):
    repo, path, run = host
    _git(repo, "worktree", "add", "-q", "--detach", str(path), "task/x")
    assert run(path) == "reattached"
    assert _git(path, "symbolic-ref", "HEAD") == "refs/heads/task/x"


def test_a_detached_head_with_commits_the_branch_lacks_is_refused_untouched(host):
    repo, path, run = host
    _git(repo, "worktree", "add", "-q", "--detach", str(path), "task/x")
    _write(path / "c.txt", "lost if reattached\n")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "work on a detached head")
    head = _git(path, "rev-parse", "HEAD")
    said = run(path)
    assert said.startswith("refused:") and "detached HEAD" in said
    assert _git(path, "rev-parse", "HEAD") == head


def test_a_directory_with_files_and_no_repository_is_refused_untouched(host):
    repo, path, run = host
    _write(path / "x.txt", "someone's files\n")
    assert run(path).startswith("refused:")
    assert os.path.isfile(str(path / "x.txt"))


def test_a_branch_that_does_not_exist_is_refused(host):
    repo, path, run = host
    _git(repo, "branch", "-m", "task/x", "task/renamed")
    assert run(path).startswith("refused:branch task/x")


# ------------------------------------------------------------------------------------------ the check
def _row(**extra):
    return dict({"branch": "task/x", "projects": ["demo"], "worktree": "/workspace/.worktrees/r"}, **extra)


@pytest.fixture
def tree(bridge, monkeypatch):
    import rigcore.gate.tree as T
    seen = {"ensure": [], "notes": [], "answer": (True, ""), "guard": ""}
    monkeypatch.setattr(T._room, "guard_missing", lambda cid: seen["guard"])
    monkeypatch.setattr(T._git, "ensure_task_tree",
                        lambda home, projects, branch, task="": seen["ensure"].append((branch, task)) or seen["answer"])
    monkeypatch.setattr(T._git, "task_home", lambda cid, row=None: "/workspace/.worktrees/r/demo")
    monkeypatch.setattr(T._notify, "card_note", lambda cid, text, keyboard=None: seen["notes"].append(text))
    return T, bridge.module, seen


def test_a_room_without_its_own_tree_has_nothing_to_check(tree):
    T, b, seen = tree
    b.save_goal("c0", {"branch": "task/x", "projects": ["demo"]})
    assert T.room_tree_ready("c0") == (True, "") and seen["ensure"] == []


def test_a_repairable_tree_is_ready_and_a_stale_error_is_cleared(tree):
    T, b, seen = tree
    b.save_goal("c1", _row(tree_error={"why": "old", "at": 1.0}))
    assert T.room_tree_ready("c1") == (True, "") and seen["ensure"] == [("task/x", "")]
    assert "tree_error" not in b.recall_goal("c1")


def test_a_tree_that_cannot_be_repaired_is_a_clear_error_with_a_reason_said_once_and_not_retried_every_tick(tree):
    T, b, seen = tree
    seen["answer"] = (False, "tree /x: /x holds files that are not a git init skeleton")
    b.save_goal("c2", _row())
    ok, why = T.room_tree_ready("c2")
    assert ok is False and "git init skeleton" in why
    assert b.recall_goal("c2")["tree_error"]["why"] == why
    assert len(seen["notes"]) == 1 and "git init skeleton" in seen["notes"][0]
    assert T.room_tree_ready("c2") == (False, why) and len(seen["ensure"]) == 1, "answered from the record"
    assert len(seen["notes"]) == 1, "said once"

    def age(row):
        row["tree_error"]["at"] = time.time() - T.RETRY_SECONDS - 1
        return row
    b.update_goal("c2", age)
    seen["answer"] = (True, "")
    assert T.room_tree_ready("c2") == (True, "") and len(seen["ensure"]) == 2, "retried after the window"


# ------------------------------------------------------------------------------------------ the hand-offs
def _review_file(tmp_path, cid, note="1. major a.php:1 - X"):
    os.makedirs(str(tmp_path / "reviews"), exist_ok=True)
    path = str(tmp_path / "reviews" / ("%s.json" % cid))
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"cid": cid, "branch": "task/x", "comments": [], "note": note}, fh)
    return path


def test_a_fix_round_is_held_not_sent_into_a_broken_tree_and_goes_once_it_is_back(tmp_path, monkeypatch):
    b, router = conftest.load_bridge(tmp_path, env={"REVIEW_DIR": str(tmp_path / "reviews")})
    import rigcore.gate.tree as T
    goals = []
    b.set_goal = lambda cid, objective, iterations=None: goals.append(objective) or True
    b.send_message = lambda cid, text: None
    b.say_conv = lambda cid, text: None
    b.fix_round_objective = lambda cid, payload: "GOAL"
    b.save_goal("fix-room", _row())
    path = _review_file(tmp_path, "fix-room")
    monkeypatch.setattr(T, "room_tree_ready", lambda cid, row=None: (False, "tree gone"))
    assert b.take_reviews() == 0 and goals == [] and os.path.exists(path), "held, not dropped, not sent"
    monkeypatch.setattr(T, "room_tree_ready", lambda cid, row=None: (True, ""))
    assert b.take_reviews() == 1 and goals == ["GOAL"] and not os.path.exists(path)


def test_a_room_without_a_guard_is_not_sent_work_even_with_a_healthy_tree(tree):
    """decbf9ea (vicus-prod-47, made 2026-09-22 with hook_config null): a review round sent into it on 2026-09-29 was written
    into vicus's main tree. Ready now means a healthy tree AND a pre_tool_use guard; the reason says what to do."""
    T, b, seen = tree
    seen["guard"] = "кімната створена без pre_tool_use-захисту (її hook_config порожній)"
    b.save_goal("c3", _row())
    ok, why = T.room_tree_ready("c3")
    assert ok is False and "pre_tool_use" in why
    assert b.recall_goal("c3")["tree_error"]["why"] == why
    assert len(seen["notes"]) == 1 and "новій кімнаті" in seen["notes"][0]
    assert T.room_tree_ready("c3") == (False, why) and len(seen["ensure"]) == 1 and len(seen["notes"]) == 1


def test_a_room_with_no_tree_of_its_own_is_not_asked_for_a_guard(tree):
    T, b, seen = tree
    seen["guard"] = "no guard"
    b.save_goal("c4", {"branch": "task/x", "projects": ["demo"]})
    assert T.room_tree_ready("c4") == (True, "")


def test_guard_missing_reads_the_rooms_own_state(bridge, monkeypatch):
    import rigcore.room as R
    answers = {}
    monkeypatch.setattr(R._canvas, "oh_get", lambda path, **kw: answers[path])
    monkeypatch.setattr(R._backend, "is_canvas", lambda: True)
    answers["/conversations/ok"] = {"hook_config": {"pre_tool_use": [{"matcher": "*", "hooks": []}]}}
    answers["/conversations/bare"] = {"hook_config": None}
    answers["/conversations/empty"] = {"hook_config": {"pre_tool_use": []}}
    assert R.guard_missing("ok") == ""
    assert "pre_tool_use" in R.guard_missing("bare") and "pre_tool_use" in R.guard_missing("empty")
    assert R.guard_missing("gone") == "", "a room the canvas cannot read is the hand-off's own problem, not this check's"


def test_a_room_is_never_created_without_the_guard(tmp_path):
    b, router = conftest.load_bridge(tmp_path)
    created = []
    router.routes["oh_post:/conversations"] = lambda body: created.append(body) or {}
    b.canvas_agent_settings = lambda *a, **kw: {}
    b.canvas_hooks = lambda: None
    with pytest.raises(RuntimeError) as refused:
        b.start_conversation("work", title="t", force=True, needs_claim=False)
    assert "pre_tool_use" in str(refused.value) and created == [], "nothing reached the canvas"
    b.canvas_hooks = lambda: {"pre_tool_use": [{"matcher": "*", "hooks": []}]}
    b.start_conversation("work", title="t", force=True, needs_claim=False)
    assert created and created[0]["hook_config"] == {"pre_tool_use": [{"matcher": "*", "hooks": []}]}


def test_goal_watch_asks_the_tree_before_it_redrives_a_goal():
    src = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "studio-bridge", "goal-watch.py"),
               encoding="utf-8").read()
    asked = src.index("_tree.room_tree_ready(cid, row)")
    assert asked < src.index("outcome = b.set_goal(cid, note)"), "the redrive comes after the tree check"
    assert "from rigcore.gate import tree as _tree" in src
    assert "continue" in src[asked:asked + 400], "a tree that cannot be repaired holds the redrive"
