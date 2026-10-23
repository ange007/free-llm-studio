"""`rigcore.common.taskreplay` - the store's history from the base's first-parent history, and the shadow comparison (design step 3).

One store commit per base commit that changed a store path, with the original author, dates and subject plus `base <sha12>`; `index.json` and
unrelated plans stay out; a follow-up made after its parent closed is still "made after" in the store (`open_at_close` answers the same from
the store and from the base); the dry run writes nothing in the project and names every file that differs.
"""
import os
import subprocess

import pytest

import conftest  # noqa: F401
import rigcore.common.taskfile as tf
import rigcore.common.taskreplay as rp
import rigcore.common.taskstore as ts

NAME = "Room Maker"
EMAIL = "room@example.com"


def task(task_id, extra=""):
    return "---\nid: %s\nseverity: minor\nacceptance: \"works\"\n---\n\n# %s\n%s" % (task_id, task_id, extra)


class Repo:
    def __init__(self, tmp):
        self.root = str(tmp / "proj")
        os.makedirs(self.root)
        self.env = dict(os.environ, GIT_AUTHOR_NAME=NAME, GIT_AUTHOR_EMAIL=EMAIL, GIT_COMMITTER_NAME="Committer", GIT_COMMITTER_EMAIL="c@example.com")
        self.clock = 1700000000
        self.git("init", "-q", "-b", "master")

    def git(self, *args):
        out = subprocess.run(["git", "-c", "safe.directory=*", "-C", self.root] + list(args), env=self.env, capture_output=True, text=True)
        assert out.returncode == 0, (args, out.stderr)
        return out.stdout.strip()

    def write(self, rel, text):
        path = os.path.join(self.root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def commit(self, subject, files=None):
        for rel, text in (files or {}).items():
            self.write(rel, text)
        self.git("add", "-A")
        self.clock += 100
        self.env["GIT_AUTHOR_DATE"] = "%d +0200" % self.clock
        self.env["GIT_COMMITTER_DATE"] = "%d +0000" % (self.clock + 5)
        self.git("commit", "-q", "-m", subject)
        return self.git("rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    r = Repo(tmp_path)
    r.commit("init", {"README": "hi\n"})
    r.commit("task: parent and child filed", {"docs/TASKS/parent.md": task("parent"), "docs/TASKS/child.md": task("child"), "docs/TASKS/index.json": "{}\n"})
    r.commit("code only", {"src/a.py": "a\n"})
    r.git("checkout", "-q", "-b", "task/room")
    r.commit("room work", {"src/b.py": "b\n", "docs/plans/PLAN-parent.md": "plan of parent\n", "docs/plans/PLAN-other.md": "a human plan\n"})
    r.git("checkout", "-q", "master")
    r.clock += 100
    r.env["GIT_AUTHOR_DATE"] = r.env["GIT_COMMITTER_DATE"] = "%d +0000" % r.clock
    r.git("merge", "--no-ff", "-q", "-m", "the room merged", "task/room")
    return r


def finish_parent(r):
    os.makedirs(os.path.join(r.root, "docs", "TASKS", "done"), exist_ok=True)
    r.git("mv", "docs/TASKS/parent.md", "docs/TASKS/done/parent.md")
    return r.commit("file: parent merged, task moved to done/")


def log_rows(root, rev, fmt="%H|%an|%ae|%ad|%cn|%cd|%s"):
    out = subprocess.run(["git", "-c", "safe.directory=*", "-C", root, "log", "--reverse", "--date=raw", "--format=" + fmt, rev], capture_output=True, text=True)
    return [row for row in out.stdout.splitlines() if row]


def test_replay_writes_one_store_commit_per_base_commit_that_changed_a_store_path(repo):
    finish_parent(repo)
    repo.commit("an index only", {"docs/TASKS/index.json": "{\"n\": 2}\n"})
    repo.commit("follow-up filed", {"docs/TASKS/followup.md": task("followup")})
    done = rp.replay(repo.root)
    assert not done["why"], done
    assert done["commits"] == 4 and done["skipped"] == 1, done                 # filed, the room merge, the close, the follow-up; the index-only commit has no store change
    rows = log_rows(repo.root, ts.REF, "%s")
    assert rows[0] == "task: parent and child filed" and rows[1] == "the room merged" and rows[-1] == "follow-up filed"
    base = {row.split("|")[-1]: row.split("|") for row in log_rows(repo.root, "master")}
    stored = {row.split("|")[-1]: row.split("|") for row in log_rows(repo.root, ts.REF)}
    for subject, row in stored.items():
        assert row[1:6] == base[subject][1:6], "author, committer and both dates are the base commit's: " + subject
    body = subprocess.run(["git", "-C", repo.root, "log", "-1", "--format=%B", ts.REF], capture_output=True, text=True).stdout
    assert "base %s" % repo.git("rev-parse", "master")[:12] in body and "follow-up filed" in body


def test_the_store_holds_docs_tasks_without_the_derived_index_and_only_a_tasks_own_plans(repo):
    rp.replay(repo.root)
    held = ts.paths(repo.root, "")
    assert "docs/TASKS/index.json" not in held and "docs/TASKS/parent.md" in held and "docs/TASKS/child.md" in held
    assert "docs/TASKS/plans/PLAN-parent.md" in held, "a room plan is stored under docs/TASKS/plans/, matched to its task"
    assert "docs/TASKS/plans/PLAN-other.md" not in held and not [p for p in held if p.startswith("docs/plans")], "a plan that is no task's is documentation"
    assert ts.store_read(repo.root, "docs/TASKS/plans/PLAN-parent.md")[1] == "plan of parent\n"
    assert not [p for p in held if not p.startswith("docs/TASKS/")]


def test_replay_refuses_a_store_that_exists_continues_it_with_incremental_and_replaces_it_with_force(repo):
    first = rp.replay(repo.root)
    assert first["commits"] == 2
    again = rp.replay(repo.root)
    assert again["why"] and ts.tip(repo.root) == first["tip"]
    repo.commit("follow-up filed", {"docs/TASKS/followup.md": task("followup")})
    more = rp.replay(repo.root, incremental=True)
    assert more["commits"] == 1 and not more["why"]
    assert len(log_rows(repo.root, ts.REF)) == 3
    assert rp.replay(repo.root, incremental=True)["commits"] == 0
    forced = rp.replay(repo.root, force=True)
    assert forced["commits"] == 3 and len(log_rows(repo.root, ts.REF)) == 3


def test_a_base_that_was_rewritten_cannot_be_continued_by_incremental(repo):
    rp.replay(repo.root)
    repo.git("checkout", "-q", "--orphan", "other")
    repo.git("rm", "-rq", "--cached", ".")
    repo.commit("a different root", {"docs/TASKS/x.md": task("x")})
    repo.git("branch", "-M", "master")
    done = rp.replay(repo.root, incremental=True)
    assert done["why"] and "--force" in done["why"]


def test_open_at_close_answers_the_same_from_the_store_and_from_the_base(repo, monkeypatch):
    finish_parent(repo)
    repo.commit("follow-up filed", {"docs/TASKS/followup.md": task("followup", "parent: parent\n")})
    tasks_dir = os.path.join(repo.root, "docs", "TASKS")
    monkeypatch.delenv(tf.HISTORY_PROJECTS_KEY, raising=False)
    monkeypatch.delenv(tf.STORE_PROJECTS_KEY, raising=False)
    from_base = {t: tf.open_at_close(tasks_dir, "parent", t) for t in ("child", "followup", "nonexistent")}
    assert from_base == {"child": True, "followup": False, "nonexistent": False}
    assert not rp.replay(repo.root)["why"]
    monkeypatch.setenv(tf.HISTORY_PROJECTS_KEY, "proj")
    assert tf.history_rev(repo.root) == tf.TASKS_REF
    from_store = {t: tf.open_at_close(tasks_dir, "parent", t) for t in ("child", "followup", "nonexistent")}
    assert from_store == from_base


def test_open_at_close_from_a_store_that_is_missing_cannot_tell(repo, monkeypatch):
    finish_parent(repo)
    tasks_dir = os.path.join(repo.root, "docs", "TASKS")
    monkeypatch.setenv(tf.HISTORY_PROJECTS_KEY, "proj")
    assert tf.open_at_close(tasks_dir, "parent", "child") is None, "no store: the caller keeps its old reading, nothing is guessed"


def test_the_file_moves_the_state_model_reads_are_the_same_in_the_store(repo):
    """`state.inputs._reopened` asks `git log --diff-filter=AR --name-only %ct` of the base; the store gives the same tasks and times."""
    finish_parent(repo)
    repo.git("mv", "docs/TASKS/done/parent.md", "docs/TASKS/parent.md")
    repo.commit("parent re-opened")
    assert not rp.replay(repo.root)["why"]

    def reopened(rev):
        out = subprocess.run(["git", "-C", repo.root, "log", "--diff-filter=AR", "--name-only", "--format=%x01%ct", "-n", "50", rev, "--", ":(glob)docs/TASKS/*.md"],
                             capture_output=True, text=True).stdout
        found, stamp = {}, 0
        for line in out.splitlines():
            if line.startswith("\x01"):
                stamp = int(line[1:])
            elif line.endswith(".md"):
                found.setdefault(line, stamp)
        return found

    assert reopened(ts.REF) == reopened("master") and "docs/TASKS/parent.md" in reopened(ts.REF)


def test_shadow_finds_no_mismatch_and_writes_nothing_in_the_project(repo):
    finish_parent(repo)
    refs_before = repo.git("for-each-ref")
    objects_before = repo.git("count-objects", "-v")
    report = rp.shadow(repo.root)
    assert report["commits"] == 3 and report["compared"] == 3 and not report["mismatches"] and not report["why"], report
    assert rp.shadow_lines(report)[1].endswith("YES")
    assert repo.git("for-each-ref") == refs_before and repo.git("count-objects", "-v") == objects_before
    assert not ts.tip(repo.root), "no refs/rig/tasks was made"


def test_shadow_names_every_file_that_differs(repo, monkeypatch):
    real = rp.store_tree

    # drop `child.md` from every store tree: the comparison, which reads the base another way, must say so
    def without_child(src, dst, commit):
        tree, why = real(src, dst, commit)
        if not tree or tree == rp.EMPTY_TREE:
            return tree, why
        docs = rp._ls(dst, tree)[0][2]
        tasks = rp._ls(dst, docs)[0][2]
        entries = [row for row in rp._ls(dst, tasks) if row[3] != "child.md"]
        new_tasks, _ = rp._mktree(dst, entries)
        new_docs, _ = rp._mktree(dst, [("040000", "tree", new_tasks, "TASKS")])
        return rp._mktree(dst, [("040000", "tree", new_docs, "docs")])

    monkeypatch.setattr(rp, "store_tree", without_child)
    report = rp.shadow(repo.root)
    assert report["mismatches"] and {m["path"] for m in report["mismatches"]} == {"docs/TASKS/child.md"}
    assert {m["kind"] for m in report["mismatches"]} == {"missing from the store"}
    assert "base tip" in {m["commit"] for m in report["mismatches"]}
    assert rp.shadow_lines(report)[1].endswith("NO (%d mismatch(es))" % len(report["mismatches"]))


def test_a_project_without_tasks_replays_to_nothing(tmp_path):
    r = Repo(tmp_path)
    r.commit("init", {"README": "hi\n"})
    done = rp.replay(r.root)
    assert done["commits"] == 0 and not done["tip"] and not done["why"]


def test_the_cli_door_runs_shadow_and_refuses_the_cut_over(repo):
    import importlib.machinery
    import importlib.util
    path = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-taskstore")
    loader = importlib.machinery.SourceFileLoader("rig_taskstore_cli", path)
    spec = importlib.util.spec_from_loader("rig_taskstore_cli", loader)
    cli = importlib.util.module_from_spec(spec)
    loader.exec_module(cli)
    assert cli.main(["shadow", repo.root]) == 0
    assert cli.main(["cutover", repo.root]) == 2 and cli.main(["rollback", repo.root]) == 2
    assert cli.main(["status", repo.root]) == 1
    assert cli.main(["replay", repo.root]) == 0 and cli.main(["status", repo.root]) == 0
    assert cli.main(["log", repo.root]) == 0
