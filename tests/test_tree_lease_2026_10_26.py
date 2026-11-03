"""The rig's writers take the tree lease project sync v2's bisync takes (design 2026-10-25 project sources and sync, 4.3; task
rig-core-2026-10-25-rig-writers-take-the-tree-lease): a bisync never runs while the rig writes into the tree, and the reverse. ONE helper
(`rigcore.common.treelease.held`) over `projectsource.lease_take`; `split.commit_files` no longer has a flock of its own.
"""
import os
import re
import threading
import time

import pytest

import conftest
import rigcore.common.mergecode as code
import rigcore.common.projectsource as ps
import rigcore.common.treelease as treelease
import rigcore.merge.finish as finish
import rigcore.panel.taskclose as taskclose
import rigcore.panel.taskwrite as taskwrite
import rigcore.split as split

RIGCORE = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore")


@pytest.fixture()
def tree(tmp_path, monkeypatch):
    """A projects root with one project (a git checkout by its `.git` directory), and a registry that knows nothing."""
    root = tmp_path / "projects"
    (root / "shop" / ".git").mkdir(parents=True)
    monkeypatch.setenv("PROJECTS_ROOT", str(root))
    monkeypatch.setattr(treelease._source, "registry", lambda store=None: {"units": {}, "projects": {}})
    return root


def sync_takes(root, key="shop", minutes=10):
    """What rig-projsync does at the start of a run."""
    assert ps.lease_take(str(root), key, "rig-projsync", "sync-1", minutes) == ""


def test_a_writer_holds_the_syncs_lease_for_its_write_and_a_sync_meets_it(tree):
    with treelease.held(str(tree / "shop")):
        got = ps.lease_take(str(tree), "shop", "rig-projsync", "sync-1", 10)
        assert got.startswith("rig-writer ")                                  # projjobs waits for this holder up to two minutes
        assert os.path.isfile(str(tree / ps.LEASES / "shop.json"))
    assert ps.lease_read(str(tree), "shop") == {}                             # the lease went with the write
    assert ps.lease_take(str(tree), "shop", "rig-projsync", "sync-1", 10) == ""


def test_a_writer_that_meets_a_sync_does_not_wait_and_says_the_seconds_left(tree):
    sync_takes(tree)
    started = time.time()
    with pytest.raises(treelease.TreeBusy) as busy:
        with treelease.held(str(tree / "shop"), wait=60):
            raise AssertionError("the write must not run")
    assert time.time() - started < 2 and 500 < busy.value.seconds <= 600 and busy.value.holder == "rig-projsync"
    assert "retry" in str(busy.value) and "shop" in str(busy.value)
    assert ps.lease_read(str(tree), "shop")["run"] == "sync-1"               # the sync's lease is untouched


def test_busy_asks_without_taking(tree):
    assert treelease.busy(str(tree / "shop")) == ""
    sync_takes(tree)
    assert "a sync of shop" in treelease.busy(str(tree / "shop"))
    assert ps.lease_read(str(tree), "shop")["run"] == "sync-1"


def test_an_expired_sync_lease_is_broken_by_the_writer(tree):
    assert ps.lease_take(str(tree), "shop", "rig-projsync", "dead", 10, now=time.time() - 3600) == ""
    with treelease.held(str(tree / "shop")):
        assert ps.lease_read(str(tree), "shop")["holder"] == "rig-writer"


def test_two_writers_of_one_tree_take_turns_and_one_thread_may_enter_twice(tree):
    order = []

    def second():
        with treelease.held(str(tree / "shop"), wait=20):
            order.append("second")

    with treelease.held(str(tree / "shop")):
        with treelease.held(str(tree / "shop")):                              # re-entrant in its own thread: no second lease, no self-wait
            order.append("nested")
        worker = threading.Thread(target=second)
        worker.start()
        time.sleep(0.3)
        assert order == ["nested"] and worker.is_alive()                      # the other writer waits (not a sync: it is allowed to)
        assert ps.lease_read(str(tree), "shop")["holder"] == "rig-writer"
    worker.join(15)
    assert order == ["nested", "second"]
    assert ps.lease_read(str(tree), "shop") == {}


def test_a_container_project_leases_its_unit_and_a_scratch_worktree_nothing(tree, monkeypatch):
    monkeypatch.setattr(treelease._source, "registry", lambda store=None: {"units": {}, "projects": {"php-foundation": {"unit": "libs"}}})
    assert treelease.target(str(tree / "php-foundation")) == (str(tree), "libs")
    assert treelease.target(str(tree / "shop")) == (str(tree), "shop")
    assert treelease.target(str(tree / ".worktrees" / "_split-x" / "shop")) is None
    with treelease.held(str(tree / ".worktrees" / "_merge-1" / "shop")):
        assert not os.path.exists(str(tree / ps.LEASES))


def test_a_tree_outside_the_projects_root_is_leased_beside_itself(tree, tmp_path):
    other = tmp_path / "elsewhere" / "repo"
    other.mkdir(parents=True)
    with treelease.held(str(other)):
        assert os.path.isfile(str(tmp_path / "elsewhere" / ps.LEASES / "repo.json"))


# ---------------------------------------------------------------------------------------------------- the six writers

def test_commit_files_has_no_flock_of_its_own_and_is_held_back_by_a_sync(tree, monkeypatch):
    assert not hasattr(split, "ADVANCE_LOCK") and "fcntl" not in open(os.path.join(RIGCORE, "split.py"), encoding="utf-8").read()
    ran = []
    monkeypatch.setattr(split, "_commit_files_unlocked", lambda *a: ran.append(a) or ("sha", ""))
    sync_takes(tree)
    sha, why = split.commit_files(str(tree / "shop"), str(tree), "k", {}, "m")
    assert sha == "" and "sync" in why and "retry" in why and ran == []        # scout, splitter, panel edits, pack admit all end here
    ps.lease_drop(str(tree), "shop", "sync-1")
    assert split.commit_files(str(tree / "shop"), str(tree), "k", {}, "m") == ("sha", "") and len(ran) == 1


def test_the_merge_is_held_back_while_a_sync_holds_the_lease_and_runs_when_it_ends(tree, monkeypatch):
    ran = []
    monkeypatch.setattr(finish, "_git_finish_branch_locked", lambda *a: ran.append(a) or [("shop", code.MERGED, "x")])
    merge = finish.git_finish_branch.__wrapped__                                # the room's step stamp is not what this proves
    sync_takes(tree)
    held_back = merge("c1", ["shop"], "task/x", "t")
    assert [(p, c) for p, c, _d in held_back] == [("shop", code.TREE_BUSY)] and "sync" in held_back[0][2] and ran == []
    ps.lease_drop(str(tree), "shop", "sync-1")
    assert merge("c1", ["shop"], "task/x", "t") == [("shop", code.MERGED, "x")] and len(ran) == 1
    assert ps.lease_read(str(tree), "shop") == {}                               # dropped when the merge ended


def test_a_merge_of_two_projects_leases_both_and_gives_back_the_first_when_the_second_is_busy(tree, monkeypatch):
    (tree / "blog" / ".git").mkdir(parents=True)
    monkeypatch.setattr(finish, "_git_finish_branch_locked", lambda *a: [("blog", code.MERGED, "x")])
    ps.lease_take(str(tree), "shop", "rig-projsync", "sync-1", 10)
    out = finish.git_finish_branch.__wrapped__("c1", ["blog", "shop"], "task/x", "t")
    assert [r[1] for r in out] == [code.TREE_BUSY, code.TREE_BUSY]
    assert ps.lease_read(str(tree), "blog") == {}                               # blog's lease did not stay behind


def test_the_task_write_and_the_task_close_answer_a_sync_with_the_seconds_left(tree, monkeypatch):
    sync_takes(tree)
    monkeypatch.setattr(taskclose._legacy_panel, "PROJECTS_ROOT", str(tree), raising=False)
    done, why = taskclose.move_task_file_committed("shop", "t1", "close")
    assert done == "" and "sync" in why and "retry" in why
    monkeypatch.setattr(taskwrite, "_write_and_commit", lambda *a: ({"ok": True}, 200))
    ps.lease_drop(str(tree), "shop", "sync-1")
    monkeypatch.setattr(taskclose, "_move_task_file_committed_locked", lambda *a: ("docs/TASKS/done/t1.md", ""))
    assert taskclose.move_task_file_committed("shop", "t1", "close") == ("docs/TASKS/done/t1.md", "")
    assert ps.lease_read(str(tree), "shop") == {}


# ---------------------------------------------------------------------------------------------------- the grep test

# A line that runs git with a write verb. The files below are the rig's writers into a project's canonical tree: each takes the lease
# (it names `treelease`), or is `split.py` (the one commit path: scout, splitter, panel edits, packs, improvements all end in `commit_files`).
GIT_WRITE = re.compile(r"""(\["git"|\bgit\s+-C|\b_git\(|\bgit_in\()[^\n]*["' ,](add|commit|merge|checkout|reset|revert|mv|cherry-pick|apply)["' ,\]]""")
LEASED = {"split.py", "merge/finish.py", "panel/taskwrite.py", "panel/taskclose.py"}
# The other files that run a git write. None is one of the six writers of the task: they write a room's worktree or a scratch tree, or they are
# a later task's (conflict patches, the revert button, the new-project init, git.py's helpers on the canvas side). A NEW file with a git write
# is in neither list and fails here: it takes the lease (and joins LEASED) or says, here, why it need not.
UNLEASED = {
    "decide.py": "the revert button and the automatic merge's check (`treelease.busy`); the revert itself is a later task",
    "git.py": "git helpers that run in the canvas sandbox on room worktrees; the canonical commit of a task is `commit_files`",
    "gate/validate.py": "a room's worktree", "gate/landing.py": "a room's worktree", "gate/rounds.py": "a room's worktree",
    "gate/refresh.py": "a room's worktree", "review/tree.py": "a reviewer's scratch tree",
    "common/taskconflict.py": "shell helpers the landing tree and the squash run on a scratch index, and the refresh on a room's worktree: no canonical tree write",
    "review/patchapply.py": "a room's own worktree (the reviewer's patch is applied there, in the canvas sandbox)",
    "merge/conflicts.py": "the conflict resolver's patch door: a later task",
    "review/patchapply.py": "a room's worktree (a reviewer's patch on the reviewed head)",
    "common/newproject.py": "a project that does not exist yet (`git init`)",
}


def _hits():
    found = {}
    for base, _dirs, files in os.walk(RIGCORE):
        for name in files:
            if not name.endswith(".py"):
                continue
            path = os.path.join(base, name)
            rel = os.path.relpath(path, RIGCORE).replace(os.sep, "/")
            text = open(path, encoding="utf-8").read()
            if any(GIT_WRITE.search(line) for line in text.splitlines() if not line.lstrip().startswith("#")):
                found[rel] = text
    return found


def test_every_git_write_against_a_canonical_tree_is_inside_the_lease_or_listed():
    found = _hits()
    unknown = sorted(set(found) - LEASED - set(UNLEASED))
    assert not unknown, "a git write in %s: take `treelease.held` around it (and list the file in LEASED), or list it in UNLEASED with the reason" % unknown
    for rel in sorted(LEASED):
        assert rel in found, "%s no longer writes: drop it from LEASED" % rel
        assert "treelease" in found[rel], "%s writes into a canonical tree and does not use the tree lease" % rel
    assert sorted(set(UNLEASED) - set(found)) == [], "an UNLEASED file that no longer writes: drop it from the list"


def test_there_is_one_lock_scheme_for_a_tree():
    """No flock on a checkout and no second lease file in the writers: the lease of projectsource is the only lock."""
    for rel in ("split.py", "merge/finish.py", "panel/taskwrite.py", "panel/taskclose.py", "common/treelease.py"):
        text = open(os.path.join(RIGCORE, rel), encoding="utf-8").read()
        assert "fcntl" not in text and "O_EXCL" not in text, rel
    assert "lease_take" in open(os.path.join(RIGCORE, "common", "treelease.py"), encoding="utf-8").read()
