"""A merge and a close by hand build their commit with a scratch index, no checkout (2026-11-02).

Measured on CT 109 over the NFS projects share, on throwaway `--shared` clones of the live trees: the merge's scratch worktree cost kontrl
82 s to add and 21 s to remove (pie-js 26 + 8 s) for a squash and a commit of about 1 s; `git merge-tree --write-tree`, a scratch index with
only `docs/TASKS` written out and `commit-tree` build the same tree in 0.55 s (pie-js 0.2 s). The owner's close by hand checked the whole
project out the same way to move one file; it now commits through `split.commit_object`.

Real git, the helpers of `test_git_finish_branch_safe_merge` and `test_merge_is_one_squashed_commit_2026_10_31`; the canvas shell is a real
`bash`. Each merge test records every command the merge sends and holds that none of them adds a worktree.
"""

import os
import subprocess

import conftest
import pytest
import rigcore.common.mergecode as mergecode
import test_git_finish_branch_safe_merge as base
import test_merge_is_one_squashed_commit_2026_10_31 as squashed


@pytest.fixture(autouse=True)
def _this_checkouts_rigcore():
    conftest._reassert_rigcore_path_priority()


def _recording(router):
    """Every shell command the merge sends, run for real and kept in order."""
    real = router.routes["oh_post:/bash/execute_bash_command"]
    sent = []

    def run(body):
        sent.append(body["command"])
        return real(body)
    router.routes["oh_post:/bash/execute_bash_command"] = run
    return sent


def _no_checkout(sent, root):
    assert not [c for c in sent if "worktree add" in c], "a merge adds no worktree"
    trees = [line[len("worktree "):] for line in base._git(root, "worktree", "list", "--porcelain").splitlines() if line.startswith("worktree ")]
    assert [t for t in trees if t != base._p(root) and "/room-" not in t] == [], "the project and its room trees, nothing else"
    scratches = sorted({line[2:].strip("'") for c in sent for line in c.splitlines() if line.startswith("S=")})
    assert scratches and all("/rig-merge-" in s or "/rig-cfapply-" in s for s in scratches), scratches
    assert not [s for s in scratches if os.path.exists(s)], "the scratch directory is removed"


def _old_squash_tree(root, tmp_path, base_sha, branch, slug):
    """The tree the old build made for the same merge: a scratch worktree at the base, `merge --squash`, the task file's `git mv`."""
    ref = tmp_path / "old-build"
    base._git(root, "worktree", "add", "-q", "--detach", str(ref), base_sha)
    try:
        base._git(ref, "merge", "--squash", branch)
        (ref / "docs" / "TASKS" / "done").mkdir(parents=True, exist_ok=True)
        base._git(ref, "mv", "docs/TASKS/%s.md" % slug, "docs/TASKS/done/%s.md" % slug)
        return base._git(ref, "write-tree").strip()
    finally:
        base._git(root, "worktree", "remove", "--force", str(ref))


def _tree_rows(root, treeish):
    return dict(line.split("\t", 1)[::-1] for line in base._git(root, "ls-tree", "-r", treeish).splitlines())


def test_a_squash_of_a_clean_branch_builds_no_worktree(tmp_path):
    scratch, module, router, a, b = squashed._setup(tmp_path)
    squashed._wire_both(module, router, scratch, a, b)
    root = scratch["project_root"]
    base_before = base._git(root, "rev-parse", "master").strip()
    old_tree = _old_squash_tree(root, tmp_path, base_before, a["branch"], a["slug"])
    sent = _recording(router)

    results = module.git_finish_branch("cid-aaaa-0001", [scratch["project"]], a["branch"], "demo task a")

    assert [s for _p, s, _d in results] == [mergecode.MERGED], results
    _no_checkout(sent, root)
    # the same tree the old build landed: every path and blob, the task file's moved copy aside (it carries the Outcome section)
    done = "docs/TASKS/done/%s.md" % a["slug"]
    new_rows, old_rows = _tree_rows(root, "master"), _tree_rows(root, old_tree)
    assert {k: v for k, v in new_rows.items() if k != done} == {k: v for k, v in old_rows.items() if k != done}
    assert done in new_rows and "docs/TASKS/%s.md" % a["slug"] not in new_rows
    moved = base._git(root, "show", "master:" + done)
    assert moved.startswith(base._git(root, "show", "%s:docs/TASKS/%s.md" % (base_before, a["slug"])).rstrip("\n"))
    assert "## Outcome (rig," in moved
    # one commit, one parent (the base it was built on), the merge's own name, the message `merge/squash.message` writes plus the close line
    parents = base._git(root, "log", "-1", "--format=%P", "master").split()
    assert parents == [base_before]
    assert base._git(root, "log", "-1", "--format=%an <%ae>|%cn <%ce>", "master").strip() == "agent <agent@local>|agent <agent@local>"
    import rigcore.merge.squash as squash
    ref = squash.archive_ref(a["slug"], a["branch"], "cid-aaaa-0001")
    expected = squash.message(a["slug"], "demo task a", ["cid-aaaa-0001"], a["branch"], a["head"], ref, "")
    expected += "\n" + squash.MERGED_LINE % a["slug"] + "\n"
    stored = base._git(root, "cat-file", "commit", "master").split("\n\n", 1)[1]
    assert "\n".join(line for line in stored.split("\n") if not line.startswith("gate: ")) == expected, stored
    assert base._git(root, "rev-parse", ref).strip() == a["head"], "the room's commits are archived"
    assert base._git(root, "status", "--porcelain").strip() == "", "the owner's checkout was fast-forwarded, nothing left in it"


def test_a_conflict_keeps_its_code_and_nothing_moves_without_a_checkout(tmp_path):
    scratch, module, router, a, b = squashed._setup(tmp_path)
    squashed._wire_both(module, router, scratch, a, b)
    root = scratch["project_root"]
    base._write(root / "a.txt", "the base wrote a.txt first\n")
    base._git(root, "add", "a.txt")
    base._git(root, "commit", "-q", "-m", "base: a.txt")
    before = base._git(root, "rev-parse", "master").strip()
    refs_before = base._git(root, "for-each-ref", "--format=%(refname) %(objectname)")
    sent = _recording(router)

    results = module.git_finish_branch("cid-aaaa-0001", [scratch["project"]], a["branch"], "demo task a")

    [(_project, state, detail)] = results
    assert state == mergecode.CONFLICT and "a.txt" in detail, results
    assert base._git(root, "rev-parse", "master").strip() == before
    assert base._git(root, "for-each-ref", "--format=%(refname) %(objectname)") == refs_before, "no ref moved, the branch is kept"
    assert (root / "a.txt").read_text(encoding="utf-8") == "the base wrote a.txt first\n"
    assert ((module.recall_goal("cid-aaaa-0001") or {}).get("conflicts") or {})[scratch["project"]]["files"] == ["a.txt"]
    _no_checkout(sent, root)


def test_a_moved_base_is_built_on_again_without_a_checkout(tmp_path):
    scratch, module, router, a, b = squashed._setup(tmp_path)
    squashed._wire_both(module, router, scratch, a, b)
    root = scratch["project_root"]
    sent = _recording(router)
    recorded = router.routes["oh_post:/bash/execute_bash_command"]
    moved = []

    def racing(body):
        got = recorded(body)
        if "commit-tree" in body["command"] and not moved:
            squashed._intruder(root, "improve-1.md")          # another rig writer commits between the build and the advance
            moved.append(1)
        return got
    router.routes["oh_post:/bash/execute_bash_command"] = racing

    results = module.git_finish_branch("cid-aaaa-0001", [scratch["project"]], a["branch"], "demo task a")

    assert moved and [s for _p, s, _d in results] == [mergecode.MERGED], results
    assert len([c for c in sent if "merge-tree --write-tree" in c]) == 2, "built twice: once on the old base, once on the moved one"
    (top_parents, top_subject, _body), (_p2, intruder_subject, _b2) = squashed._commits(root, 2)
    assert top_subject == "demo-task-a" and len(top_parents) == 1 and intruder_subject.startswith("task: improve-1.md")
    assert (root / "docs" / "TASKS" / "proposed" / "improve-1.md").exists() and (root / "a.txt").exists()
    _no_checkout(sent, root)


# --------------------------------------------------------------------------------------------------------------------- close by hand


def _git(root, *args):
    out = subprocess.run(("git", "-c", "safe.directory=*", "-C", str(root)) + args, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _project(projects_root):
    root = projects_root / "demo-proj"
    (root / "docs" / "TASKS").mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    base._write(root / "README.md", "hi\n")
    base._write(root / "notes.txt", "the owner's notes\n")
    for task, parent in (("demo-a", ""), ("demo-a-s1", "demo-a"), ("demo-b", "")):
        base._write(root / "docs" / "TASKS" / (task + ".md"),
                    "---\nid: %s\n%s---\n\n# %s\n" % (task, ("parent: %s\n" % parent) if parent else "", task))
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    return root


def test_a_close_by_hand_in_a_dirty_tree_commits_only_its_files_without_a_checkout(review_server, tmp_path):
    rs = review_server
    root = _project(tmp_path / "projects")
    base._write(root / "notes.txt", "the owner's notes, EDITED and not committed\n")
    base._write(root / "scratch-of-the-owner.txt", "untracked\n")
    base._write(root / "docs" / "TASKS" / "demo-b.md", "---\nid: demo-b\n---\n\n# demo-b, edited by the owner\n")
    before = _git(root, "rev-parse", "HEAD").strip()

    target, why = rs.close_task_by_hand("demo-proj", "demo-a", note="looked at it")

    assert target, why
    assert _git(root, "rev-parse", "HEAD^").strip() == before, "one commit on HEAD"
    changed = sorted(_git(root, "show", "--name-status", "--no-renames", "--format=", "HEAD").split("\n"))
    assert [c for c in changed if c] == ["A\tdocs/TASKS/done/demo-a-s1.md", "A\tdocs/TASKS/done/demo-a.md",
                                         "D\tdocs/TASKS/demo-a-s1.md", "D\tdocs/TASKS/demo-a.md"], "the task and its open stage, nothing else"
    done = (root / "docs" / "TASKS" / "done" / "demo-a.md").read_text(encoding="utf-8")
    assert done.startswith("---\nid: demo-a\n---\n\n# demo-a\n") and "closed by hand" in done and "looked at it" in done
    assert "demo-a" in (root / "docs" / "TASKS" / "done" / "demo-a-s1.md").read_text(encoding="utf-8").split("# demo-a-s1", 1)[1]
    assert _git(root, "log", "-1", "--format=%s|%an <%ae>").strip() == "file: demo-a closed by hand, task moved to done/|owner <owner@panel>"
    # the owner's own edits are exactly as they were
    assert (root / "notes.txt").read_text(encoding="utf-8") == "the owner's notes, EDITED and not committed\n"
    assert (root / "scratch-of-the-owner.txt").exists()
    assert "edited by the owner" in (root / "docs" / "TASKS" / "demo-b.md").read_text(encoding="utf-8")
    status = sorted(line for line in _git(root, "status", "--porcelain").splitlines() if line.strip())
    assert status == [" M docs/TASKS/demo-b.md", " M notes.txt", "?? scratch-of-the-owner.txt"]
    # no scratch worktree, registered or on disk
    assert _git(root, "worktree", "list", "--porcelain").count("worktree ") == 1
    assert not (tmp_path / "projects" / ".worktrees").exists()


def test_a_close_of_a_task_never_committed_refuses_and_writes_nothing(review_server, tmp_path):
    rs = review_server
    root = _project(tmp_path / "projects")
    base._write(root / "docs" / "TASKS" / "demo-new.md", "---\nid: demo-new\n---\n")
    before = _git(root, "rev-parse", "HEAD").strip()

    target, why = rs.close_task_by_hand("demo-proj", "demo-new")

    assert target == "" and "source not committed" in why, why
    assert _git(root, "rev-parse", "HEAD").strip() == before
    assert (root / "docs" / "TASKS" / "demo-new.md").exists() and not (root / "docs" / "TASKS" / "done").exists()
    assert not [p for p in os.listdir(str(tmp_path / "projects")) if p.startswith(".worktrees")]


# --------------------------------------------------------------------------------------------------------------------- the patch door


def test_a_resolvers_patch_lands_with_its_task_file_without_a_checkout(tmp_path, monkeypatch):
    import test_apply_conflict_patch_safe as patchsafe
    scratch = patchsafe._scratch(tmp_path)
    root = scratch["project_root"]
    (root / "docs" / "TASKS").mkdir(parents=True)
    base._write(root / "docs" / "TASKS" / "fixture-task.md", "---\nid: fixture-task\n---\n\n# fixture-task\n")
    _git(root, "add", "docs")
    _git(root, "commit", "-q", "-m", "task")
    before = _git(root, "rev-parse", "master").strip()
    module, router = conftest.load_bridge(tmp_path, env=patchsafe._env(scratch))
    patchsafe._wire(module, router, "cfapply-noworktree", monkeypatch)
    router.routes["oh_get:/conversations/cfapply-noworktree"] = {"tags": {"task": "fixture-task", "project": scratch["project"]}}
    sent = _recording(router)

    ok, detail, master_commit = module.apply_conflict_patch("cfapply-noworktree", scratch["project"], scratch["branch"],
                                                            patchsafe._entry(scratch), "resolve the conflict")

    assert ok and master_commit, detail
    assert _git(root, "log", "-1", "--format=%P", "master").split() == [before], "one commit on the base it was built on"
    changed = sorted(c for c in _git(root, "show", "--name-status", "--no-renames", "--format=", "master").split("\n") if c)
    assert changed == ["A\tdocs/TASKS/done/fixture-task.md", "D\tdocs/TASKS/fixture-task.md", "M\tshared.txt"], changed
    assert "shared ONE RESOLVED" in (root / "shared.txt").read_text(encoding="utf-8")
    assert _git(root, "status", "--porcelain").strip() == ""
    assert not [c for c in sent if "worktree add" in c]
    scratches = sorted({line[2:].strip("'") for c in sent for line in c.splitlines() if line.startswith("S=")})
    assert scratches and all("/rig-cfapply-" in s and not os.path.exists(s) for s in scratches), scratches
