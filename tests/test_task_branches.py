"""One branch per task (owner rule, 2026-09-27): existing_task_branch / continue_task_branch /
reset_task_branch (review-server), and sibling supersession (bridge.py `sibling_attempts` /
`supersede_sibling_attempts`) - a re-dispatch, a fix round or a hand-over continues the one branch a
task already holds instead of minting a new one; a legacy duplicate (pie-js-15's 902c23b8/0c6429f5
shape) is superseded the moment either one merges.

The review-server half is driven against a real scratch git repository - `existing_task_branch` reads
goal-record JSON off disk (no git needed for that part), but `continue_task_branch` and
`reset_task_branch` actually run `git worktree`/`checkout`/`tag`/`branch -f` as subprocesses, so a
stub would not exercise the real risk (a worktree that will not switch, a tag collision).
"""
import io
import json
import os
import re
import subprocess

import conftest


def _git(root, *args, timeout=30):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=timeout)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _init_project(projects_root, project):
    root = projects_root / project
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "README.md").write_text("hi\n", encoding="utf-8")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "init")
    return root


def _add_worktree(project_root, path, branch, from_ref="master"):
    _git(project_root, "worktree", "add", "-b", branch, str(path), from_ref)


def _write_goal(snap_dir, cid, **fields):
    with io.open(str(snap_dir / (cid + ".goal.json")), "w", encoding="utf-8") as fh:
        json.dump(fields, fh)


def test_existing_task_branch_finds_a_still_open_previous_attempt(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    snap_dir = tmp_path / "run-snapshots"
    _write_goal(snap_dir, "oldroom1", branch="task/demo-fix-aaaa1111", task="fix-thing",
               projects=["demo-proj"], last_try=100)
    branch, cid = rs.existing_task_branch("demo-proj", "fix-thing")
    assert branch == "task/demo-fix-aaaa1111"
    assert cid == "oldroom1"


def test_existing_task_branch_ignores_a_merged_or_reviewer_record(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    snap_dir = tmp_path / "run-snapshots"
    _write_goal(snap_dir, "mergedroom", branch="task/demo-fix-bbbb2222", task="fix-thing",
               projects=["demo-proj"], merged=True, last_try=50)
    _write_goal(snap_dir, "reviewerroom", branch="task/demo-fix-cccc3333", task="fix-thing",
               projects=["demo-proj"], review_of="somebody", last_try=200)
    branch, cid = rs.existing_task_branch("demo-proj", "fix-thing")
    assert branch == "" and cid == ""


def test_continue_task_branch_switches_the_fresh_worktree_onto_the_old_branch(tmp_path):
    projects_root = tmp_path / "projects"
    project_root = _init_project(projects_root, "demo-proj")
    old_branch = "task/demo-fix-aaaa1111"
    old_path = tmp_path / "old-attempt"
    _add_worktree(project_root, old_path, old_branch)
    (old_path / "notes.txt").write_text("work in progress\n", encoding="utf-8")
    _git(old_path, "add", "notes.txt")
    _git(old_path, "commit", "-q", "-m", "wip")

    fresh_path = tmp_path / "fresh-room"
    native_branch = "openhands/deadbeef-1234"
    _add_worktree(project_root, fresh_path, native_branch)

    salvage_dir = tmp_path / "salvage"
    salvage_dir.mkdir()
    rs = conftest.load_review_server(
        tmp_path, env={"PROJECTS_ROOT": str(projects_root), "SALVAGE_DIR": str(salvage_dir)})
    _write_goal(tmp_path / "run-snapshots", "oldroom", branch=old_branch, task="fix-thing",
               projects=["demo-proj"], last_try=100)

    branch, note, refusal = rs.continue_task_branch(
        "demo-proj", "fix-thing", str(fresh_path), native_branch, "newroom")
    assert branch == old_branch
    assert "continuing" in note
    assert refusal == ""
    assert list(salvage_dir.iterdir()), "the old attempt's own files must be salvaged before release"

    current = _git(fresh_path, "branch", "--show-current").strip()
    assert current == old_branch
    assert (fresh_path / "notes.txt").exists(), "the old attempt's own commit must be on the branch now"

    # the old worktree registration is gone and the native branch the canvas cut is deleted
    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert str(old_path) not in listing
    branches = _git(project_root, "branch", "--list", native_branch)
    assert branches.strip() == ""


def test_continue_task_branch_is_a_noop_when_nothing_to_continue(tmp_path):
    projects_root = tmp_path / "projects"
    project_root = _init_project(projects_root, "demo-proj")
    fresh_path = tmp_path / "fresh-room"
    native_branch = "openhands/deadbeef-9999"
    _add_worktree(project_root, fresh_path, native_branch)

    rs = conftest.load_review_server(tmp_path, env={"PROJECTS_ROOT": str(projects_root)})
    branch, note, refusal = rs.continue_task_branch(
        "demo-proj", "brand-new-task", str(fresh_path), native_branch, "newroom")
    assert branch == "" and note == "" and refusal == ""
    # the fresh worktree's own branch must be untouched
    assert _git(fresh_path, "branch", "--show-current").strip() == native_branch


def test_reset_task_branch_tags_the_old_head_and_resets_to_base(tmp_path):
    """`reset_task_branch()` runs once the previous attempt's own room and tree are already gone
    (`dispatch_task`'s "з нуля" path only reaches it after the task's held-by room has been cleared) -
    so the fixture here commits to the branch through a worktree and then tears that worktree down
    first, the same as a finished room's own teardown would have, before resetting the bare branch."""
    projects_root = tmp_path / "projects"
    project_root = _init_project(projects_root, "demo-proj")
    branch = "task/demo-fix-aaaa1111"
    attempt_path = tmp_path / "attempt"
    _add_worktree(project_root, attempt_path, branch)
    (attempt_path / "notes.txt").write_text("half-done\n", encoding="utf-8")
    _git(attempt_path, "add", "notes.txt")
    _git(attempt_path, "commit", "-q", "-m", "half-done work")
    old_head = _git(attempt_path, "rev-parse", "HEAD").strip()
    base_head = _git(project_root, "rev-parse", "master").strip()
    _git(project_root, "worktree", "remove", "--force", str(attempt_path))

    rs = conftest.load_review_server(tmp_path, env={"PROJECTS_ROOT": str(projects_root)})
    _write_goal(tmp_path / "run-snapshots", "oldroom", branch=branch, task="fix-thing",
               projects=["demo-proj"], last_try=100)

    ok, note = rs.reset_task_branch("demo-proj", "fix-thing")
    assert ok is True, note
    assert "attempt/fix-thing/1" in note

    tagged = _git(project_root, "rev-parse", "refs/tags/attempt/fix-thing/1").strip()
    assert tagged == old_head
    reset_head = _git(project_root, "rev-parse", "refs/heads/" + branch).strip()
    assert reset_head == base_head


def test_reset_task_branch_second_call_uses_the_next_free_tag_number(tmp_path):
    projects_root = tmp_path / "projects"
    project_root = _init_project(projects_root, "demo-proj")
    branch = "task/demo-fix-aaaa1111"
    attempt_path = tmp_path / "attempt"
    _add_worktree(project_root, attempt_path, branch)
    _git(project_root, "worktree", "remove", "--force", str(attempt_path))

    rs = conftest.load_review_server(tmp_path, env={"PROJECTS_ROOT": str(projects_root)})
    _write_goal(tmp_path / "run-snapshots", "oldroom", branch=branch, task="fix-thing",
               projects=["demo-proj"], last_try=100)
    ok1, note1 = rs.reset_task_branch("demo-proj", "fix-thing")
    assert ok1 is True

    # A second "з нуля" on the same task, same branch (now sitting at base again).
    ok2, note2 = rs.reset_task_branch("demo-proj", "fix-thing")
    assert ok2 is True
    assert "attempt/fix-thing/2" in note2


# rig-repo-2026-09-27-reset-task-branch-fails-on-a-stale-worktree: the test agent found that
# `reset_task_branch()` had never been proven against the case its own docstring assumes away - "the
# previous attempt's own room and tree are already gone" - and `git branch -f` refuses outright
# ("cannot force update the branch ... checked out at ...") the moment any worktree still holds it,
# torn down or not. Unlike every other test above, these two deliberately skip the `worktree remove`
# step, so the stale worktree is still registered when `reset_task_branch()` runs.
def test_reset_task_branch_releases_a_stale_clean_worktree_still_holding_the_branch(tmp_path):
    projects_root = tmp_path / "projects"
    project_root = _init_project(projects_root, "demo-proj")
    branch = "task/demo-fix-aaaa1111"
    attempt_path = tmp_path / "attempt"
    _add_worktree(project_root, attempt_path, branch)
    (attempt_path / "notes.txt").write_text("half-done\n", encoding="utf-8")
    _git(attempt_path, "add", "notes.txt")
    _git(attempt_path, "commit", "-q", "-m", "half-done work")
    old_head = _git(attempt_path, "rev-parse", "HEAD").strip()
    base_head = _git(project_root, "rev-parse", "master").strip()
    # No `worktree remove` here - `attempt_path` is exactly the stale worktree the test agent found.

    rs = conftest.load_review_server(tmp_path, env={"PROJECTS_ROOT": str(projects_root)})
    _write_goal(tmp_path / "run-snapshots", "oldroom", branch=branch, task="fix-thing",
               projects=["demo-proj"], last_try=100)

    ok, note = rs.reset_task_branch("demo-proj", "fix-thing")
    assert ok is True, note
    assert "attempt/fix-thing/1" in note

    tagged = _git(project_root, "rev-parse", "refs/tags/attempt/fix-thing/1").strip()
    assert tagged == old_head
    reset_head = _git(project_root, "rev-parse", "refs/heads/" + branch).strip()
    assert reset_head == base_head
    # The stale registration is gone - a second reset (or an ordinary continuation) must not trip
    # over it again.
    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert str(attempt_path) not in listing


def test_reset_task_branch_salvages_a_dirty_stale_worktree_before_releasing_it(tmp_path):
    """The same stale-worktree case, but with an uncommitted change sitting in it - real work a
    force-reset must not simply discard. `reset_task_branch()` must tar it up before releasing the
    worktree, and the archive must actually contain that uncommitted file."""
    projects_root = tmp_path / "projects"
    project_root = _init_project(projects_root, "demo-proj")
    branch = "task/demo-fix-aaaa1111"
    attempt_path = tmp_path / "attempt"
    _add_worktree(project_root, attempt_path, branch)
    (attempt_path / "notes.txt").write_text("half-done\n", encoding="utf-8")
    _git(attempt_path, "add", "notes.txt")
    _git(attempt_path, "commit", "-q", "-m", "half-done work")
    # Uncommitted on top of the committed work - the fact `git status --porcelain` must still see
    # once the branch itself has already been tagged and is about to be reset.
    (attempt_path / "notes.txt").write_text("half-done, and then some more\n", encoding="utf-8")

    rs = conftest.load_review_server(tmp_path, env={"PROJECTS_ROOT": str(projects_root)})
    _write_goal(tmp_path / "run-snapshots", "oldroom", branch=branch, task="fix-thing",
               projects=["demo-proj"], last_try=100)

    ok, note = rs.reset_task_branch("demo-proj", "fix-thing")
    assert ok is True, note
    assert "збережено" in note, "the note must say the dirty worktree was salvaged: %r" % note

    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert str(attempt_path) not in listing, "the stale worktree must be released, not left behind"

    archive = re.search(r"([^\s()]+\.tar\.gz)", note)
    assert archive, "expected the note to name the archive path: %r" % note
    archive_path = archive.group(1)
    assert os.path.isfile(archive_path), "the salvage archive %r does not exist" % archive_path
    listed = subprocess.run(["tar", "-tzf", archive_path], capture_output=True, text=True, timeout=30)
    assert listed.returncode == 0, listed.stderr
    assert "notes.txt" in listed.stdout, (
        "the dirty file must be inside the salvage archive: %r" % listed.stdout)


# rig-panel-2026-09-27-pie-js-15-got-a-third-branch: measured 2026-09-27 19:22 UTC -
# rig-autodispatch dispatched pie-js-15 and the room 76a91fd4 got a THIRD branch, cut fresh from
# base, because `existing_task_branch()` ranked its two still-open attempts by commits ahead alone
# (0c6429f5, 2 commits, its own worktree broken) over the recommended one (902c23b8, 1 commit,
# reviewed and mergeable), and `continue_task_branch()` then could not check the broken worktree's
# branch out and fell back to minting a fresh one instead of refusing. The three tests below drive
# each half of the fix.

def _conversation(cid, task, branch, mergeok="", reviewok=""):
    return {"id": cid, "execution_status": "finished",
            "tags": {"project": "demo-proj", "task": task, "branch": branch,
                     "mergeok": mergeok, "reviewok": reviewok}}


def test_existing_task_branch_picks_the_recommended_attempt_not_the_one_with_more_commits(tmp_path):
    """The panel's own `pick_recommended_attempt()` rule (mergeable, then reviewed, then healthy
    tree, then newest, then more work) decides which open attempt is continued - not commits ahead
    alone. The reviewed, mergeable branch has one commit and is also the OLDER record; the
    unreviewed one has two commits and is the newer record - and must still lose."""
    projects_root = tmp_path / "projects"
    project_root = _init_project(projects_root, "demo-proj")

    recommended_branch = "task/demo-fix-recommended-aaaa1111"
    recommended_path = tmp_path / "recommended-attempt"
    _add_worktree(project_root, recommended_path, recommended_branch)
    (recommended_path / "notes.txt").write_text("one commit\n", encoding="utf-8")
    _git(recommended_path, "add", "notes.txt")
    _git(recommended_path, "commit", "-q", "-m", "one commit, reviewed and mergeable")

    legacy_branch = "task/demo-fix-legacy-bbbb2222"
    legacy_path = tmp_path / "legacy-attempt"
    _add_worktree(project_root, legacy_path, legacy_branch)
    for n in range(2):
        (legacy_path / ("file%d.txt" % n)).write_text("more work\n", encoding="utf-8")
        _git(legacy_path, "add", "file%d.txt" % n)
        _git(legacy_path, "commit", "-q", "-m", "commit %d, never reviewed" % n)

    rs = conftest.load_review_server(tmp_path, env={"PROJECTS_ROOT": str(projects_root)})
    _write_goal(tmp_path / "run-snapshots", "recommendedroom", branch=recommended_branch,
               task="fix-thing", projects=["demo-proj"], last_try=100)
    # Newer AND more commits ahead - and must still lose to the recommended attempt.
    _write_goal(tmp_path / "run-snapshots", "legacyroom", branch=legacy_branch,
               task="fix-thing", projects=["demo-proj"], last_try=500)

    rs.canvas = lambda path, timeout=60: {"items": [
        _conversation("recommendedroom", "fix-thing", recommended_branch,
                      mergeok="True", reviewok="True"),
        _conversation("legacyroom", "fix-thing", legacy_branch),
    ]}

    branch, cid = rs.existing_task_branch("demo-proj", "fix-thing")
    assert branch == recommended_branch, (
        "the recommended (reviewed, mergeable) attempt must win over the one with more commits")
    assert cid == "recommendedroom"


def test_continue_task_branch_releases_a_broken_worktree_and_salvages_it(tmp_path):
    """pie-js-15's own 0c6429f5 shape: `.git` a plain directory, not a real gitlink file, so `git
    worktree remove --force` refuses outright ("is not a .git file") before it removes anything at
    all. `continue_task_branch()` must still salvage whatever real files it holds, force-release the
    registration, and hand the branch to the fresh worktree - never minting a second one instead."""
    projects_root = tmp_path / "projects"
    project_root = _init_project(projects_root, "demo-proj")
    old_branch = "task/demo-fix-aaaa1111"
    old_path = tmp_path / "old-attempt"
    _add_worktree(project_root, old_path, old_branch)
    (old_path / "notes.txt").write_text("work in progress\n", encoding="utf-8")
    _git(old_path, "add", "notes.txt")
    _git(old_path, "commit", "-q", "-m", "wip")

    # Break it exactly the way pie-js-15's own worktree was found: the gitlink FILE replaced by a
    # plain, disconnected directory.
    git_file = old_path / ".git"
    git_file.unlink()
    git_file.mkdir()

    fresh_path = tmp_path / "fresh-room"
    native_branch = "openhands/deadbeef-1234"
    _add_worktree(project_root, fresh_path, native_branch)

    salvage_dir = tmp_path / "salvage"
    salvage_dir.mkdir()
    rs = conftest.load_review_server(
        tmp_path, env={"PROJECTS_ROOT": str(projects_root), "SALVAGE_DIR": str(salvage_dir)})
    _write_goal(tmp_path / "run-snapshots", "oldroom", branch=old_branch, task="fix-thing",
               projects=["demo-proj"], last_try=100)

    branch, note, refusal = rs.continue_task_branch(
        "demo-proj", "fix-thing", str(fresh_path), native_branch, "newroom")

    assert refusal == "", refusal
    assert branch == old_branch
    assert "continuing" in note

    current = _git(fresh_path, "branch", "--show-current").strip()
    assert current == old_branch
    assert (fresh_path / "notes.txt").exists(), (
        "the broken worktree's own commit must be on the branch now")

    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert str(old_path) not in listing, "the broken registration must be released, not left behind"

    salvaged = list(salvage_dir.iterdir())
    assert salvaged, "the broken worktree's files must be salvaged before it is force-released"
    listed = subprocess.run(["tar", "-tzf", str(salvaged[0])], capture_output=True, text=True, timeout=30)
    assert listed.returncode == 0, listed.stderr
    assert "notes.txt" in listed.stdout


def test_continue_task_branch_refuses_rather_than_mint_a_second_branch_when_release_fails(tmp_path):
    """A previous attempt's worktree that will not release - here, locked, the same stand-in
    `test_ceiling_handover_keeps_one_branch.py` uses for an agent that may still be standing in its
    own tree - must refuse the dispatch outright rather than fall back to a fresh branch. That
    silent fallback is exactly the bug measured live: room 76a91fd4 got a third branch for pie-js-15
    when its worktree's real release failure went unchecked."""
    projects_root = tmp_path / "projects"
    project_root = _init_project(projects_root, "demo-proj")
    old_branch = "task/demo-fix-aaaa1111"
    old_path = tmp_path / "old-attempt"
    _add_worktree(project_root, old_path, old_branch)
    (old_path / "notes.txt").write_text("work in progress\n", encoding="utf-8")
    _git(old_path, "add", "notes.txt")
    _git(old_path, "commit", "-q", "-m", "wip")
    _git(project_root, "worktree", "lock", str(old_path), "--reason", "still running")

    fresh_path = tmp_path / "fresh-room"
    native_branch = "openhands/deadbeef-1234"
    _add_worktree(project_root, fresh_path, native_branch)

    salvage_dir = tmp_path / "salvage"
    salvage_dir.mkdir()
    rs = conftest.load_review_server(
        tmp_path, env={"PROJECTS_ROOT": str(projects_root), "SALVAGE_DIR": str(salvage_dir)})
    _write_goal(tmp_path / "run-snapshots", "oldroom", branch=old_branch, task="fix-thing",
               projects=["demo-proj"], last_try=100)

    branch, note, refusal = rs.continue_task_branch(
        "demo-proj", "fix-thing", str(fresh_path), native_branch, "newroom")

    assert branch == "", "no branch must be minted when the existing one cannot be continued"
    assert note == ""
    assert refusal, "the caller must be told why, not left to guess"
    assert old_branch in refusal
    assert "could not continue" in refusal

    # nothing minted: the fresh worktree still stands on its own native branch, untouched
    current = _git(fresh_path, "branch", "--show-current").strip()
    assert current == native_branch
    # the old attempt's branch and worktree stand exactly as they did - never force-released
    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert str(old_path).replace("\\", "/") in listing
    branches = _git(project_root, "branch", "--list", old_branch)
    assert old_branch in branches


def test_release_worktree_recovers_a_link_that_does_not_point_back(tmp_path):
    """2026-09-28: a worktree whose .git file names an admin dir that no longer matches is released
    (repair, then salvage-and-prune), not left blocking every re-dispatch of its task."""
    import subprocess      # not `conftest` here: at run time sys.modules["conftest"] is tests/tier2/conftest.py once collection has met it, the module-level one is the root file
    root = tmp_path / "proj"; root.mkdir()
    env = dict(__import__("os").environ, LC_ALL="C", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    run = lambda *a, cwd=root: subprocess.run(["git", "-c", "core.autocrlf=false", *a], cwd=cwd, env=env,
                                                check=True, capture_output=True, text=True)
    run("init", "-q", "-b", "main"); (root / "f").write_text("x\n"); run("add", "f"); run("commit", "-qm", "c")
    wt = tmp_path / "room" / "proj"; wt.parent.mkdir()
    run("worktree", "add", "-q", "-b", "task/x", str(wt))
    admin = root / ".git" / "worktrees"
    (only,) = [p for p in admin.iterdir()]
    only.rename(admin / (only.name + "1"))      # the link in wt/.git no longer points back
    rs = conftest.load_review_server(tmp_path)
    ok, why = rs._release_worktree(str(root), str(wt))
    assert ok, why
    listed = run("worktree", "list", "--porcelain").stdout
    assert "task/x" not in listed
