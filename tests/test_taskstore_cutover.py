"""`rig-taskstore cutover` / `rollback` - step 9 of the bookkeeping design (2026-10-23), on one fixture project.

Measured before it: the store was inert and no project was listed in `RIG_TASKS_STORE_PROJECTS`, so leaving the base branch meant a
hand-made `git rm --cached` and `.gitignore` in every project, and coming back meant a hand-made `git add -f`. Here the door is the
CLI: ONE commit on the base takes `docs/TASKS` (and the plans a branch tracked) out of the index, the files stay on disk as the store's
copy, the project is named in `/etc/rig.conf`, and a rollback puts the store's tip back on the branch while the history keeps being read
from the store. Every refusal is checked for what it did NOT write. Real git repositories, a rig.conf of the test's own, no host.
"""
import os
import subprocess

import pytest

import conftest  # noqa: F401  (puts this checkout's rigcore first on sys.path)
import rigconf
import rigcore.common.taskfile as tf
import rigcore.common.taskreplay as rp
import rigcore.common.taskstore as ts

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-taskstore")
TASK = "---\nid: demo-1\nseverity: minor\nacceptance: \"it works\"\n---\n\n# Demo one\n"
PLAN = "# Plan demo-1\n"


def sh(root, *args, check=True):
    done = subprocess.run(("git", "-c", "safe.directory=*", "-C", str(root)) + args, capture_output=True, text=True, timeout=60)
    if check:
        assert done.returncode == 0, "git %s: %s" % (" ".join(args), done.stderr)
    return done.stdout.strip()


def tracked(root):
    return sh(root, "ls-files", "docs/TASKS", "docs/plans").split()


def ignore_lines(root):
    return (root / ".gitignore").read_text(encoding="utf-8").splitlines()


def base_state(root):
    """(HEAD, the tree of the index, `git status`): what a cut-over's base commit changes once, and what a store write must not touch."""
    return (sh(root, "rev-parse", "HEAD"), sh(root, "write-tree"), sh(root, "status", "--porcelain"))


@pytest.fixture
def proj(tmp_path):
    """A fixture project whose store was never made."""
    root = tmp_path / "proj"
    (root / "docs" / "TASKS").mkdir(parents=True)
    (root / "docs" / "plans").mkdir(parents=True)
    (root / ".freellm").mkdir(parents=True)
    (root / "README.md").write_text("hi\n", encoding="utf-8")
    (root / ".freellm" / "branch").write_text("master\n", encoding="utf-8")
    (root / "docs" / "TASKS" / "demo-1.md").write_text(TASK, encoding="utf-8")
    (root / "docs" / "plans" / "PLAN-demo-1.md").write_text(PLAN, encoding="utf-8")
    (root / ".gitignore").write_text("other/\n", encoding="utf-8")
    sh(root, "init", "-q", "-b", "master")
    sh(root, "config", "user.email", "t@example.com")
    sh(root, "config", "user.name", "t")
    sh(root, "add", "-A")
    sh(root, "commit", "-q", "-m", "init")
    return root


@pytest.fixture
def levelled(tmp_path):
    """The same fixture project with a store that equals its base branch - what a cut-over requires (step 3's replay)."""
    root = tmp_path / "levelled"
    root.mkdir()
    (root / "docs" / "TASKS").mkdir(parents=True)
    (root / "docs" / "plans").mkdir(parents=True)
    (root / ".freellm").mkdir(parents=True)
    (root / "README.md").write_text("hi\n", encoding="utf-8")
    (root / ".freellm" / "branch").write_text("master\n", encoding="utf-8")
    (root / "docs" / "TASKS" / "demo-1.md").write_text(TASK, encoding="utf-8")
    (root / "docs" / "plans" / "PLAN-demo-1.md").write_text(PLAN, encoding="utf-8")
    (root / ".gitignore").write_text("other/\n", encoding="utf-8")
    sh(root, "init", "-q", "-b", "master")
    sh(root, "config", "user.email", "t@example.com")
    sh(root, "config", "user.name", "t")
    sh(root, "add", "-A")
    sh(root, "commit", "-q", "-m", "init")
    done = rp.replay(str(root))
    assert done["commits"] == 1 and not done["why"], done
    on_base = ts.paths(str(root), "docs/TASKS/", "master")
    held = ts.blobs_at(str(root), ts.tip(str(root)), sorted(on_base))
    assert held == on_base, "the store holds every blob the base holds"
    return root


@pytest.fixture
def cli(tmp_path, monkeypatch):
    """`rig-taskstore` against a rig.conf of this test's own (the one door of that file, and its `RIG_CONF` name)."""
    conf = tmp_path / "rig.conf"
    conf.write_text("", encoding="utf-8")
    monkeypatch.setenv("RIG_CONF", str(conf))
    monkeypatch.setattr(rigconf, "CONF", str(conf))       # every reader of the file takes this one
    return conftest._load_module_from_path(SCRIPT, "rig_taskstore", {"RIG_CONF": str(conf)})


@pytest.fixture
def marked(levelled):
    """A project that says the store itself: its own committed `.freellm/taskstore` (first line the word `store`), with no name in
    `RIG_TASKS_STORE_PROJECTS` - what a NEW project from the panel starts with (2026-11-30)."""
    (levelled / ".freellm" / "taskstore").write_text("store\n", encoding="utf-8")
    sh(levelled, "add", "--", ".freellm/taskstore")
    sh(levelled, "commit", "-q", "-m", "the project's own declaration of the store")
    assert tf.marked_store(str(levelled)) and not rigconf.get(tf.STORE_PROJECTS_KEY), "the marker is the only door"
    return levelled


def test_cutover_leaves_the_branch_in_one_commit_and_the_store_takes_over(levelled, cli, tmp_path):
    root = str(levelled)
    before = ts.tip(root)
    base_before = sh(levelled, "rev-parse", "HEAD")

    assert cli.main(["cutover", root]) == 0

    base_after = sh(levelled, "rev-parse", "HEAD")
    assert base_after != base_before
    assert sh(levelled, "rev-list", "--count", "%s..%s" % (base_before, base_after)) == "1", "ONE commit on the base"
    assert sh(levelled, "log", "-1", "--format=%s") == "tasks leave the branch"
    assert tracked(levelled) == [], "no task file is on the branch any more"
    assert "/docs/TASKS/" in ignore_lines(levelled) and "docs/plans/PLAN-*" in ignore_lines(levelled)
    assert (levelled / "docs" / "TASKS" / "demo-1.md").read_text(encoding="utf-8") == TASK, "the files stay on disk as the copy"
    assert (levelled / "docs" / "plans" / "PLAN-demo-1.md").read_text(encoding="utf-8") == PLAN
    assert sh(levelled, "status", "--porcelain") == "", "the copy is ignored, not untracked"
    assert ts.tip(root) == before, "the store did not move"
    assert tf.place_rev(root, "master") == tf.TASKS_REF and tf.history_rev(root) == tf.TASKS_REF
    assert "RIG_TASKS_STORE_PROJECTS=%s" % root in (tmp_path / "rig.conf").read_text(encoding="utf-8")


def test_after_the_cutover_a_write_lands_in_the_store_and_the_base_does_not_move(levelled, cli):
    root = str(levelled)
    assert cli.main(["cutover", root]) == 0
    state = base_state(levelled)

    blob, text = ts.store_read(root, "docs/TASKS/demo-1.md")
    sha, why = ts.commit_copy(root, {"docs/TASKS/demo-1.md": (blob, text + "accepted by the owner\n")},
                              "task: demo-1 edited by the owner", project="proj")
    assert sha and not why, why

    assert base_state(levelled) == state, "the base's HEAD, index and tree did not move"
    assert ts.store_read(root, "docs/TASKS/demo-1.md")[1].endswith("accepted by the owner\n")
    assert "accepted by the owner" in (levelled / "docs" / "TASKS" / "demo-1.md").read_text(encoding="utf-8"), "the copy is laid down too"
    assert sh(levelled, "status", "--porcelain") == ""
    assert cli.main(["status", root]) == 0
    assert cli.main(["sync", root]) == 0


def test_a_write_the_store_alone_makes_leaves_the_copy_for_the_next_sync(levelled, cli):
    """The same write through `commit` and not `commit_copy`: the store has it, the copy does not yet, and the next
    sync lays it down and calls it `written` (`test_sync_lays_down_what_the_store_moved_on_to...`)."""
    root = str(levelled)
    assert cli.main(["cutover", root]) == 0
    blob, text = ts.store_read(root, "docs/TASKS/demo-1.md")
    sha, why = ts.commit(root, {"docs/TASKS/demo-1.md": (blob, text + "accepted by the owner\n")}, "task: demo-1 edited by the owner")
    assert sha and not why, why
    assert (levelled / "docs" / "TASKS" / "demo-1.md").read_text(encoding="utf-8") == text, "the copy is not written by the commit"
    report = ts.sync(root)
    assert report["written"] == ["docs/TASKS/demo-1.md"] and not report["restored"] and not report["outside"], report
    assert "accepted by the owner" in (levelled / "docs" / "TASKS" / "demo-1.md").read_text(encoding="utf-8")


def test_a_form_built_from_an_older_blob_is_refused_by_name(levelled, cli):
    root = str(levelled)
    assert cli.main(["cutover", root]) == 0
    stale = ts.store_read(root, "docs/TASKS/demo-1.md")[0]
    sha, _why = ts.commit(root, {"docs/TASKS/demo-1.md": (stale, TASK + "\nchanged meanwhile\n")}, "task: demo-1 edited by the owner")
    assert sha
    sha, why = ts.commit(root, {"docs/TASKS/demo-1.md": (stale, TASK + "\nan edit on the stale form\n")}, "task: demo-1 edited on a stale form")
    assert not sha and "docs/TASKS/demo-1.md changed meanwhile" in why, why


def test_rollback_puts_the_stores_tip_back_on_the_branch_and_loses_no_history(levelled, cli, tmp_path):
    root = str(levelled)
    assert cli.main(["cutover", root]) == 0
    blob, text = ts.store_read(root, "docs/TASKS/demo-1.md")
    accepted = text + "\n## Outcome\n\naccepted by the owner\n"
    sha, why = ts.commit(root, {"docs/TASKS/demo-1.md": (blob, accepted)}, "task: demo-1 accepted by the owner")
    assert sha and not why, why
    tip_before = ts.tip(root)

    assert cli.main(["rollback", root]) == 0
    tracked_files = tracked(levelled)
    assert tracked_files == ["docs/TASKS/demo-1.md", "docs/TASKS/plans/PLAN-demo-1.md"], tracked_files
    assert (levelled / "docs" / "TASKS" / "demo-1.md").read_text(encoding="utf-8") == accepted, "the store's tip, on the branch"
    assert "/docs/TASKS/" not in ignore_lines(levelled) and "docs/plans/PLAN-*" in ignore_lines(levelled)
    assert sh(levelled, "status", "--porcelain") == ""
    assert ts.tip(root) == tip_before, "the store ref is never removed"
    assert tf.place_rev(root, "master") == "master"
    assert tf.history_rev(root) == tf.TASKS_REF, "the history keeps being read from the store"
    conf = (tmp_path / "rig.conf").read_text(encoding="utf-8")
    assert "RIG_TASKS_STORE_PROJECTS=" in conf and "RIG_TASKS_HISTORY_PROJECTS=%s" % root in conf


def test_the_rollback_of_a_project_that_started_on_the_store_takes_its_own_declaration_out(marked, cli):
    root = str(marked)
    tip_before = ts.tip(root)
    assert cli.main(["rollback", root]) == 0
    assert not tf.marked_store(root) and not tf.cut_over(root), "the project's own file was the whole door, and it is out"
    assert sh(marked, "ls-files", "--", ".freellm/taskstore").strip() == "", "the marker left the index and the tree"
    assert tf.place_rev(root, "master") == "master", "the base answers again"
    assert tf.is_task_project(root), "the tasks are on the branch"
    assert ts.tip(root) == tip_before, "the store ref is never removed"
    assert sh(marked, "status", "--porcelain") == ""
    assert rigconf.get(tf.STORE_PROJECTS_KEY) == "" and rigconf.get(tf.HISTORY_PROJECTS_KEY) == "", \
        "a project that started on the store was never listed: the rig's own file was not written"


def test_a_rollback_whose_marker_git_cannot_take_out_is_refused_and_nothing_is_committed(marked, cli, monkeypatch, capsys):
    """The marker is in the base's COMMIT (that is what `marked_store` read), so a refused `git rm` refuses the rollback: it may never be
    taken out by an unlink of the worktree copy, because git would still track it and the next commit would put `docs/TASKS` back while
    the store is still read - both doors true at once, with an answer that says the rollback went through (review 2026-12-01)."""
    root = str(marked)
    head_before, index_before = sh(marked, "rev-parse", "HEAD"), sh(marked, "write-tree")
    assert tf.marked_store(root)

    real_git = cli._git

    def shut_the_door(root_, *rest):
        if rest == ("rm", "-q", "--", "/".join(tf.MARKER)):
            return 128, "", "the test shut the door"                     # an index lock, a read-only tree: git refuses the one step
        return real_git(root_, *rest)

    monkeypatch.setattr(cli, "_git", shut_the_door)
    assert cli.main(["rollback", root]) == 2, "the declaration could not be taken out of git: refused, never a half rollback"
    monkeypatch.undo()

    assert "could not be taken out of git" in capsys.readouterr().out, "the answer names what was refused"
    assert tf.marked_store(root), "the project still reads the store: no base commit moved either door"
    assert sh(marked, "rev-parse", "HEAD") == head_before, "no base commit was made"
    assert sh(marked, "write-tree") == index_before, "nothing was staged"
    assert sh(marked, "ls-files", "--", ".freellm/taskstore").strip() == ".freellm/taskstore", "the marker is still tracked"
    assert (marked / ".freellm" / "taskstore").is_file(), "and still in the tree: git did not take it out, and neither did anything else"
    assert "/docs/TASKS/" not in ignore_lines(marked), "no .gitignore line was written"
    assert rigconf.get(tf.STORE_PROJECTS_KEY) == "", "the rig's list holds no name of a project that started on the store"


def test_a_refused_cutover_writes_nothing(levelled, cli):
    root = str(levelled)
    base_before = sh(levelled, "rev-parse", "HEAD")

    (levelled / "docs" / "TASKS" / "demo-1.md").write_text(TASK + "\nedited after the replay\n", encoding="utf-8")
    sh(levelled, "commit", "-qam", "the base moves past the store")
    assert cli.main(["cutover", root]) == 2, "the store is behind the base"
    assert "/docs/TASKS/" not in ignore_lines(levelled), "no .gitignore line was written"
    assert tracked(levelled) == ["docs/TASKS/demo-1.md", "docs/plans/PLAN-demo-1.md"], "nothing left the index"

    rp.replay(root, force=True)                                              # level again: the next refusal is another one
    (levelled / "docs" / "TASKS" / "demo-1.md").write_text(TASK + "\nuncommitted\n", encoding="utf-8")
    assert cli.main(["cutover", root]) == 2, "the canonical tree has uncommitted changes"
    assert "/docs/TASKS/" not in ignore_lines(levelled)
    sh(levelled, "checkout", "-q", "--", "docs/TASKS/demo-1.md")

    sh(levelled, "checkout", "-q", "-b", "somewhere-else")                   # the base is declared in .freellm/branch, not guessed from HEAD
    head_before = sh(levelled, "rev-parse", "HEAD")
    assert cli.main(["cutover", root]) == 2, "the tree does not stand on the base branch"
    assert sh(levelled, "rev-parse", "HEAD") == head_before
    assert "/docs/TASKS/" not in ignore_lines(levelled)
    assert tracked(levelled) != [], "nothing was removed from the index"
    assert base_before != head_before


def test_a_project_without_a_store_a_second_cutover_and_a_rollback_of_one_that_never_left_are_refused(proj, levelled, cli):
    root = str(proj)
    assert cli.main(["cutover", root]) == 2, "there is no task store here"
    assert cli.main(["rollback", root]) == 2, "and no rollback neither"
    assert "/docs/TASKS/" not in ignore_lines(proj) and tracked(proj) != []

    root = str(levelled)
    assert cli.main(["cutover", root]) == 0
    head = sh(levelled, "rev-parse", "HEAD")
    assert cli.main(["cutover", root]) == 2, "it already reads the store"
    assert sh(levelled, "rev-parse", "HEAD") == head, "the second cutover made no commit"

    assert cli.main(["rollback", root]) == 0
    assert cli.main(["rollback", root]) == 2, "it is back on the branch"