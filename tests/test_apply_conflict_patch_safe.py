"""apply_conflict_patch()'s safe integration-worktree build (bridge.py, rig-bridge-2026-09-28).

Task: docs/TASKS/rig-bridge-2026-09-28-apply-conflict-patch-still-refuses-on-any-dirt.md

git_finish_branch()'s own dirty-tree gate was rebuilt in 92c7790 (rig-bridge-writeup-2026-09-28) so
the owner's unrelated uncommitted work never blocks a ready room's merge again - only a file the
merge and the owner's own edit both touch does, and the merge itself is built in a throwaway
integration worktree, never inside the owner's own checkout. `apply_conflict_patch()` is the sibling
path a conflict resolver's proposed patch takes to actually land (the `cfapply` button): it still did
`git checkout "$BASE"` directly in the owner's main checkout and refused outright on ANY line of `git
status --porcelain`, exactly the blanket rule 92c7790 removed from the ordinary merge path.

The fix gives `apply_conflict_patch()` the same design: the patch is applied in a temporary, detached
integration worktree of the bridge's own, never the owner's tree; the target then advances by
`git update-ref` (compare-and-swap) when it is not checked out in the owner's tree, or by
`git merge --ff-only` there when it is; only a file both the patch (or the task-file move that rides
along with it) and the owner's own real, uncommitted work touch still refuses, named.

These tests drive the real `apply_conflict_patch` end to end against real, throwaway git
repositories - never the live project tree. `bridge.py`'s only I/O seam for git is
`oh_post("/bash/execute_bash_command", {...})`, wired here to run the exact command through a real
`bash`, the same technique `test_git_finish_branch_safe_merge.py` already uses for the same reason.

`CANON_ROOT` and `CANVAS_PROJECT_ROOT` are pointed at the *same* directory on purpose: in production
they are two different mount spellings of the identical main checkout (see `rig-architecture`'s "the
project tree" section), never two different directories.
"""
import subprocess
import sys

import conftest


def _p(path):
    """A path as bridge.py must see it: forward-slashed, regardless of the host OS."""
    return str(path).replace("\\", "/")


def _git(root, *args, timeout=30):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=timeout)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _real_bash(body):
    """The stand-in for the real OpenHands `/bash/execute_bash_command` - runs the exact command
    through a real `bash` against the scratch repo below. Output is decoded as UTF-8 explicitly:
    this file's own scripts echo Cyrillic markers (`БАЗА:`, `ТУТ:`, ...) that bash writes as UTF-8 -
    `text=True`'s default (an ANSI codepage on Windows) silently mangles a few of those bytes."""
    got = subprocess.run(conftest.bash_argv(body["command"]), capture_output=True,
                         encoding="utf-8", errors="replace", timeout=body.get("timeout") or 60)
    return {"stdout": got.stdout, "stderr": got.stderr, "exit_code": got.returncode}


def _write(path, text):
    """Write `text` as exact UTF-8 bytes, no translation - `Path.write_text` on Windows silently
    turns every `\\n` into `\\r\\n` at write time, which would defeat the CR-only test below."""
    path.write_bytes(text.encode("utf-8"))


def _init_repo(root):
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    _git(root, "config", "core.autocrlf", "false")
    _write(root / "README.md", "hi\n")
    _write(root / "shared.txt", "shared one\nshared two\nshared three\n")
    _write(root / "owner-notes.txt", "owner's own notes, line one\n")
    _git(root, "add", "README.md", "shared.txt", "owner-notes.txt")
    _git(root, "commit", "-q", "-m", "init")


def _make_patch(root, branch):
    """A real unified diff - the shape a resolver room's own "proposed patch" holds live
    (`entry["patch"]`) - built by making the resolution on a throwaway branch and diffing it
    against master, then discarding the branch: `apply_conflict_patch` never reads that branch
    itself, only the patch text."""
    _git(root, "checkout", "-q", "-b", branch)
    _write(root / "shared.txt", "shared ONE RESOLVED\nshared two\nshared three\n")
    _git(root, "add", "shared.txt")
    _git(root, "commit", "-q", "-m", "resolver: resolve the conflict")
    patch = _git(root, "diff", "master.." + branch)
    _git(root, "checkout", "-q", "master")
    _git(root, "branch", "-D", branch)
    return patch


def _scratch(tmp_path, project="demo-proj", branch_suffix="aaaa1111"):
    projects_root = tmp_path / "projects"
    project_root = projects_root / project
    _init_repo(project_root)
    branch = "task/%s-conflict-fix-%s" % (project, branch_suffix)
    patch = _make_patch(project_root, branch)
    return {
        "projects_root": projects_root,
        "project_root": project_root,
        "project": project,
        "branch": branch,
        "patch": patch,
    }


def _env(scratch):
    # rig-architecture: CANON_ROOT and CANVAS_PROJECT_ROOT are two mount spellings of one directory.
    return {"CANON_ROOT": _p(scratch["projects_root"]), "CANVAS_PROJECT_ROOT": _p(scratch["projects_root"])}


def _wire(module, router, cid, monkeypatch):
    # the gate every merge asks (apply_conflict_patch asks it too): these tests are about the tree, not the gate
    monkeypatch.setattr(sys.modules["rigcore.merge.policy"], "merge_allowed", lambda cid: (True, "green"))
    router.routes["oh_post:/bash/execute_bash_command"] = _real_bash
    router.routes["oh_get:/conversations/%s" % cid] = {"tags": {"task": "fixture-task"}}   # a task room is named by its tag or its record: a merge with neither is refused


def _entry(scratch):
    # An empty key: no "then" heads recorded, so apply_conflict_patch's own freshness checks
    # (branch moved / master moved since the resolver read it) have nothing to compare and pass
    # through - exactly as they do live when a resolver's own key partitions to two empty halves.
    return {"key": "", "patch": scratch["patch"], "state": "proposed"}


def test_non_overlapping_owner_dirt_survives(tmp_path, monkeypatch):
    """The owner's tree has a real, uncommitted edit to a file the patch never touches -
    `owner-notes.txt` - beside the patch's own change to `shared.txt`. The apply must land, and the
    owner's edit must survive byte for byte, not be stashed, reset or committed."""
    scratch = _scratch(tmp_path)
    cid = "cfapply-nonoverlap"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire(module, router, cid, monkeypatch)

    owner_edit = "owner's own notes, LOCALLY EDITED, never committed\n"
    _write(scratch["project_root"] / "owner-notes.txt", owner_edit)

    ok, detail, master_commit = module.apply_conflict_patch(
        cid, scratch["project"], scratch["branch"], _entry(scratch), "resolve the conflict")

    assert ok, detail
    assert master_commit
    # master really moved and carries the patch's own change
    assert "shared ONE RESOLVED" in (scratch["project_root"] / "shared.txt").read_text(encoding="utf-8")
    # the owner's own edit is untouched, byte for byte, and still shows as uncommitted
    assert (scratch["project_root"] / "owner-notes.txt").read_text(encoding="utf-8") == owner_edit
    status = _git(scratch["project_root"], "status", "--porcelain")
    assert "owner-notes.txt" in status
    # no scratch integration worktree left registered
    listing = _git(scratch["project_root"], "worktree", "list", "--porcelain")
    assert "_cfapply-" not in listing


def test_overlapping_owner_dirt_refuses_named(tmp_path, monkeypatch):
    """The owner's tree has a real, uncommitted edit to `shared.txt` itself - the same file the
    patch changes. The apply must refuse, name the file, and leave everything exactly as it was:
    master unchanged, the owner's edit untouched."""
    scratch = _scratch(tmp_path)
    cid = "cfapply-overlap"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire(module, router, cid, monkeypatch)

    master_before = _git(scratch["project_root"], "rev-parse", "master").strip()
    owner_edit = "shared one BUT THE OWNER CHANGED THIS TOO\nshared two\nshared three\n"
    _write(scratch["project_root"] / "shared.txt", owner_edit)

    ok, detail, master_commit = module.apply_conflict_patch(
        cid, scratch["project"], scratch["branch"], _entry(scratch), "resolve the conflict")

    assert not ok
    assert master_commit is None
    assert "shared.txt" in detail
    assert "автора не встановлено" in detail and "ти змінив" not in detail
    # nothing moved: master is exactly where it was
    assert _git(scratch["project_root"], "rev-parse", "master").strip() == master_before
    # the owner's edit is exactly what it was - never stashed, reset or committed
    assert (scratch["project_root"] / "shared.txt").read_text(encoding="utf-8") == owner_edit
    # no scratch integration worktree left registered either
    listing = _git(scratch["project_root"], "worktree", "list", "--porcelain")
    assert "_cfapply-" not in listing


def test_cr_only_dirty_tree_still_applies(tmp_path, monkeypatch):
    """The owner's tree is dirty only because MEGA/Windows rewrote `shared.txt` to CRLF (same
    content, no real edit) - the very file the patch also changes. The apply must still land: the
    CR-only drift is restored first, never mistaken for a real overlap."""
    scratch = _scratch(tmp_path)
    cid = "cfapply-crlf"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire(module, router, cid, monkeypatch)

    original = (scratch["project_root"] / "shared.txt").read_bytes()
    (scratch["project_root"] / "shared.txt").write_bytes(original.replace(b"\n", b"\r\n"))
    dirty = _git(scratch["project_root"], "status", "--porcelain")
    assert "shared.txt" in dirty, "the CRLF rewrite must actually show up as dirty for this test to mean anything"

    ok, detail, master_commit = module.apply_conflict_patch(
        cid, scratch["project"], scratch["branch"], _entry(scratch), "resolve the conflict")

    assert ok, detail
    assert master_commit
    assert "shared ONE RESOLVED" in (scratch["project_root"] / "shared.txt").read_text(encoding="utf-8")
    listing = _git(scratch["project_root"], "worktree", "list", "--porcelain")
    assert "_cfapply-" not in listing
