"""close_task_on_verdict() and close_task_by_hand() (review-server) move a task file into `done/` as
a real commit through a scratch integration worktree, never a bare filesystem rename on the owner's
own live tree (rig-panel-2026-09-28-a-merged-tasks-file-is-moved-to-done-without-a-commit).

Task: docs/TASKS/rig-panel-2026-09-28-a-merged-tasks-file-is-moved-to-done-without-a-commit.md

Measured 2026-09-28: `components/pie-js`'s main checkout had `D docs/TASKS/pie-js-19-....md` and
`?? docs/TASKS/done/pie-js-19-....md`, both uncommitted, after pie-js-19 merged - the same shape hit
kontrl (repo-35, ts-16f) and JQueryFormStyler (jqfsm-01). That uncommitted move then blocked the
*next* merge into the same project: "злиття торкається файлів, які ти змінив і не закомітив". Both
`close_task_on_verdict()` (the bridge's own merge signal) and `close_task_by_hand()` (the owner's
"closed as done" button, `/api/dash/task-hold`) used to do a plain `os.replace()`.

The fix ports `git_finish_branch()`'s own design (a scratch, detached integration worktree cut from
the project's current HEAD, advanced back with `git merge --ff-only`) into `review-server`, via a
shared `move_task_file_committed()` - review-server runs on the host directly, not through the canvas
sandbox, so it drives git with plain `subprocess` instead of `oh_post`. A move that cannot land as a
commit (the source was never committed, or a real edit of the owner's would be overwritten) must never
touch the file at all.
"""
import subprocess

import conftest


def _git(root, *args, timeout=30):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=timeout)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _git_allow_fail(root, *args, timeout=30):
    return subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                          capture_output=True, text=True, timeout=timeout)


def _init_project(projects_root, project="demo-proj"):
    root = projects_root / project
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "README.md").write_text("hi\n", encoding="utf-8")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "init")
    (root / "docs" / "TASKS").mkdir(parents=True, exist_ok=True)
    return root


def _write_and_commit_task(root, task_id, acceptance="it works"):
    """A task file, written and *committed* - the realistic shape (`add_task_write()` already commits
    every task file the moment it is filed), and the shape `move_task_file_committed()`'s own scratch
    worktree needs: it is cut from HEAD, so an uncommitted file there simply does not exist to move."""
    path = root / "docs" / "TASKS" / (task_id + ".md")
    path.write_text(
        "---\nid: %s\nproject: demo-proj\nsource: owner\nseverity: minor\n"
        "acceptance: \"%s\"\ngenerated_by: test\nproposed_on: 2026-09-27\n---\n\n# %s\n"
        % (task_id, acceptance, task_id), encoding="utf-8")
    _git(root, "add", "docs/TASKS/%s.md" % task_id)
    _git(root, "commit", "-q", "-m", "task: %s" % task_id)
    return path


# --------------------------------------------------------------------------------------------------
# move_task_file_committed() directly
# --------------------------------------------------------------------------------------------------

def test_move_lands_as_a_real_commit_not_a_bare_rename(review_server, tmp_path):
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_and_commit_task(root, "demo-a")
    before_head = _git(root, "rev-parse", "HEAD").strip()

    done_rel, why = rs.move_task_file_committed(
        "demo-proj", "demo-a", "file: demo-a merged, task moved to done/",
        name="agent", email="agent@local")

    assert done_rel == "docs/TASKS/done/demo-a.md", why
    assert why == ""
    assert not (root / "docs" / "TASKS" / "demo-a.md").exists()
    assert (root / "docs" / "TASKS" / "done" / "demo-a.md").exists()
    # the move is a commit, not filesystem dirt - the owner's tree is clean, and HEAD moved
    status = _git(root, "status", "--porcelain")
    assert status.strip() == "", "expected a clean tree, got: %r" % status
    after_head = _git(root, "rev-parse", "HEAD").strip()
    assert after_head != before_head
    subject = _git(root, "log", "-1", "--format=%s").strip()
    assert subject == "file: demo-a merged, task moved to done/"
    # no scratch integration worktree left registered
    listing = _git(root, "worktree", "list", "--porcelain")
    assert "_taskclose-" not in listing


def test_move_refuses_and_touches_nothing_when_the_source_was_never_committed(review_server, tmp_path):
    """The old `os.replace()` did not care whether the file was tracked at all. The new path must: a
    scratch worktree is cut from HEAD, so an uncommitted task file is not there to `git mv` - and the
    file must be left exactly where it was, never partially moved."""
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    path = root / "docs" / "TASKS" / "demo-a.md"
    path.write_text("---\nseverity: minor\nacceptance: \"it works\"\n---\n\n# demo-a\n", encoding="utf-8")
    # deliberately never `git add`/`git commit`ed
    before_head = _git(root, "rev-parse", "HEAD").strip()

    done_rel, why = rs.move_task_file_committed(
        "demo-proj", "demo-a", "file: demo-a merged, task moved to done/")

    assert done_rel == "", why
    assert why, "expected a reason when the move refuses"
    assert path.exists(), "the file must stay exactly where it was"
    assert not (root / "docs" / "TASKS" / "done" / "demo-a.md").exists()
    assert _git(root, "rev-parse", "HEAD").strip() == before_head
    listing = _git(root, "worktree", "list", "--porcelain")
    assert "_taskclose-" not in listing


def test_move_refuses_named_when_an_owner_edit_would_be_overwritten(review_server, tmp_path):
    """The owner already has a real, uncommitted file sitting at the `done/` destination - advancing
    would overwrite it, so `git merge --ff-only` itself must refuse, and the source file must stay
    exactly where it was (never partially moved)."""
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_and_commit_task(root, "demo-a")
    (root / "docs" / "TASKS" / "done").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "TASKS" / "done" / "demo-a.md").write_text(
        "owner's own untracked draft, never committed\n", encoding="utf-8")
    before_head = _git(root, "rev-parse", "HEAD").strip()

    done_rel, why = rs.move_task_file_committed(
        "demo-proj", "demo-a", "file: demo-a merged, task moved to done/")

    assert done_rel == "", why
    assert why
    assert (root / "docs" / "TASKS" / "demo-a.md").exists(), "the source must stay exactly where it was"
    assert (root / "docs" / "TASKS" / "done" / "demo-a.md").read_text(encoding="utf-8") == (
        "owner's own untracked draft, never committed\n")
    assert _git(root, "rev-parse", "HEAD").strip() == before_head


def test_move_refuses_when_already_in_done(review_server, tmp_path):
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_and_commit_task(root, "demo-a")
    (root / "docs" / "TASKS" / "done").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "TASKS" / "done" / "demo-a.md").write_text("already done\n", encoding="utf-8")
    _git(root, "add", "docs/TASKS/done/demo-a.md")
    _git(root, "commit", "-q", "-m", "already closed earlier")

    done_rel, why = rs.move_task_file_committed("demo-proj", "demo-a", "file: demo-a merged")
    assert done_rel == ""
    assert why == "already in done/"


# --------------------------------------------------------------------------------------------------
# close_task_on_verdict() - the bridge's own merge signal, now through the same safe path
# --------------------------------------------------------------------------------------------------

def test_close_task_on_verdict_commits_the_move(review_server, tmp_path):
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_and_commit_task(root, "pie-js-19")
    tags = {"source": "panel-dispatch", "project": "demo-proj", "task": "pie-js-19",
            "merged": "True", "mergedcommit": _git(root, "rev-parse", "HEAD").strip(), "mergeok": "False", "mergewhy": "review завершилось без вердикту",
            "outcome": "done"}

    target = rs.close_task_on_verdict("0b043ca4", tags)

    assert target, "expected the file to move to done/"
    assert not (root / "docs" / "TASKS" / "pie-js-19.md").exists()
    assert (root / "docs" / "TASKS" / "done" / "pie-js-19.md").exists()
    assert _git(root, "status", "--porcelain").strip() == ""
    assert _git(root, "log", "-1", "--format=%s").strip().startswith("file: pie-js-19 merged at ")


def test_close_task_on_verdict_leaves_the_file_open_when_it_cannot_commit_safely(review_server, tmp_path):
    """A room's merge signal arrives, but the task file itself was never committed (a fixture edge
    case, and a real one: a task filed straight into `docs/TASKS` without going through
    `add_task_write()`). The old code would still `os.replace()` it. The new code must not move it."""
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    (root / "docs" / "TASKS" / "demo-a.md").write_text(
        "---\nseverity: minor\nacceptance: \"it works\"\n---\n\n# demo-a\n", encoding="utf-8")
    tags = {"source": "panel-dispatch", "project": "demo-proj", "task": "demo-a",
            "merged": "True",
            "mergedcommit": _git(root, "rev-parse", "HEAD").strip()}

    target = rs.close_task_on_verdict("cid1", tags)

    assert target == ""
    assert (root / "docs" / "TASKS" / "demo-a.md").exists()
    assert not (root / "docs" / "TASKS" / "done" / "demo-a.md").exists()


# --------------------------------------------------------------------------------------------------
# close_task_by_hand() - the owner's own "closed as done" button
# --------------------------------------------------------------------------------------------------

def test_close_task_by_hand_commits_the_move(review_server, tmp_path):
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_and_commit_task(root, "demo-a")

    target, why = rs.close_task_by_hand("demo-proj", "demo-a", note="looked at it, it's done")

    assert target, why
    assert "closed by hand" in why
    assert not (root / "docs" / "TASKS" / "demo-a.md").exists()
    assert (root / "docs" / "TASKS" / "done" / "demo-a.md").exists()
    assert _git(root, "status", "--porcelain").strip() == ""
    subject = _git(root, "log", "-1", "--format=%s").strip()
    assert subject == "file: demo-a closed by hand, task moved to done/"


def test_close_task_by_hand_no_such_file(review_server, tmp_path):
    rs = review_server
    target, why = rs.close_task_by_hand("no-such-project", "demo-a")
    assert target == ""
    assert why == "no such open task file"
