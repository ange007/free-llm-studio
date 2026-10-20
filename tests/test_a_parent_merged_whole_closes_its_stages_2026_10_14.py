"""A parent task merged whole left its stages open, and the dispatcher opened a room on an orphan stage.

Task: docs/TASKS/rig-merge-2026-10-14-a-parent-merged-whole-leaves-its-stages-open.md

  * when a task moves to `done/` through review-server's `move_task_file_committed()` (the one path under
    `close_task_on_verdict`, the carried-close thread and `close_task_by_hand`), every open task whose `parent:`
    names it goes in the same commit, with a one-line note;
  * the shell fragment the merge path runs in the sandbox (`rigcore.merge.finish._task_close_move_commands`)
    does the same;
  * a stage whose parent is under `done/` is refused by the file hold, so a missed close never gets a room.

Run: `pytest tests/test_a_parent_merged_whole_closes_its_stages_2026_10_14.py -q` (tier 1 - no network, no live host).
"""
import subprocess

import conftest
import rigcore.common.parked as parked
import rigcore.common.taskfile as taskfile
import rigcore.merge.finish as finish


def _git(root, *args):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _project(base, name="demo-proj"):
    root = base / name
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "README.md").write_text("hi\n", encoding="utf-8")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "init")
    (root / "docs" / "TASKS").mkdir(parents=True)
    return root


def _task(root, task_id, parent=""):
    text = "---\nid: %s\nproject: demo-proj\nseverity: minor\n%sacceptance: \"it works\"\n---\n\n# %s\n" % (
        task_id, ('parent: %s\n' % parent) if parent else "", task_id)
    (root / "docs" / "TASKS" / (task_id + ".md")).write_text(text, encoding="utf-8")


def _commit_all(root):
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "tasks")


def _tree(root):
    _task(root, "demo-a")
    _task(root, "demo-a-s1", parent="demo-a")
    _task(root, "demo-a-s2", parent='"demo-a"')
    _task(root, "demo-a-s1-s1", parent="demo-a-s1")      # a stage of a stage goes too
    _task(root, "demo-b")
    _task(root, "demo-b-s1", parent="demo-b")            # another parent's stage stays
    _task(root, "demo-c")
    _commit_all(root)


def test_open_stages_of_names_every_descendant_and_nothing_else(tmp_path):
    root = _project(tmp_path)
    _tree(root)
    got = taskfile.open_stages_of(str(root / "docs" / "TASKS"), "demo-a")
    assert sorted(got) == ["demo-a-s1", "demo-a-s1-s1", "demo-a-s2"]
    assert taskfile.open_stages_of(str(root / "docs" / "TASKS"), "demo-c") == []
    assert taskfile.open_stages_of(str(tmp_path / "missing"), "demo-a") == []


def test_the_closing_note_is_one_line_and_added_once():
    once = taskfile.with_closed_note("# t\n", "demo-a")
    assert once.rstrip("\n").splitlines()[-1] == "Closed: its parent demo-a merged whole."
    assert taskfile.with_closed_note(once, "demo-a") == once


def test_a_parent_moved_to_done_takes_its_open_stages_in_the_same_commit(review_server, tmp_path):
    root = _project(tmp_path / "projects")
    _tree(root)
    before = _git(root, "rev-list", "--count", "HEAD").strip()
    done_rel, why = review_server.move_task_file_committed("demo-proj", "demo-a", "file: demo-a merged, task moved to done/")
    assert done_rel == "docs/TASKS/done/demo-a.md", why
    assert int(_git(root, "rev-list", "--count", "HEAD")) == int(before) + 1, "one commit for the parent and its stages"
    tasks = root / "docs" / "TASKS"
    for stage in ("demo-a-s1", "demo-a-s2", "demo-a-s1-s1"):
        assert not (tasks / (stage + ".md")).exists()
        text = (tasks / "done" / (stage + ".md")).read_text(encoding="utf-8")
        assert "Closed: its parent demo-a merged whole." in text
    assert (tasks / "demo-b-s1.md").exists() and (tasks / "demo-c.md").exists() and (tasks / "demo-b.md").exists()
    assert _git(root, "status", "--porcelain").strip() == ""


def test_closing_by_hand_closes_the_stages_too(review_server, tmp_path):
    root = _project(tmp_path / "projects")
    _tree(root)
    target, why = review_server.close_task_by_hand("demo-proj", "demo-a", "done elsewhere")
    assert target, why
    assert (root / "docs" / "TASKS" / "done" / "demo-a-s1.md").exists()


def test_the_merge_path_shell_fragment_closes_the_stages_too(tmp_path):
    root = _project(tmp_path)
    _task(root, "demo-a")
    _task(root, "demo-a-s1", parent="demo-a")
    _task(root, "demo-b-s1", parent="demo-b")
    _commit_all(root)
    lines = finish._task_close_move_commands("demo-a", "-c user.name=t -c user.email=t@example.com", "file: demo-a merged, task moved to done/")
    done = subprocess.run(["bash", "-c", "cd %s && %s" % (root, "\n".join(lines))], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    tasks = root / "docs" / "TASKS"
    assert (tasks / "done" / "demo-a.md").exists() and (tasks / "done" / "demo-a-s1.md").exists()
    assert "Closed: its parent demo-a merged whole." in (tasks / "done" / "demo-a-s1.md").read_text(encoding="utf-8")
    assert (tasks / "demo-b-s1.md").exists()
    assert _git(root, "status", "--porcelain").strip() == ""
    assert len(_git(root, "log", "--format=%s").strip().splitlines()) == 3, "init, tasks, and one close commit"


def test_a_stage_whose_parent_is_in_done_is_refused_by_the_file_hold(tmp_path):
    root = _project(tmp_path)
    _task(root, "demo-a-s1", parent="demo-a")
    tasks = root / "docs" / "TASKS"
    fields = {"parent": "demo-a"}
    assert taskfile.parent_in_done(str(tasks), fields, "demo-a-s1") == "", "the parent is nowhere: nothing to say"
    _task(root, "demo-a")
    assert taskfile.parent_in_done(str(tasks), fields, "demo-a-s1") == "", "the parent is still open"
    (tasks / "done").mkdir()
    (tasks / "demo-a.md").rename(tasks / "done" / "demo-a.md")
    parent = taskfile.parent_in_done(str(tasks), fields, "demo-a-s1")
    assert parent == "demo-a"
    why = parked.file_hold(fields, parent_done=parent)
    assert "demo-a" in why and "done/" in why
    assert parked.file_hold(fields) == "", "without the parent's answer the hold is the old one"


def test_the_dispatcher_and_the_panel_both_ask_for_the_parent(autodispatch):
    import os
    source = conftest.read_source(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-autodispatch"))
    assert "_parked.file_hold(fields, parent_done=_taskfile.parent_in_done(" in source
    panel = conftest.read_source(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "review-server"))
    assert "_taskfile.parent_in_done(" in panel
