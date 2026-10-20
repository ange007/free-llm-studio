"""rig-bridge-2026-09-30-a-released-worktree-comes-back-as-an-empty-git-init.

The caller, proven 2026-09-30: the agent server (`openhands/agent_server/event_service.py`, 1.49.3)
does `working_dir.mkdir(parents=True, exist_ok=True)` and then `_ensure_workspace_is_git_repo`, i.e.
`git init`, for any conversation it starts or resumes. A reviewer dispatched with a released room's
path as its workdir (goal-watch 11:37:21 "рев'ю: 2b405183 читає гілку ...", the tree's `.git` skeleton
born 11:37:17) therefore read an empty repository on master.

Here: `start_reviewer` re-adds the tree on the room's own branch with `git worktree add` (or stops with
ONE notice), `start_conversation` refuses a released path outright, and neither ever runs `git init`.
Everything that touches git runs through a real `bash` against a throwaway repository - the same seam
`test_release_task_worktree_safe_prune.py` uses for `execute_bash_command`.
"""
import os
import subprocess

import pytest

import conftest

CID = "8d7a5ef7-d7cf-431d-a7a5-5ecb77d351b4"
PROJECT = "demo"
BRANCH = "task/demo-thing-decbf9ea"


def _p(path):
    return str(path).replace("\\", "/")


def _git(root, *args):
    out = subprocess.run(("git", "-c", "safe.directory=*", "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _real_bash(body):
    got = subprocess.run(conftest.bash_argv(body["command"]), capture_output=True,
                         encoding="utf-8", errors="replace", timeout=body.get("timeout") or 60)
    return {"stdout": got.stdout, "stderr": got.stderr, "exit_code": got.returncode}


@pytest.fixture
def world(tmp_path):
    """A canonical repo with the room's branch, a released tree path, and a loaded bridge over them."""
    root = tmp_path / "projects"
    repo = root / PROJECT
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "master")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "README.md").write_bytes(b"hi\n")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-q", "-m", "init")
    _git(repo, "branch", BRANCH)
    home = root / ".worktrees" / CID / PROJECT
    module, router = conftest.load_bridge(tmp_path, env={
        "CANON_ROOT": _p(root), "CANVAS_PROJECT_ROOT": _p(root), "WORKTREE_ROOT": _p(root / ".worktrees")})
    router.routes["oh_post:/bash/execute_bash_command"] = _real_bash
    return type("W", (), {"root": root, "repo": repo, "home": home, "module": module, "router": router})


def _skeleton(home):
    """What the agent server leaves in a released path: `git init`, no commit, plus the node_modules link."""
    home.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(home)], check=True, capture_output=True)
    try:
        os.symlink("../../../elsewhere/node_modules", str(home / "node_modules"))
    except (OSError, NotImplementedError):
        pass


def test_released_path_is_re_added_on_the_rooms_branch_not_left_as_a_git_init(world):
    _skeleton(world.home)
    assert (world.home / ".git").is_dir()
    ok, why = world.module.ensure_task_tree(_p(world.home), [PROJECT], BRANCH)
    assert ok, why
    assert (world.home / ".git").is_file(), "a linked worktree has a .git FILE, not a directory"
    assert _git(world.home, "branch", "--show-current").strip() == BRANCH
    assert (world.home / "README.md").is_file()
    assert BRANCH in _git(world.repo, "worktree", "list", "--porcelain")


def test_a_path_that_is_simply_gone_is_re_added_too(world):
    ok, why = world.module.ensure_task_tree(_p(world.home), [PROJECT], BRANCH)
    assert ok, why
    assert _git(world.home, "branch", "--show-current").strip() == BRANCH


def test_a_healthy_tree_is_left_alone(world):
    _git(world.repo, "worktree", "add", _p(world.home), BRANCH)
    (world.home / "wip.txt").write_text("unsaved work\n", encoding="utf-8")
    ok, why = world.module.ensure_task_tree(_p(world.home), [PROJECT], BRANCH)
    assert ok, why
    assert (world.home / "wip.txt").read_text(encoding="utf-8") == "unsaved work\n"


def test_a_git_init_skeleton_that_holds_the_rooms_files_is_rebuilt_with_the_files_kept(world):
    """rig-review-2026-10-04 (poster-gen: `git init`, no commits, dirty files): repaired from the branch ref, not
    refused. The files are the room's work: copied over the fresh checkout, and the old directory is kept beside."""
    _skeleton(world.home)
    (world.home / "notes.txt").write_text("the room's file\n", encoding="utf-8")
    ok, why = world.module.ensure_task_tree(_p(world.home), [PROJECT], BRANCH)
    assert ok, why
    assert (world.home / ".git").is_file() and _git(world.home, "branch", "--show-current").strip() == BRANCH
    assert (world.home / "notes.txt").read_text(encoding="utf-8") == "the room's file\n"
    assert (world.home / "README.md").is_file()
    aside = [p for p in os.listdir(str(world.home.parent)) if ".rig-aside-" in p]
    assert len(aside) == 1 and (world.home.parent / aside[0] / ".git").is_dir() \
        and (world.home.parent / aside[0] / "notes.txt").is_file(), "nothing was deleted"


def test_a_path_with_files_and_no_repository_is_refused_and_untouched(world):
    world.home.mkdir(parents=True)
    (world.home / "notes.txt").write_text("somebody's file\n", encoding="utf-8")
    ok, why = world.module.ensure_task_tree(_p(world.home), [PROJECT], BRANCH)
    assert not ok
    assert "not a git init skeleton" in why
    assert (world.home / "notes.txt").is_file() and not (world.home / ".git").exists()


def test_a_git_init_that_already_holds_a_commit_is_refused_and_untouched(world):
    _skeleton(world.home)
    _git(world.home, "config", "user.email", "t@example.com")
    _git(world.home, "config", "user.name", "t")
    _git(world.home, "commit", "-q", "--allow-empty", "-m", "someone's history")
    ok, why = world.module.ensure_task_tree(_p(world.home), [PROJECT], BRANCH)
    assert not ok
    assert (world.home / ".git").is_dir()


def test_a_branch_that_does_not_exist_is_refused_without_touching_the_path(world):
    _skeleton(world.home)
    ok, why = world.module.ensure_task_tree(_p(world.home), [PROJECT], "task/never-existed")
    assert not ok and "never-existed" in why
    assert (world.home / ".git").is_dir()


def test_the_shared_checkout_is_not_a_released_tree(world):
    ok, why = world.module.ensure_task_tree(_p(world.repo), [PROJECT], BRANCH)
    assert (ok, why) == (True, "")


def test_start_conversation_refuses_a_released_path_and_never_reaches_the_canvas(world):
    (world.root / ".worktrees").mkdir(exist_ok=True)       # the root is readable (an unreadable root is unknown, not gone: git.tree_missing)
    with pytest.raises(RuntimeError, match="released tree"):
        world.module.start_conversation("read it", projects=[PROJECT], work_dir=_p(world.home),
                                        force=True, needs_claim=False, no_topic=True)
    assert not world.home.exists(), "refusing must not create the directory either"


def _reviewer_world(world, monkeypatch):
    """`start_reviewer` with everything but the tree logic replaced; records what it was asked to do."""
    m = world.module
    seen = {"started": [], "notes": [], "rows": {}}
    m.review_refused = lambda *a, **k: ""
    m.implementer_family_for = lambda cid: "x"
    m.next_review_lane = lambda *a, **k: "review"
    m.base_branch_name = lambda project: "master"
    m.task_home = lambda cid, row=None: _p(world.home)
    m.recall_goal = lambda cid: dict(seen["rows"].get(cid) or {"objective": "o"})
    m.save_goal = lambda cid, row: seen["rows"].__setitem__(cid, dict(row))
    m.card_note = lambda cid, text, keyboard=None: seen["notes"].append(text) or True
    m.say_conv = lambda cid, text, keyboard=None: seen["notes"].append(text) or True
    m.switch_profile = lambda *a, **k: None

    def fake_start(brief, **kw):
        # The moment the canvas would be asked: the directory must already be a real linked tree.
        seen["started"].append(kw.get("work_dir"))
        seen["git_is_file"] = os.path.isfile(os.path.join(kw["work_dir"], ".git"))
        return {"id": "r-1"}

    m.start_conversation = fake_start
    world.router.routes["oh_get:/conversations/r-1"] = lambda *a, **k: {"workspace": {"working_dir": _p(world.home)}}
    return seen


def test_review_dispatch_over_a_released_path_starts_the_reviewer_in_a_re_added_tree(world, monkeypatch):
    _skeleton(world.home)
    seen = _reviewer_world(world, monkeypatch)
    rcid = world.module.start_reviewer(CID, [PROJECT], BRANCH, title="t")
    assert rcid == "r-1"
    assert seen["started"] == [_p(world.home)]
    assert seen["git_is_file"] is True, "the reviewer must be started only after the tree is a linked worktree"
    assert _git(world.home, "branch", "--show-current").strip() == BRANCH


def test_review_dispatch_over_a_path_it_cannot_re_add_fails_once_and_starts_nothing(world, monkeypatch):
    world.home.mkdir(parents=True)
    (world.home / "notes.txt").write_text("not ours\n", encoding="utf-8")
    seen = _reviewer_world(world, monkeypatch)
    assert world.module.start_reviewer(CID, [PROJECT], BRANCH, title="t") is None
    assert world.module.start_reviewer(CID, [PROJECT], BRANCH, title="t") is None
    assert seen["started"] == [], "no conversation may be started in a path that is not the room's tree"
    assert len(seen["notes"]) == 1, "the same refusal is said once, not on every pass: %r" % seen["notes"]
    assert (world.home / "notes.txt").is_file() and not (world.home / ".git").exists()
