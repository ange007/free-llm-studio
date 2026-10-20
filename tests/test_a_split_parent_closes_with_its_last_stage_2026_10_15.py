"""A split parent stayed open after every one of its stages merged.

A parent whose stages are all in `done/` closes in the same commit as its last stage, and so up the chain; a one-shot sweep
closes the ones already stranded.

  * `rigcore.common.stageclose.finished_in` is the rule: stages = ids the `split into` line names (singly or as a range) plus
    every task whose `parent:` names it; all of them done and at least one;
  * `review-server`'s `move_task_file_committed()` closes the parents in the task's own commit, with the note;
  * the merge path does it through the sandbox shell (`finish.parents_closed_by` + `_task_close_move_commands`);
  * `review-server --close-finished-parents [--apply]` sweeps every project, skipping one whose canonical index is dirty.

Run: `pytest tests/test_a_split_parent_closes_with_its_last_stage_2026_10_15.py -q` (tier 1 - no network, no live host).
"""
import subprocess

import conftest
import rigcore.common.stageclose as stageclose
import rigcore.merge.finish as finish

NOTE = "Closed: all its stages merged (%s)."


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
    (root / "docs" / "TASKS" / "done").mkdir(parents=True)
    return root


def _task(root, task_id, parent="", blocked="", done=False):
    head = "id: %s\nseverity: minor\n" % task_id + ("parent: %s\n" % parent if parent else "") + ('blocked_on: "%s"\n' % blocked if blocked else "")
    where = root / "docs" / "TASKS" / ("done" if done else "") / (task_id + ".md")
    where.write_text("---\n%sacceptance: \"it works\"\n---\n\n# %s\n" % (head, task_id), encoding="utf-8")


def _commit_all(root):
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "tasks")


def _split_tree(root):
    """demo-a split into s1, s2 (listed in blocked_on); s2 is itself split into s2-x, s2-y (by `parent:` only)."""
    _task(root, "demo-a", blocked="split into demo-a-s1, demo-a-s2 (rig-autodispatch 2026-10-12)")
    _task(root, "demo-a-s1", parent="demo-a", done=True)
    _task(root, "demo-a-s2", parent="demo-a", blocked="split into demo-a-s2-x")
    _task(root, "demo-a-s2-x", parent="demo-a-s2", done=True)
    _task(root, "demo-a-s2-y", parent="demo-a-s2")
    _task(root, "demo-b", blocked="split into demo-b-s1, demo-b-s2")
    _task(root, "demo-b-s1", done=True)
    _task(root, "demo-b-s2")
    _commit_all(root)


def test_the_last_stage_closing_closes_the_parent_and_a_partly_done_split_stays_open(tmp_path):
    root = _project(tmp_path)
    _split_tree(root)
    tasks = str(root / "docs" / "TASKS")
    assert stageclose.finished_parents(tasks, ["demo-b-s2"]) == [("demo-b", ["demo-b-s1", "demo-b-s2"])]
    assert stageclose.finished_parents(tasks, ["demo-a-s2-x"]) == [], "demo-a-s2-y is still open"
    assert stageclose.finished_parents(tasks, ["demo-a-s1"]) == []
    assert stageclose.finished_parents(tasks) == [], "nothing is finished yet without a closing task"


def test_the_chain_goes_upward(tmp_path):
    root = _project(tmp_path)
    _split_tree(root)
    got = stageclose.finished_parents(str(root / "docs" / "TASKS"), ["demo-a-s2-y"])
    assert got == [("demo-a-s2", ["demo-a-s2-x", "demo-a-s2-y"]), ("demo-a", ["demo-a-s1", "demo-a-s2"])]


def test_a_range_in_the_split_line_names_its_stages_and_a_parent_with_no_stage_never_closes(tmp_path):
    root = _project(tmp_path)
    _task(root, "demo-r", blocked="split into demo-r-s01..s03")
    _task(root, "demo-r-s01", done=True)
    _task(root, "demo-r-s02", done=True)
    _task(root, "demo-r-s03")
    _task(root, "demo-lonely", blocked="split into nothing-we-have")
    _commit_all(root)
    tasks = str(root / "docs" / "TASKS")
    assert stageclose.finished_parents(tasks) == []
    assert stageclose.finished_parents(tasks, ["demo-r-s03"]) == [("demo-r", ["demo-r-s01", "demo-r-s02", "demo-r-s03"])]


def test_the_close_moves_the_parents_in_the_same_commit_with_the_note(review_server, tmp_path):
    root = _project(tmp_path / "projects")
    _split_tree(root)
    before = int(_git(root, "rev-list", "--count", "HEAD"))
    done_rel, why = review_server.move_task_file_committed("demo-proj", "demo-a-s2-y", "file: demo-a-s2-y merged, task moved to done/")
    assert done_rel, why
    assert int(_git(root, "rev-list", "--count", "HEAD")) == before + 1
    tasks = root / "docs" / "TASKS"
    assert not (tasks / "demo-a-s2.md").exists() and not (tasks / "demo-a.md").exists()
    assert NOTE % "demo-a-s2-x, demo-a-s2-y" in (tasks / "done" / "demo-a-s2.md").read_text(encoding="utf-8")
    assert NOTE % "demo-a-s1, demo-a-s2" in (tasks / "done" / "demo-a.md").read_text(encoding="utf-8")
    assert (tasks / "demo-b.md").exists() and (tasks / "demo-b-s2.md").exists()
    assert _git(root, "status", "--porcelain").strip() == ""


def test_a_close_that_leaves_another_stage_open_leaves_the_parent_open(review_server, tmp_path):
    root = _project(tmp_path / "projects")
    _split_tree(root)
    done_rel, why = review_server.move_task_file_committed("demo-proj", "demo-a-s2-y", "file: moved")
    assert done_rel, why
    _task(root, "demo-d", blocked="split into demo-d-s1, demo-d-s2")
    _task(root, "demo-d-s1", parent="demo-d")
    _task(root, "demo-d-s2", parent="demo-d")
    _commit_all(root)
    done_rel, why = review_server.move_task_file_committed("demo-proj", "demo-d-s1", "file: moved")
    assert done_rel, why
    assert (root / "docs" / "TASKS" / "demo-d.md").exists() and (root / "docs" / "TASKS" / "demo-d-s2.md").exists()


def test_the_merge_path_shell_fragment_closes_the_parents_too(tmp_path, monkeypatch):
    root = _project(tmp_path)
    _split_tree(root)

    def local_shell(path, body):                          # the sandbox shell, run here
        run = subprocess.run(["bash", "-c", body["command"]], capture_output=True, text=True, timeout=60)
        return {"stdout": run.stdout, "stderr": run.stderr}

    monkeypatch.setattr(finish._canvas, "oh_post", local_shell)
    parents = finish.parents_closed_by("demo-a-s2-y", str(root))
    assert [p for p, _ in parents] == ["demo-a-s2", "demo-a"]
    lines = finish._task_close_move_commands("demo-a-s2-y", "-c user.name=t -c user.email=t@example.com", "file: moved", "", parents)
    done = subprocess.run(["bash", "-c", "cd %s && %s" % (root, "\n".join(lines))], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    tasks = root / "docs" / "TASKS"
    for name in ("demo-a-s2", "demo-a", "demo-a-s2-y"):
        assert (tasks / "done" / (name + ".md")).exists() and not (tasks / (name + ".md")).exists()
    assert NOTE % "demo-a-s1, demo-a-s2" in (tasks / "done" / "demo-a.md").read_text(encoding="utf-8")
    assert (tasks / "demo-b.md").exists()
    assert _git(root, "status", "--porcelain").strip() == ""


def _stranded(root):
    _task(root, "demo-c", blocked="split into demo-c-s1, demo-c-s2")
    _task(root, "demo-c-s1", parent="demo-c", done=True)
    _task(root, "demo-c-s2", parent="demo-c", done=True)
    _commit_all(root)


def test_the_sweep_lists_in_a_dry_run_and_closes_on_apply_and_is_idempotent(review_server, tmp_path):
    root = _project(tmp_path / "projects")
    _stranded(root)
    head = _git(root, "rev-parse", "HEAD")
    rows = review_server.close_finished_parents()
    assert rows == [("demo-proj", "demo-c", ["demo-c-s1", "demo-c-s2"], "would close")]
    assert _git(root, "rev-parse", "HEAD") == head and (root / "docs" / "TASKS" / "demo-c.md").exists(), "a dry run writes nothing"
    rows = review_server.close_finished_parents(apply=True)
    assert [r[3] for r in rows] == ["closed"]
    done = (root / "docs" / "TASKS" / "done" / "demo-c.md").read_text(encoding="utf-8")
    assert NOTE % "demo-c-s1, demo-c-s2" in done
    assert _git(root, "status", "--porcelain").strip() == ""
    assert review_server.close_finished_parents(apply=True) == [], "a second run finds nothing"


def test_the_sweep_skips_a_project_with_a_dirty_index(review_server, tmp_path):
    root = _project(tmp_path / "projects")
    _stranded(root)
    (root / "staged.txt").write_text("x\n", encoding="utf-8")
    _git(root, "add", "staged.txt")
    rows = review_server.close_finished_parents(apply=True)
    assert len(rows) == 1 and rows[0][3].startswith("skipped"), rows
    assert (root / "docs" / "TASKS" / "demo-c.md").exists()
    assert _git(root, "diff", "--cached", "--name-only").strip() == "staged.txt"
