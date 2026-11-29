"""A room's tree in a project cut over to the task store (design C4, rules 1 and 2).

Measured 2026-11-21, and the reason rule 1 exists: with `docs/TASKS` in the project's `.gitignore` a room's `git add -A` adds nothing of
its own task file, so an heir, a fix round, a reviewer and a restored tree read no task file at all - the branch looks exactly like a
branch whose task never existed. Rule 1: the room's OWN paths are force-added. Rule 2: a tree of a cut-over project is seeded from the
store - every store path the tree does not track, and the seed commit of the room's own task file when the branch has none.

Real git repositories and a real shell, no host: the canvas's `oh_post` is the only thing stubbed, and it runs the script through bash.
"""
import os
import subprocess

import pytest

import conftest  # noqa: F401  (puts this checkout's rigcore first on sys.path)
import rigcore.common.taskreplay as rp
import rigcore.common.taskstore as ts
import rigcore.git as git_module

OTHER = "---\nid: other-1\nseverity: minor\nacceptance: \"it works\"\n---\n\n# Other one\n"
TASK = "---\nid: demo-1\nseverity: minor\nacceptance: \"it works\"\n---\n\n# Demo one\n"
MAP = "# Room map\n\nledger\n"


def sh(root, *args, check=True):
    done = subprocess.run(("git", "-c", "safe.directory=*", "-C", str(root)) + args, capture_output=True, text=True, timeout=60)
    if check:
        assert done.returncode == 0, "git %s: %s" % (" ".join(args), done.stderr)
    return done.stdout.strip()


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A repository cut over to the task store, and the room's branch in it: `root`, `room` (a released tree's path), the branch name."""
    root = tmp_path / "proj"
    root.mkdir()
    for rel, text in (("README.md", "hi\n"), (".freellm/branch", "master\n"),
                      ("docs/TASKS/demo-1.md", TASK), ("docs/TASKS/other-1.md", OTHER),
                      ("docs/TASKS/notes/map.md", MAP), ("docs/plans/PLAN-demo-1.md", "# Plan\n")):
        path = root.joinpath(*rel.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    sh(root, "init", "-q", "-b", "master")
    sh(root, "config", "user.email", "t@example.com")
    sh(root, "config", "user.name", "t")
    sh(root, "add", "-A")
    sh(root, "commit", "-q", "-m", "init")

    done = rp.replay(str(root))
    assert done["commits"] == 1 and not done["why"], done
    # the cut-over itself, as `rig-taskstore cutover` makes it: one commit, the files kept on disk, the ignore lines in
    sh(root, "rm", "-r", "-q", "--cached", "docs/TASKS", "docs/plans/PLAN-demo-1.md")
    with open(str(root / ".gitignore"), "a", encoding="utf-8") as handle:
        handle.write("/docs/TASKS/\ndocs/plans/PLAN-*\n")
    sh(root, "add", ".gitignore")
    sh(root, "-c", "user.name=rig", "-c", "user.email=rig@localhost", "commit", "-q", "-m", "tasks leave the branch")
    sh(root, "branch", "task/demo-1")                                     # a room branch cut from the cut-over base: it tracks no task file
    (root / "PROJECT-MAP.md").write_text("# Map\n", encoding="utf-8")     # the canonical map, added after the branch: what a tree that has none is laid down
    sh(root, "add", "-A")
    sh(root, "commit", "-q", "-m", "the map")

    monkeypatch.setenv("RIG_TASKS_STORE_PROJECTS", str(root))
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path))
    room = tmp_path / "trees" / "room" / "proj"
    sh(root, "worktree", "add", "-q", str(room), "task/demo-1")
    subprocess.run(["rm", "-rf", str(room)], check=True)
    sh(root, "worktree", "remove", "--force", str(room))
    monkeypatch.setattr(git_module._records, "project_on_host", lambda project: str(root))
    monkeypatch.setattr(git_module, "_tree_of", lambda home: (str(room), "proj"))
    monkeypatch.setattr(git_module._canvas, "oh_post",
                        lambda path, body, **kw: {"stdout": subprocess.run(
                            conftest.bash_argv(body["command"]), capture_output=True, text=True, timeout=120).stdout})
    class World:
        pass
    holder = World()
    holder.root, holder.room, holder.branch = root, room, "task/demo-1"
    return holder


def test_own_task_paths_and_the_script_that_force_adds_them():
    assert git_module.own_task_paths("demo-1") == ["docs/TASKS/demo-1.md", "docs/TASKS/plans/PLAN-demo-1*.md",
                                                   "docs/TASKS/notes/map.md"]
    assert git_module.force_add_script("/tmp/x", "demo-1") == (
        "cd /tmp/x && for f in docs/TASKS/demo-1.md 'docs/TASKS/plans/PLAN-demo-1*.md' docs/TASKS/notes/map.md;"
        " do [ -f \"$f\" ] && git add -f -- \"$f\"; done")
    assert git_module.own_task_paths("") == [] and git_module.own_task_paths("a/../b") == []
    assert git_module.force_add_script("/tmp/x", "a/../b") == "true", "nothing to add: the script must not touch the index"


def test_the_task_a_tree_is_seeded_for_is_only_a_cut_over_projects(world, monkeypatch):
    assert git_module.seed_task_of("proj", "demo-1") == "demo-1"
    monkeypatch.delenv("RIG_TASKS_STORE_PROJECTS")
    assert git_module.seed_task_of("proj", "demo-1") == "", "a project on its branch is seeded from nothing"
    assert git_module.seed_task_of("proj", "../etc/passwd") == ""


def test_a_restored_tree_of_a_cut_over_project_is_seeded_from_the_store(world):
    ok, why = git_module.ensure_task_tree("/x/.worktrees/room/proj", ["proj"], world.branch, task="demo-1")
    assert ok and not why, why
    room = world.room
    assert sh(room, "symbolic-ref", "HEAD") == "refs/heads/task/demo-1", "the tree stands on the room's branch again"
    listed = sh(room, "ls-files", "docs/TASKS").split()
    assert listed == ["docs/TASKS/demo-1.md", "docs/TASKS/notes/map.md", "docs/TASKS/plans/PLAN-demo-1.md"], listed
    assert (room / "docs" / "TASKS" / "other-1.md").read_text(encoding="utf-8") == OTHER, "another task's file is written"
    assert sh(room, "status", "--porcelain") == "?? PROJECT-MAP.md", ("the copied map is untracked, as C4 rule 2 says;"
        " the rig's hygiene (HYGIENE_TASK_AWARE) does not count it as dirt")
    subject = sh(room, "log", "-1", "--format=%s")
    assert subject.startswith("task: demo-1 seeded (") and subject.endswith(")"), subject
    assert sh(room, "log", "-1", "--format=%an|%ae") == "rig|rig@localhost", "the rig commits the seed, never the room"
    assert (room / "PROJECT-MAP.md").exists(), "the map the tree had none of"


def test_a_tree_of_a_project_on_its_branch_is_not_seeded(world, monkeypatch):
    monkeypatch.delenv("RIG_TASKS_STORE_PROJECTS")
    ok, why = git_module.ensure_task_tree("/x/.worktrees/room/proj", ["proj"], world.branch, task="demo-1")
    assert ok and not why, why
    assert sh(world.room, "symbolic-ref", "HEAD") == "refs/heads/task/demo-1"
    assert not sh(world.room, "ls-files", "docs/TASKS"), "no task file is on the branch, as before"
    assert sh(world.room, "log", "-1", "--format=%s") == "tasks leave the branch", "the branch head, no seed commit on it"
    assert not (world.room / "PROJECT-MAP.md").exists(), "and no map laid down either"
    assert sh(world.room, "status", "--porcelain") == ""


def test_ensure_task_tree_hands_the_restore_the_task_it_is_seeded_for(world, monkeypatch):
    seen = {}
    monkeypatch.setattr(git_module, "restore_tree_script",
                        lambda repo, path, branch, lock="", seed="": seen.update(seed=seed) or "echo RIG_TREE:healthy")
    git_module.ensure_task_tree("/x/.worktrees/room/proj", ["proj"], world.branch, task="demo-1")
    assert seen["seed"] == "demo-1"
    git_module.ensure_task_tree("/x/.worktrees/room/proj", ["proj"], world.branch)
    assert seen["seed"] == ""


def test_a_rooms_own_commit_force_adds_only_its_own_paths(world, tmp_path, monkeypatch):
    """`git_commit_task`'s `git add -A` adds nothing under `docs/TASKS` (it is ignored): the room's own task file, its plan and the map's
    notes must reach the branch, and no other task's file may. The commit is real, through the same bash the canvas would run."""
    room = world.room
    git_module.ensure_task_tree("/x/.worktrees/room/proj", ["proj"], world.branch, task="demo-1")   # a healthy, seeded tree
    monkeypatch.setattr(git_module._records, "recall_goal", lambda cid: {"task": "demo-1", "branch": world.branch})
    monkeypatch.setattr(git_module._records, "task_root", lambda cid, project: str(room))
    monkeypatch.setattr(git_module._records, "row_projects", lambda row: ["proj"])
    (room / "src" ).mkdir(exist_ok=True)
    (room / "src" / "widget.py").write_text("x = 1\n", encoding="utf-8")
    (room / "docs" / "TASKS" / "demo-1.md").write_text(TASK + "\naccepted by the room\n", encoding="utf-8")

    made = git_module.git_commit_task(["proj"], "worked on demo-1", cid="abcdef1234")
    assert made and made[0][2] is None, made

    assert (room / "docs" / "TASKS" / "demo-1.md").read_text(encoding="utf-8").endswith("accepted by the room\n")
    assert sh(room, "ls-files", "docs/TASKS", "src").split() == [
        "docs/TASKS/demo-1.md", "docs/TASKS/notes/map.md", "docs/TASKS/plans/PLAN-demo-1.md", "src/widget.py"]
    assert sh(room, "log", "-1", "--format=%s").startswith("робота агента: worked on demo-1")
    assert sh(room, "log", "-1", "--format=%an|%ae") == "agent|agent@local"
    assert sh(room, "status", "--porcelain") == "?? PROJECT-MAP.md", ("the room's edit of its own task file is committed,"
        " not left dirty; the copied map is the untracked one the rig regenerates")
    assert ts.tip(str(world.root)) and os.path.exists(str(world.root / "docs" / "TASKS" / "demo-1.md"))