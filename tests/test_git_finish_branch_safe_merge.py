"""git_finish_branch()'s safe-ff merge (bridge.py, rig-bridge-writeup-2026-09-28).

Measured 2026-09-28: merges of ready rooms were refused - "основна тека vicus має незакомічені
зміни: M .gitignore, ..." - on the owner's own uncommitted work, real content the branch never
touched at all (vicus-web-50, foundation-dx-12). The old path built the merge *inside* the owner's
own main checkout (`git checkout "$BASE"` there, `git merge --squash` there), so ANY uncommitted edit
in that tree blocked every merge, and a conflict there meant `git reset --hard` over whatever was
sitting in it.

The fix: build the merge in a throwaway, detached integration worktree of the bridge's own, under a
rig-owned path - the owner's tree is never switched, reset or stashed to get there. Only a real
overlap - a file both the branch and the owner's own uncommitted edit touch - still refuses, and it
refuses named, with nothing touched: not the branch, not the integration commit, not the owner's tree.

These tests drive the real `git_finish_branch` end to end against real, throwaway git repositories -
never the live project tree. `bridge.py`'s only I/O seam for git is
`oh_post("/bash/execute_bash_command", {...})`, wired here to run the exact command through a real
`bash`, the same technique `test_ceiling_handover_keeps_one_branch.py` and `test_hygiene.py` already
use for the same reason: a stub would not exercise the real risk (a real git refusal, a real conflict).

`CANON_ROOT` and `CANVAS_PROJECT_ROOT` are pointed at the *same* directory on purpose: in production
they are two different mount spellings of the identical main checkout (see `rig-architecture`'s "the
project tree" section) - never two different directories - so a single real repository plays both
roles here, exactly as it does live.
"""
import subprocess

import conftest
import rigcore.common.mergecode as mergecode


def _p(path):
    """A path as bridge.py must see it: forward-slashed, regardless of the host OS."""
    return str(path).replace("\\", "/")


def _git(root, *args, timeout=30):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=timeout)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _git_allow_fail(root, *args, timeout=30):
    return subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                          capture_output=True, text=True, timeout=timeout)


def _real_bash(body):
    """The stand-in for the real OpenHands `/bash/execute_bash_command` - runs the exact command
    through a real `bash` against the scratch repo below. Same technique as
    `test_ceiling_handover_keeps_one_branch.py`'s own `_real_bash`, except output is decoded as
    UTF-8 explicitly: this file's own scripts echo Cyrillic markers (`БАЗА:`, `КОНФЛІКТИ:`, ...) that
    bash writes as UTF-8 - `text=True`'s default (`locale.getpreferredencoding()`, an ANSI codepage
    on Windows) silently mangles a few of those bytes, so a marker bridge.py looks for with a plain
    `str.startswith(...)` stops matching for reasons that have nothing to do with the code under test."""
    got = subprocess.run(conftest.bash_argv(body["command"]), capture_output=True,
                         encoding="utf-8", errors="replace", timeout=body.get("timeout") or 60)
    return {"stdout": got.stdout, "stderr": got.stderr, "exit_code": got.returncode}


def _write(path, text):
    """Write `text` as exact UTF-8 bytes, no translation - `Path.write_text` on Windows silently
    turns every `\\n` in the string into `\\r\\n` at write time (its `newline=None` default), which
    would make every repo file CRLF from the moment it is first committed, defeating the whole point
    of the CR-only test below (there would be no LF content left to call "CR-only drift" against)."""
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


def _scratch(tmp_path, project="demo-proj", branch_suffix="aaaa1111"):
    """A real project repo standing on master (playing both `CANON_ROOT` and `CANVAS_PROJECT_ROOT` -
    the same physical checkout, two mount spellings, as it really is live) and a separate room
    worktree already standing on the task's own branch with one real, ready-to-merge commit on it."""
    projects_root = tmp_path / "projects"
    project_root = projects_root / project
    _init_repo(project_root)
    branch = "task/%s-fix-thing-%s" % (project, branch_suffix)

    room_root = tmp_path / "room-worktree"
    room_path = room_root / project
    _git(project_root, "worktree", "add", "-b", branch, str(room_path), "master")
    _write(room_path / "shared.txt", "shared ONE CHANGED\nshared two\nshared three\n")
    _git(room_path, "add", "shared.txt")
    _git(room_path, "commit", "-q", "-m", "room work: change shared.txt, ready to merge")

    return {
        "projects_root": projects_root,
        "project_root": project_root,
        "project": project,
        "branch": branch,
        "room_root": room_root,
        "room_path": room_path,
    }


def _env(scratch):
    # rig-architecture: CANON_ROOT and CANVAS_PROJECT_ROOT are two mount spellings of one directory.
    return {"CANON_ROOT": _p(scratch["projects_root"]), "CANVAS_PROJECT_ROOT": _p(scratch["projects_root"])}


def _wire(module, router, scratch, cid):
    router.routes["oh_post:/bash/execute_bash_command"] = _real_bash
    router.routes["oh_get:/conversations/%s" % cid] = {"tags": {"task": "fixture-task"}}   # a task room is named by its tag or its record: a merge with neither is refused
    module.merge_allowed = lambda cid: (True, "green (test-forced)")
    module.start_conversation = (
        lambda text, title=None, projects=None, tools_profile=None, tier=None, force=False,
               needs_claim=True, parent=None, work_dir=None, extra_tools=None, no_topic=False,
               inherit_from=None, **kw: {"id": "resolver-conv-1"})


def _base_row(scratch):
    return {"branch": scratch["branch"], "projects": [scratch["project"]],
            "review_ok": True, "review_rounds": 1, "test_green": True, "test_head": None,
            "test_scope": "повний", "worktree": _p(scratch["room_root"])}


def test_non_overlapping_local_edit_survives_and_the_merge_lands(tmp_path):
    """The owner's tree has a real, uncommitted edit to a file the branch never touches -
    `owner-notes.txt` - beside the branch's own change to `shared.txt`. The merge must land, and the
    owner's edit must survive byte for byte, not be stashed, reset or committed."""
    scratch = _scratch(tmp_path)
    cid = "safe-merge-nonoverlap"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire(module, router, scratch, cid)
    module.save_goal(cid, _base_row(scratch))

    owner_edit = "owner's own notes, LOCALLY EDITED, never committed\n"
    _write(scratch["project_root"] / "owner-notes.txt", owner_edit)

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.MERGED)], results
    # master really moved and carries the branch's own change
    assert "shared ONE CHANGED" in (scratch["project_root"] / "shared.txt").read_text(encoding="utf-8")
    # the owner's own edit is untouched, byte for byte, and still shows as uncommitted
    assert (scratch["project_root"] / "owner-notes.txt").read_text(encoding="utf-8") == owner_edit
    status = _git(scratch["project_root"], "status", "--porcelain")
    assert "owner-notes.txt" in status
    # the room's branch is gone, its worktree released
    assert scratch["branch"] not in _git(scratch["project_root"], "branch", "--list", "task/*")
    assert _p(scratch["room_path"]) not in _git(scratch["project_root"], "worktree", "list", "--porcelain")
    # no scratch integration worktree left registered
    listing = _git(scratch["project_root"], "worktree", "list", "--porcelain")
    assert "_merge-" not in listing


def test_overlapping_local_edit_refuses_named_and_touches_nothing(tmp_path):
    """The owner's tree has a real, uncommitted edit to `shared.txt` itself - the same file the
    branch changes. The merge must refuse, name the file, and leave everything exactly as it was:
    master unchanged, the branch and its worktree untouched, the owner's edit untouched."""
    scratch = _scratch(tmp_path)
    cid = "safe-merge-overlap"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire(module, router, scratch, cid)
    module.save_goal(cid, _base_row(scratch))

    master_before = _git(scratch["project_root"], "rev-parse", "master").strip()
    owner_edit = "shared one BUT THE OWNER CHANGED THIS TOO\nshared two\nshared three\n"
    _write(scratch["project_root"] / "shared.txt", owner_edit)

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert len(results) == 1
    project, state, detail = results[0]
    assert state == mergecode.OVERLAP, results
    assert "shared.txt" in detail
    assert "автора не встановлено" in detail and "ти змінив" not in detail   # unknown is never worded as "you"
    # nothing moved: master is exactly where it was
    assert _git(scratch["project_root"], "rev-parse", "master").strip() == master_before
    # the owner's edit is exactly what it was - never stashed, reset or committed
    assert (scratch["project_root"] / "shared.txt").read_text(encoding="utf-8") == owner_edit
    # the room's branch and its worktree are exactly as they were
    assert scratch["branch"] in _git(scratch["project_root"], "branch", "--list", "task/*")
    assert _p(scratch["room_path"]) in _git(scratch["project_root"], "worktree", "list", "--porcelain")
    assert (scratch["room_path"] / "shared.txt").exists()
    # no scratch integration worktree left registered either
    listing = _git(scratch["project_root"], "worktree", "list", "--porcelain")
    assert "_merge-" not in listing


def test_target_not_checked_out_advances_by_update_ref(tmp_path):
    """The owner stands on a branch of their own, not master, when the merge runs - master is not
    checked out anywhere. The ref must still advance (a plain compare-and-swap), and the owner's own
    checkout - on its own branch - must never be switched or touched."""
    scratch = _scratch(tmp_path)
    cid = "safe-merge-not-checked-out"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire(module, router, scratch, cid)
    module.save_goal(cid, _base_row(scratch))

    # `base_branch_cmd`'s own rule (rig-canvas-24/"a-room-is-cut-from-the-working-branch"): with no
    # override, the base is *whatever the main tree has checked out* - so switching the owner's tree
    # away from master would silently redefine the merge's own target to be "owner-wip" itself, not
    # test "master is not checked out". `.freellm/branch` is the per-project override that pins the
    # target explicitly, exactly the way a real project with this shape would.
    freellm_dir = scratch["project_root"] / ".freellm"
    freellm_dir.mkdir(parents=True, exist_ok=True)
    _write(freellm_dir / "branch", "master\n")
    _git(scratch["project_root"], "checkout", "-q", "-b", "owner-wip")
    _write(scratch["project_root"] / "owner-notes.txt", "owner's wip note\n")
    _git(scratch["project_root"], "add", "owner-notes.txt")
    _git(scratch["project_root"], "commit", "-q", "-m", "owner's own wip commit")
    owner_head_before = _git(scratch["project_root"], "rev-parse", "HEAD").strip()

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.MERGED)], results
    # master (not checked out anywhere) really advanced
    assert "shared ONE CHANGED" in _git(scratch["project_root"], "show", "master:shared.txt")
    # the owner's own checkout was never switched or touched: still on its own branch, same head
    assert _git(scratch["project_root"], "branch", "--show-current").strip() == "owner-wip"
    assert _git(scratch["project_root"], "rev-parse", "HEAD").strip() == owner_head_before
    assert "shared ONE CHANGED" not in (scratch["project_root"] / "shared.txt").read_text(encoding="utf-8")


def test_conflict_inside_the_integration_worktree_uses_the_resolver_path(tmp_path):
    """Master and the branch changed the very same line independently - a real conflict. It must be
    caught inside the scratch integration worktree (never the owner's tree, which never moves at
    all), and handled the existing way: the branch is left alone and a resolver room is dispatched."""
    scratch = _scratch(tmp_path)
    cid = "safe-merge-conflict"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire(module, router, scratch, cid)
    module.save_goal(cid, _base_row(scratch))

    master_before = _git(scratch["project_root"], "rev-parse", "master").strip()
    # a real, independent edit of the SAME line, committed straight to master after the room branch
    # was cut - this is what makes the merge a genuine conflict, not a fast-forward.
    _write(scratch["project_root"] / "shared.txt",
          "shared ONE CHANGED A DIFFERENT WAY BY THE OWNER\nshared two\nshared three\n")
    _git(scratch["project_root"], "add", "shared.txt")
    _git(scratch["project_root"], "commit", "-q", "-m", "owner's own conflicting change on master")
    master_after_owner_commit = _git(scratch["project_root"], "rev-parse", "master").strip()
    assert master_after_owner_commit != master_before

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert len(results) == 1
    project, state, detail = results[0]
    assert state == mergecode.CONFLICT, results
    assert "shared.txt" in detail
    # master is exactly where the owner's own commit left it - the conflicted merge was aborted
    assert _git(scratch["project_root"], "rev-parse", "master").strip() == master_after_owner_commit
    # the room's branch is untouched
    assert scratch["branch"] in _git(scratch["project_root"], "branch", "--list", "task/*")
    # the scratch integration worktree was cleaned up, conflict or not
    listing = _git(scratch["project_root"], "worktree", "list", "--porcelain")
    assert "_merge-" not in listing
    # a resolver conversation record exists, pointed at this conflict
    conflicts = (module.recall_goal(cid) or {}).get("conflicts") or {}
    assert conflicts.get(scratch["project"], {}).get("rcid") == "resolver-conv-1"


def test_cr_only_dirty_tree_still_merges(tmp_path):
    """The owner's tree is dirty only because MEGA/Windows rewrote `shared.txt` to CRLF (same
    content, no real edit) - the very file the branch also changes. The merge must still land: the
    CR-only drift is restored first, never mistaken for a real overlap."""
    scratch = _scratch(tmp_path)
    cid = "safe-merge-crlf"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire(module, router, scratch, cid)
    module.save_goal(cid, _base_row(scratch))

    original = (scratch["project_root"] / "shared.txt").read_bytes()
    (scratch["project_root"] / "shared.txt").write_bytes(original.replace(b"\n", b"\r\n"))
    dirty = _git(scratch["project_root"], "status", "--porcelain")
    assert "shared.txt" in dirty, "the CRLF rewrite must actually show up as dirty for this test to mean anything"

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.MERGED)], results
    assert "shared ONE CHANGED" in (scratch["project_root"] / "shared.txt").read_text(encoding="utf-8")
    assert scratch["branch"] not in _git(scratch["project_root"], "branch", "--list", "task/*")
