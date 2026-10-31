"""A task lands as ONE squashed commit, and consecutive merges into one project work (owner report 2026-10-31, decisions 2026-10-27).

Measured on CT 109: the owner's merges of ced26954 (components/vue-block-builder, 2026-10-31 19:23:29), f389ff8c, 5737d2a7, 1b7a15f6 and 7d25cc45
(2026-10-28) were refused "не злилось (hint: Diverging branches can't be fast-forwarded ...)". The merge read the base's head, built its merge
commit on it, and then `git merge --ff-only` in the owner's checkout (`merge/finish.py`, the old `_run_ff`) found the base had moved: the review's
improvement task of the merge before it ("task: <slug>-improvements proposed by the review of <slug>", `panel.improvefile`, written by
review-server on the host) landed on the base in between - 7295edb at 19:23:06, 3da27b9 at 22:03:13 - and the bridge's tree lease is a file in
the container (`/mnt/mega/.rig-leases`) that no host writer sees.

Now the merge builds one squashed commit (`merge.squash`: the work and the task file's move, subject the task id, the room's commits kept as
`refs/rig/merged/<task>/<cid8>`) on the base as it is at that moment, and when the base moves before the advance it builds again. Real git, the
helpers of `test_git_finish_branch_safe_merge`.
"""
import conftest
import pytest
import rigcore.common.mergecode as mergecode
import test_git_finish_branch_safe_merge as base


@pytest.fixture(autouse=True)
def _this_checkouts_rigcore():
    conftest._reassert_rigcore_path_priority()


def _room(scratch, tmp_path, name, path, text, slug):
    """A second (or first) room: its own worktree on its own branch cut from master, one commit changing `path`, its task file on master."""
    root = scratch["project_root"]
    branch = "task/demo-proj-%s-%s" % (name, "c0ffee%02d" % len(name))
    room_root = tmp_path / ("room-" + name)
    room_path = room_root / scratch["project"]
    base._git(root, "worktree", "add", "-b", branch, str(room_path), "master")
    base._write(room_path / path, text)
    base._git(room_path, "add", path)
    base._git(room_path, "commit", "-q", "-m", "room work: %s, step 1" % name)
    base._write(room_path / path, text + "more\n")
    base._git(room_path, "commit", "-q", "-am", "room work: %s, step 2" % name)
    return {"branch": branch, "room_root": room_root, "room_path": room_path, "slug": slug,
            "head": base._git(room_path, "rev-parse", "HEAD").strip()}


def _task_files(scratch, *slugs):
    root = scratch["project_root"]
    (root / "docs" / "TASKS").mkdir(parents=True, exist_ok=True)
    for slug in slugs:
        base._write(root / "docs" / "TASKS" / (slug + ".md"), "---\nid: %s\n---\n\n# %s\n\n- [ ] do it\n" % (slug, slug))
    base._git(root, "add", "docs")
    base._git(root, "commit", "-q", "-m", "tasks")


def _row(scratch, room):
    return dict(base._base_row(scratch), branch=room["branch"], worktree=base._p(room["room_root"]), task=room["slug"],
                created="2026-10-31T00:00:00Z")


def _setup(tmp_path):
    scratch = base._scratch(tmp_path)
    _task_files(scratch, "demo-task-a", "demo-task-b")
    a = _room(scratch, tmp_path, "aaaa", "a.txt", "a one\n", "demo-task-a")
    b = _room(scratch, tmp_path, "bbbb", "b.txt", "b one\n", "demo-task-b")
    module, router = conftest.load_bridge(tmp_path, env=base._env(scratch))
    return scratch, module, router, a, b


def _wire_both(module, router, scratch, a, b):
    base._wire(module, router, scratch, "cid-aaaa-0001")
    router.routes["oh_get:/conversations/cid-bbbb-0002"] = {"tags": {"task": b["slug"]}}
    module.save_goal("cid-aaaa-0001", _row(scratch, a))
    module.save_goal("cid-bbbb-0002", _row(scratch, b))


def _commits(root, n):
    """The newest `n` commits of master as (parents, subject, body)."""
    out = base._git(root, "log", "-%d" % n, "--format=%P%x01%s%x01%b%x02", "master")
    rows = []
    for record in out.split("\x02"):
        if record.strip():
            parents, subject, body = record.strip("\n").split("\x01")
            rows.append((parents.split(), subject, body))
    return rows


def _intruder(root, name):
    """Another rig writer commits into the base (the review's improvement task, `panel.improvefile`)."""
    (root / "docs" / "TASKS" / "proposed").mkdir(parents=True, exist_ok=True)
    base._write(root / "docs" / "TASKS" / "proposed" / name, "---\nid: x\n---\n")
    base._git(root, "add", "docs/TASKS/proposed/" + name)
    base._git(root, "commit", "-q", "-m", "task: %s proposed by the review" % name)


def test_two_branches_cut_from_one_base_merge_one_after_the_other_as_one_commit_each(tmp_path):
    scratch, module, router, a, b = _setup(tmp_path)
    _wire_both(module, router, scratch, a, b)
    root = scratch["project_root"]

    first = module.git_finish_branch("cid-aaaa-0001", [scratch["project"]], a["branch"], "demo task a")
    second = module.git_finish_branch("cid-bbbb-0002", [scratch["project"]], b["branch"], "demo task b")

    assert [s for _p, s, _d in first] == [mergecode.MERGED], first
    assert [s for _p, s, _d in second] == [mergecode.MERGED], second
    (b_parents, b_subject, b_body), (a_parents, a_subject, a_body) = _commits(root, 2)
    assert len(a_parents) == 1 and len(b_parents) == 1, "each task is one commit with one parent: no merge commit"
    assert (a_subject, b_subject) == ("demo-task-a", "demo-task-b"), "the subject is the task id"
    assert "file: demo-task-b merged, task moved to done/" in b_body and "refs/rig/merged/demo-task-b/cid-bbbb" in b_body
    shown = base._git(root, "show", "--name-status", "--format=", "HEAD")
    assert "b.txt" in shown and "docs/TASKS/done/demo-task-b.md" in shown, "the work and the task file's move are the same commit"
    assert (root / "a.txt").read_text(encoding="utf-8") == "a one\nmore\n" and (root / "b.txt").read_text(encoding="utf-8") == "b one\nmore\n"
    # the room's own commits are kept under the archive ref, the branch itself is gone
    assert base._git(root, "rev-parse", "refs/rig/merged/demo-task-a/cid-aaaa").strip() == a["head"]
    assert base._git(root, "rev-parse", "refs/rig/merged/demo-task-b/cid-bbbb").strip() == b["head"]
    assert not base._git(root, "branch", "--list", a["branch"], b["branch"]).strip()
    assert "_merge-" not in base._git(root, "worktree", "list", "--porcelain")


@pytest.mark.parametrize("when", ["before_the_advance", "at_the_fast_forward"])
def test_a_base_that_moves_under_the_merge_is_built_on_again_not_refused(tmp_path, when):
    """The measured failure: the base moved between the build and the advance. `at_the_fast_forward` is ced26954's exact race (git said
    "Diverging branches can't be fast-forwarded"); `before_the_advance` is caught by the head check before git is asked."""
    scratch, module, router, a, b = _setup(tmp_path)
    _wire_both(module, router, scratch, a, b)
    root = scratch["project_root"]
    real = router.routes["oh_post:/bash/execute_bash_command"]
    marker = "--allow-empty -F" if when == "before_the_advance" else "merge --ff-only"
    moved = []

    def racing(body):
        command = body["command"]
        if marker in command and not moved:
            if when == "at_the_fast_forward":
                _intruder(root, "improve-1.md")
                moved.append(1)
                return real(body)
            got = real(body)
            _intruder(root, "improve-1.md")
            moved.append(1)
            return got
        return real(body)
    router.routes["oh_post:/bash/execute_bash_command"] = racing

    results = module.git_finish_branch("cid-aaaa-0001", [scratch["project"]], a["branch"], "demo task a")

    assert moved, "the race happened"
    assert [s for _p, s, _d in results] == [mergecode.MERGED], results
    (top_parents, top_subject, _body), (_p2, intruder_subject, _b2) = _commits(root, 2)
    assert top_subject == "demo-task-a" and len(top_parents) == 1
    assert intruder_subject.startswith("task: improve-1.md"), "the other writer's commit stays, under the merge"
    assert (root / "docs" / "TASKS" / "proposed" / "improve-1.md").exists() and (root / "a.txt").exists()
    assert "Diverging" not in " ".join(d for _p, _s, d in results)


def test_a_conflict_is_refused_naming_its_files_and_nothing_moves(tmp_path):
    scratch, module, router, a, _b = _setup(tmp_path)
    _wire_both(module, router, scratch, a, _b)
    root = scratch["project_root"]
    base._write(root / "a.txt", "the base wrote a.txt first\n")
    base._git(root, "add", "a.txt")
    base._git(root, "commit", "-q", "-m", "base: a.txt")
    before = base._git(root, "rev-parse", "master").strip()

    results = module.git_finish_branch("cid-aaaa-0001", [scratch["project"]], a["branch"], "demo task a")

    [(_project, state, detail)] = results
    assert state == mergecode.CONFLICT and "a.txt" in detail, results
    assert base._git(root, "rev-parse", "master").strip() == before, "the base did not move"
    assert a["branch"] in base._git(root, "branch", "--list", a["branch"]), "the branch is kept for the reconcile round"
    assert "_merge-" not in base._git(root, "worktree", "list", "--porcelain")
    conflicts = (module.recall_goal("cid-aaaa-0001") or {}).get("conflicts") or {}
    assert conflicts.get(scratch["project"], {}).get("files") == ["a.txt"], "the room's reconcile round names the file"
