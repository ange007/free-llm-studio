"""git_finish_branch()'s ff-only path leaves debris behind a failed merge (bridge.py,
rig-bridge-2026-09-28-a-failed-fast-forward-leaves-half-a-merge-in-the-owners-tree).

Measured 2026-09-28 on foundation-dx-12 (room 3fb8ede1): three merge refusals in a row before the
branch finally landed as 9e1d475.
  (1) refused on `docs/TASKS/done/foundation-dx-12-new-project-start.md`: an untracked copy of the
      task file, from an earlier attempt, sat exactly at the path the move-to-done commit writes -
      byte-for-byte identical to what that commit would put there.
  (2) `ff-only` failed with `unable to create file docs/NEW_PROJECT.md: Permission denied` - 15
      directories of @foundation were 0755, root-owned, while 109 writes over NFS as a mapped uid.
  (3) refused on 13 files under `template-project/` that the *failed* attempt in (2) had already
      written before hitting the permission error, every one byte-for-byte the branch's own blob.

Three independent fixes, three acceptance items:
  1. a writability pre-check before `git merge --ff-only` ever runs - a directory this uid cannot
     write into is refused by name, and nothing is touched;
  2. an untracked file whose content already equals the incoming blob is not overlap - it is moved to
     a salvage directory and the merge proceeds;
  3. after a failed ff-only, files it had already written that are untracked and identical to what it
     was trying to write are removed, so the next attempt sees the tree as before.

Same technique as `test_git_finish_branch_safe_merge.py`: real throwaway git repositories, `oh_post`
wired to a real `bash`, never a stub - a stub would not exercise the real risk (a real permission
refusal, a real partial write).
"""
import os
import stat
import subprocess
import sys

import pytest

import conftest
import rigcore.common.mergecode as mergecode


def _p(path):
    return str(path).replace("\\", "/")


def _git(root, *args, timeout=30):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=timeout)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _real_bash(body):
    got = subprocess.run(conftest.bash_argv(body["command"]), capture_output=True,
                         encoding="utf-8", errors="replace", timeout=body.get("timeout") or 60)
    return {"stdout": got.stdout, "stderr": got.stderr, "exit_code": got.returncode}


def _write(path, text):
    path.write_bytes(text.encode("utf-8"))


def _init_repo(root):
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    _git(root, "config", "core.autocrlf", "false")
    _write(root / "README.md", "hi\n")
    _write(root / "shared.txt", "shared one\nshared two\nshared three\n")
    _git(root, "add", "README.md", "shared.txt")
    _git(root, "commit", "-q", "-m", "init")


def _scratch(tmp_path, project="demo-proj", branch_suffix="bbbb2222"):
    projects_root = tmp_path / "projects"
    project_root = projects_root / project
    _init_repo(project_root)
    branch = "task/%s-fix-thing-%s" % (project, branch_suffix)

    room_root = tmp_path / "room-worktree"
    room_path = room_root / project
    _git(project_root, "worktree", "add", "-b", branch, str(room_path), "master")

    return {
        "projects_root": projects_root,
        "project_root": project_root,
        "project": project,
        "branch": branch,
        "room_root": room_root,
        "room_path": room_path,
    }


def _env(scratch):
    return {"CANON_ROOT": _p(scratch["projects_root"]), "CANVAS_PROJECT_ROOT": _p(scratch["projects_root"])}


def _wire(module, router, scratch, cid, tags=None):
    router.routes["oh_post:/bash/execute_bash_command"] = _real_bash
    router.routes["oh_get:/conversations/%s" % cid] = {"tags": tags or {}}
    module.merge_allowed = lambda cid: (True, "green (test-forced)")
    module.start_conversation = (
        lambda text, title=None, projects=None, tools_profile=None, tier=None, force=False,
               needs_claim=True, parent=None, work_dir=None, extra_tools=None, no_topic=False,
               inherit_from=None, **kw: {"id": "resolver-conv-1"})


def _base_row(scratch):
    return {"branch": scratch["branch"], "projects": [scratch["project"]],
            "review_ok": True, "review_rounds": 1, "test_green": True, "test_head": None,
            "test_scope": "повний", "worktree": _p(scratch["room_root"])}


# ---------------------------------------------------------------------------
# Acceptance 2: an untracked file identical to the incoming blob is salvaged, not refused.
# ---------------------------------------------------------------------------

def test_untracked_task_file_identical_to_the_incoming_blob_is_salvaged_and_the_merge_lands(tmp_path):
    """Reproduces foundation-dx-12's first refusal: the task's own move-to-done commit writes
    `docs/TASKS/<slug>.md` to `docs/TASKS/done/<slug>.md` inside the integration worktree - and the
    owner's real tree already has an untracked copy sitting at exactly that path, byte-for-byte the
    same content (left over from an earlier, incomplete attempt). The merge must still land, and that
    untracked file must be moved into a salvage directory, not left blocking the ff-only forever."""
    scratch = _scratch(tmp_path)
    cid = "salvage-identical-untracked"
    slug = "demo-task-1"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire(module, router, scratch, cid, tags={"task": slug, "project": scratch["project"]})
    module.save_goal(cid, _base_row(scratch))

    task_body = "# demo task\n\nsome task text\n"
    (scratch["room_path"] / "docs" / "TASKS").mkdir(parents=True, exist_ok=True)
    _write(scratch["room_path"] / "docs" / "TASKS" / (slug + ".md"), task_body)
    _write(scratch["room_path"] / "shared.txt", "shared ONE CHANGED\nshared two\nshared three\n")
    _git(scratch["room_path"], "add", "docs/TASKS/%s.md" % slug, "shared.txt")
    _git(scratch["room_path"], "commit", "-q", "-m", "room work: ready to merge, adds its own task file")

    # the owner's tree already has an untracked copy sitting exactly where the move-to-done commit
    # will write - same content, never committed (an earlier attempt's leftover).
    done_dir = scratch["project_root"] / "docs" / "TASKS" / "done"
    done_dir.mkdir(parents=True, exist_ok=True)
    _write(done_dir / (slug + ".md"), task_body)

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.MERGED)], results
    assert "shared ONE CHANGED" in (scratch["project_root"] / "shared.txt").read_text(encoding="utf-8")
    # the task file really landed at done/, committed - carrying its own Outcome section now
    # (rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done), on top of the room's
    # original content, not in place of it.
    done_text = (done_dir / (slug + ".md")).read_text(encoding="utf-8")
    assert done_text.startswith(task_body)
    assert "## Outcome (rig," in done_text
    status = _git(scratch["project_root"], "status", "--porcelain")
    assert ("docs/TASKS/done/%s.md" % slug) not in status, "the done/ file must be tracked, not still untracked"
    # the pre-existing untracked leftover was salvaged, not deleted outright
    salvage_root = scratch["project_root"] / ".merge-salvage"
    assert salvage_root.is_dir(), "expected a salvage directory to exist"
    salvaged = list(salvage_root.rglob("*.md"))
    assert salvaged, "expected the leftover task file to be salvaged somewhere under .merge-salvage/"
    assert any(f.read_text(encoding="utf-8") == task_body for f in salvaged)


# ---------------------------------------------------------------------------
# Acceptance 1: a directory this uid cannot write into refuses before anything is touched.
# ---------------------------------------------------------------------------

def _is_root():
    return hasattr(os, "geteuid") and os.geteuid() == 0


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX write-permission enforcement only, not NTFS")
@pytest.mark.skipif(_is_root(), reason="root bypasses directory permission bits entirely")
def test_directory_without_write_permission_refuses_before_touching_the_tree(tmp_path):
    """The branch's own change lands a new file inside a directory of the owner's tree that this uid
    cannot write into (root-owned 0755, the @foundation symptom). The merge must refuse, name the
    directory, and touch nothing at all: master must not move, the branch and its worktree survive,
    and the tree gains no partially-written file."""
    scratch = _scratch(tmp_path)
    cid = "unwritable-dir-refuses"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire(module, router, scratch, cid)
    module.save_goal(cid, _base_row(scratch))

    locked_dir = scratch["project_root"] / "locked"
    locked_dir.mkdir(parents=True, exist_ok=True)
    _write(locked_dir / ".keep", "keep\n")
    _git(scratch["project_root"], "add", "locked/.keep")
    _git(scratch["project_root"], "commit", "-q", "-m", "add locked/ (already tracked, dir exists)")
    master_before = _git(scratch["project_root"], "rev-parse", "master").strip()

    (scratch["room_path"] / "locked").mkdir(parents=True, exist_ok=True)
    _write(scratch["room_path"] / "locked" / "new-file.txt", "new content\n")
    _git(scratch["room_path"], "add", "locked/new-file.txt")
    _git(scratch["room_path"], "commit", "-q", "-m", "room work: adds a file under locked/")

    os.chmod(locked_dir, stat.S_IRUSR | stat.S_IXUSR)  # r-x------: no write, even for the owner
    try:
        results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")
    finally:
        os.chmod(locked_dir, stat.S_IRWXU)  # restore so tmp_path cleanup can remove it

    assert len(results) == 1
    project, state, detail = results[0]
    assert state == mergecode.NOT_MERGED, results
    assert "locked" in detail, detail
    assert _git(scratch["project_root"], "rev-parse", "master").strip() == master_before
    assert not (locked_dir / "new-file.txt").exists()
    assert scratch["branch"] in _git(scratch["project_root"], "branch", "--list", "task/*")
    assert _p(scratch["room_path"]) in _git(scratch["project_root"], "worktree", "list", "--porcelain")
    listing = _git(scratch["project_root"], "worktree", "list", "--porcelain")
    assert "_merge-" not in listing


def test_target_dirs_for_paths_is_pure_and_platform_independent(tmp_path):
    """`_target_dirs_for_paths` (the acceptance-1 helper) needs no shell and no git - a plain set of
    dirnames, forward-slashed, "" meaning the repo root itself. Runs on every platform."""
    module, _router = conftest.load_bridge(tmp_path, env={})
    assert module._target_dirs_for_paths(
        ["docs/TASKS/done/x.md", "docs/TASKS/done/y.md", "README.md", "a/b/c.txt"]
    ) == {"docs/TASKS/done", "", "a/b"}
    assert module._target_dirs_for_paths([]) == set()


# ---------------------------------------------------------------------------
# Acceptance 3: a failed ff-only cleans up whatever it had already written.
# ---------------------------------------------------------------------------

def test_cleanup_failed_ff_removes_only_untracked_files_identical_to_the_incoming_commit(tmp_path):
    """Direct test of `_cleanup_failed_ff` (used after a real ff-only failure, rig-bridge-2026-09-28
    acceptance 3): given a commit that introduces `template-project/a.txt` and
    `template-project/b.txt`, a tree where `a.txt` was already written untracked (byte-identical - a
    partial ff-only's own leftover) and `b.txt` was never written at all, and a real, unrelated
    untracked file the owner actually created with different content at one of the same paths this
    call is asked about - only the genuinely-identical, actually-present file is removed."""
    scratch = _scratch(tmp_path)
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    router.routes["oh_post:/bash/execute_bash_command"] = _real_bash

    root = scratch["project_root"]
    tp = root / "template-project"
    tp.mkdir(parents=True, exist_ok=True)
    _write(tp / "a.txt", "content a\n")
    _write(tp / "b.txt", "content b\n")
    _git(root, "add", "template-project/a.txt", "template-project/b.txt")
    _git(root, "commit", "-q", "-m", "commit introducing template-project files")
    commit_sha = _git(root, "rev-parse", "HEAD").strip()
    # revert to before that commit, then recreate exactly what a partial ff-only would have left:
    # `a.txt` written (untracked, identical), `b.txt` never written, HEAD not moved.
    _git(root, "reset", "-q", "--hard", "HEAD~1")
    tp.mkdir(parents=True, exist_ok=True)
    _write(tp / "a.txt", "content a\n")  # identical to the commit's own copy, untracked
    _write(tp / "c.txt", "the owner's own real file, different content, never asked about\n")
    _git(root, "add", "template-project/c.txt")

    removed = module._cleanup_failed_ff(_p(root), commit_sha,
                                        ["template-project/a.txt", "template-project/b.txt"])

    assert removed == ["template-project/a.txt"]
    assert not (tp / "a.txt").exists()
    assert not (tp / "b.txt").exists()  # was never there; nothing to remove, nothing to error on
    assert (tp / "c.txt").exists(), "a real, untouched file must survive - it was never in the list asked about"


# ---------------------------------------------------------------------------
# review-server's move_task_file_committed() - the same three acceptance items, ported.
# ---------------------------------------------------------------------------

def _init_project(projects_root, project="demo-proj"):
    root = projects_root / project
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    # rig-apphost-2026-09-27's own lesson, needed again here: with the Windows/global git default of
    # `core.autocrlf=true`, `write_text`'s CRLF and `git add`'s LF-normalised blob are two different
    # byte strings for the *same* content - and this file's own salvage tests compare git blobs
    # against on-disk bytes exactly, so a mismatch here would fail for a reason that has nothing to
    # do with the code under test. `_write` below never lets Python translate a newline at all.
    _git(root, "config", "core.autocrlf", "false")
    _write(root / "README.md", "hi\n")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "init")
    (root / "docs" / "TASKS").mkdir(parents=True, exist_ok=True)
    return root


def _write_and_commit_task(root, task_id):
    path = root / "docs" / "TASKS" / (task_id + ".md")
    _write(path,
          "---\nid: %s\nproject: demo-proj\nsource: owner\nseverity: minor\n"
          "acceptance: \"it works\"\ngenerated_by: test\nproposed_on: 2026-09-27\n---\n\n# %s\n"
          % (task_id, task_id))
    _git(root, "add", "docs/TASKS/%s.md" % task_id)
    _git(root, "commit", "-q", "-m", "task: %s" % task_id)
    return path


def test_move_task_file_committed_salvages_an_identical_untracked_leftover(review_server, tmp_path):
    """Reproduces foundation-dx-12's first refusal, at review-server's own move path: an untracked
    copy of the task file - byte-for-byte what the move would write - already sits at
    `docs/TASKS/done/<task>.md` (an earlier, incomplete attempt's leftover). The move must still land
    as a commit, and that leftover must be moved into a salvage directory, not left blocking it."""
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_and_commit_task(root, "demo-a")
    source_bytes = (root / "docs" / "TASKS" / "demo-a.md").read_bytes()
    source_body = source_bytes.decode("utf-8")
    (root / "docs" / "TASKS" / "done").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "TASKS" / "done" / "demo-a.md").write_bytes(source_bytes)

    done_rel, why = rs.move_task_file_committed(
        "demo-proj", "demo-a", "file: demo-a merged, task moved to done/")

    assert done_rel == "docs/TASKS/done/demo-a.md", why
    assert why == ""
    assert not (root / "docs" / "TASKS" / "demo-a.md").exists()
    assert (root / "docs" / "TASKS" / "done" / "demo-a.md").read_text(encoding="utf-8") == source_body
    # the tree is clean except for the salvage directory itself - an untracked leftover moved aside,
    # not committed on the owner's behalf and not silently discarded either.
    status = [ln for ln in _git(root, "status", "--porcelain").splitlines() if ".merge-salvage" not in ln]
    assert status == [], "expected a clean tree apart from the salvage dir, got: %r" % status
    salvage = list((root / ".merge-salvage").rglob("*.md"))
    assert salvage, "expected the leftover to be salvaged, not silently overwritten or lost"
    assert any(f.read_text(encoding="utf-8") == source_body for f in salvage)


def test_move_task_file_committed_still_refuses_a_real_different_untracked_file(review_server, tmp_path):
    """Guard against over-salvaging: an untracked file at the destination whose content genuinely
    differs (the owner's own real draft) must still refuse, named, exactly as before - this is
    `test_move_refuses_named_when_an_owner_edit_would_be_overwritten`'s own case, unaffected by the
    new identical-content salvage path."""
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_and_commit_task(root, "demo-a")
    (root / "docs" / "TASKS" / "done").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "TASKS" / "done" / "demo-a.md").write_text(
        "owner's own untracked draft, never committed\n", encoding="utf-8")

    done_rel, why = rs.move_task_file_committed(
        "demo-proj", "demo-a", "file: demo-a merged, task moved to done/")

    assert done_rel == ""
    assert why
    assert (root / "docs" / "TASKS" / "demo-a.md").exists()
    assert (root / "docs" / "TASKS" / "done" / "demo-a.md").read_text(encoding="utf-8") == (
        "owner's own untracked draft, never committed\n")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX write-permission enforcement only, not NTFS")
@pytest.mark.skipif(_is_root(), reason="root bypasses directory permission bits entirely")
def test_move_task_file_committed_refuses_an_unwritable_done_directory_before_touching_anything(
        review_server, tmp_path):
    """The @foundation symptom, at review-server's own move path: `docs/TASKS/done/` already exists
    but this uid cannot write into it (0755, root-owned, an NFS-mapped uid on the other side). The
    move must refuse, name the directory, and touch nothing - no scratch worktree left registered, no
    partial write, HEAD unmoved."""
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_and_commit_task(root, "demo-a")
    done_dir = root / "docs" / "TASKS" / "done"
    done_dir.mkdir(parents=True, exist_ok=True)
    before_head = _git(root, "rev-parse", "HEAD").strip()

    os.chmod(done_dir, stat.S_IRUSR | stat.S_IXUSR)
    try:
        done_rel, why = rs.move_task_file_committed(
            "demo-proj", "demo-a", "file: demo-a merged, task moved to done/")
    finally:
        os.chmod(done_dir, stat.S_IRWXU)

    assert done_rel == ""
    assert "done" in why, why
    assert (root / "docs" / "TASKS" / "demo-a.md").exists()
    assert _git(root, "rev-parse", "HEAD").strip() == before_head
    listing = _git(root, "worktree", "list", "--porcelain")
    assert "_taskclose-" not in listing
