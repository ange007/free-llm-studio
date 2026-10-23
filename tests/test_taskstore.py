"""`rigcore.common.taskstore` - the one writer of `refs/rig/tasks` (bookkeeping design 2026-10-23, step 1; inert until a project is cut over).

A commit touches no work tree, HEAD or index; every write names the blob it expects per path; the lock goes stale after 120 s; a payload
reaches the script form through files in chunks; the on-disk copy is restored when it is deleted, emptied or edited from outside.
"""
import os
import subprocess
import time

import pytest

import conftest  # noqa: F401  (puts this checkout's rigcore first on sys.path)
import rigcore.common.taskfile as tf
import rigcore.common.taskstore as ts

TASK = "---\nid: demo-1\nseverity: minor\nacceptance: \"it works\"\n---\n\n# Demo one\n"


def sh(root, *args, check=True):
    done = subprocess.run(("git", "-c", "safe.directory=*", "-C", str(root)) + args, capture_output=True, text=True, timeout=60)
    if check:
        assert done.returncode == 0, "git %s: %s" % (" ".join(args), done.stderr)
    return done.stdout.strip()


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    sh(root, "init", "-q", "-b", "master")
    sh(root, "config", "user.email", "t@example.com")
    sh(root, "config", "user.name", "t")
    (root / "README.md").write_text("hi\n", encoding="utf-8")
    sh(root, "add", "README.md")
    sh(root, "commit", "-q", "-m", "init")
    return root


@pytest.fixture
def store(repo):
    sha, why = ts.init(str(repo))
    assert sha and not why
    return repo


def snapshot(root):
    """HEAD, the index file, the branches and every byte of the working tree (outside .git)."""
    files = {}
    for base, dirs, names in os.walk(str(root)):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in names:
            with open(os.path.join(base, name), "rb") as handle:
                files[os.path.relpath(os.path.join(base, name), str(root))] = handle.read()
    status = sh(root, "status", "--porcelain")                         # first: it may refresh the index, which is read after it
    with open(os.path.join(str(root), ".git", "index"), "rb") as handle:
        index = handle.read()
    return {"head": sh(root, "rev-parse", "HEAD"), "branches": sh(root, "for-each-ref", "refs/heads"), "index": index, "files": files,
            "status": status}


def put(root, rel, text, expected=ts.NEW):
    return ts.commit(str(root), {rel: (expected, text)}, "task: " + rel)


def test_a_commit_leaves_head_the_index_and_the_work_tree_byte_equal(store):
    (store / "scratch.txt").write_text("untracked\n", encoding="utf-8")
    (store / "README.md").write_text("edited, not committed\n", encoding="utf-8")
    before = snapshot(store)
    sha, why = put(store, "docs/TASKS/demo-1.md", TASK)
    assert sha and not why, why
    assert snapshot(store) == before
    assert ts.store_read(str(store), "docs/TASKS/demo-1.md")[1] == TASK
    assert sh(store, "rev-parse", ts.REF) == sha
    assert "refs/rig/tasks" not in sh(store, "for-each-ref", "refs/heads"), "the store is a reference, not a branch"
    assert sh(store, "branch", "--list").split() == ["*", "master"]


def test_no_store_means_no_write_until_init(repo):
    sha, why = put(repo, "docs/TASKS/demo-1.md", TASK)
    assert not sha and "no task store" in why
    assert not ts.tip(str(repo))
    first, _ = ts.init(str(repo))
    assert ts.init(str(repo)) == (first, "")


def test_a_rig_write_registers_the_brief_hash_it_produces_and_an_owner_write_does_not(store, tmp_path, monkeypatch):
    import rigcore.common.config as config
    import rigcore.common.editsig as editsig
    snap = str(tmp_path / "snap")
    monkeypatch.setattr(config, "SNAP_DIR", snap)
    assert put(store, "docs/TASKS/owner-1.md", TASK)[0]
    assert editsig.read_sig_store(snap) == {}, "an owner's write registers nothing"
    sha, why = ts.commit(str(store), {"docs/TASKS/demo-1.md": (ts.NEW, TASK)}, "scout: plan demo-1", rig=True, project="proj")
    assert sha and not why, why
    assert tf.brief_sig(TASK) in editsig.read_sig_store(snap)["proj/demo-1"]["known"]


def test_an_unchanged_write_is_no_commit(store):
    put(store, "docs/TASKS/demo-1.md", TASK)
    before = ts.tip(str(store))
    blob = ts.store_read(str(store), "docs/TASKS/demo-1.md")[0]
    assert ts.commit(str(store), {"docs/TASKS/demo-1.md": (blob, TASK)}, "same") == ("", "")
    assert ts.tip(str(store)) == before


def test_a_stale_expected_blob_is_refused_even_when_the_tip_moved_for_another_path(store):
    put(store, "docs/TASKS/a.md", "one\n")
    put(store, "docs/TASKS/b.md", "b\n")
    stale = ts.store_read(str(store), "docs/TASKS/a.md")[0]
    sha, why = ts.commit(str(store), {"docs/TASKS/a.md": (stale, "two\n")}, "owner edit")
    assert sha, why
    sha, why = ts.commit(str(store), {"docs/TASKS/a.md": (stale, "three\n")}, "edit on a stale form")
    assert not sha and "docs/TASKS/a.md changed meanwhile" in why
    assert ts.store_read(str(store), "docs/TASKS/a.md")[1] == "two\n"


def test_a_tip_that_moved_for_another_path_does_not_refuse_a_write_whose_blobs_are_current(store):
    put(store, "docs/TASKS/a.md", "a\n")
    seen = ts.store_read(str(store), "docs/TASKS/a.md")[0]
    put(store, "docs/TASKS/other.md", "other\n")                       # the tip moved, `a.md` did not
    sha, why = ts.commit(str(store), {"docs/TASKS/a.md": (seen, "a2\n")}, "edit a")
    assert sha, why
    assert ts.store_read(str(store), "docs/TASKS/other.md")[1] == "other\n"


def test_new_refuses_an_existing_path_and_any_allows_an_append(store):
    put(store, "docs/TASKS/a.md", "a\n")
    sha, why = put(store, "docs/TASKS/a.md", "again\n")
    assert not sha and "changed meanwhile" in why
    sha, why = ts.commit(str(store), {"docs/TASKS/a.md": (ts.ANY, "appended\n")}, "evidence")
    assert sha and not why


def test_removal_needs_the_blob_it_saw(store):
    put(store, "docs/TASKS/a.md", "a\n")
    blob = ts.store_read(str(store), "docs/TASKS/a.md")[0]
    assert ts.commit(str(store), {"docs/TASKS/a.md": (ts.NEW, None)}, "x")[1]
    sha, why = ts.commit(str(store), {"docs/TASKS/a.md": (blob, None)}, "close")
    assert sha and not why
    assert ts.store_read(str(store), "docs/TASKS/a.md") == ("", None)


def test_two_writers_race_and_the_one_that_read_a_stale_blob_recomputes(store):
    put(store, "docs/TASKS/a.md", "start\n")
    calls = []

    def writer(view):
        text = view("docs/TASKS/a.md")
        calls.append(text)
        if len(calls) == 1:                                            # the other writer lands between this read and this write
            assert ts.commit(str(store), {"docs/TASKS/a.md": (ts.store_read(str(store), "docs/TASKS/a.md")[0], text + "rival\n")}, "rival")[0]
        return {"docs/TASKS/a.md": text + "mine\n"}

    sha, why = ts.update(str(store), writer, "task: mine")
    assert sha and not why, why
    assert len(calls) == 2, "the first attempt was refused and the writer read again"
    assert ts.store_read(str(store), "docs/TASKS/a.md")[1] == "start\nrival\nmine\n"


def test_update_gives_up_after_its_tries(store):
    put(store, "docs/TASKS/a.md", "start\n")

    def always_stale(view):
        text = view("docs/TASKS/a.md")
        ts.commit(str(store), {"docs/TASKS/a.md": (ts.store_read(str(store), "docs/TASKS/a.md")[0], text + "x")}, "rival")
        return {"docs/TASKS/a.md": "mine\n"}

    sha, why = ts.update(str(store), always_stale, "task: mine", tries=2)
    assert not sha and "changed meanwhile" in why


def test_a_lock_older_than_120_seconds_is_cleared(store):
    lock = os.path.join(ts.git_dir(str(store)), "rig-tasks.lock")
    with open(lock, "w", encoding="utf-8") as handle:
        handle.write("999999 elsewhere 1\n")
    old = time.time() - (ts.LOCK_STALE_S + 5)
    os.utime(lock, (old, old))
    started = time.time()
    sha, why = put(store, "docs/TASKS/a.md", "a\n")
    assert sha and not why, why
    assert time.time() - started < 5
    assert not os.path.exists(lock)


def test_a_live_lock_makes_a_writer_wait_and_then_say_so(store, monkeypatch):
    lock = os.path.join(ts.git_dir(str(store)), "rig-tasks.lock")
    with open(lock, "w", encoding="utf-8") as handle:
        handle.write("1 here 1\n")
    monkeypatch.setattr(ts, "LOCK_WAIT_S", 0.3)
    sha, why = put(store, "docs/TASKS/a.md", "a\n")
    assert not sha and "locked" in why
    assert os.path.exists(lock), "a live holder's lock is not removed"


def test_the_lock_is_not_the_name_git_uses_for_its_own_ref_lock(store):
    """`refs/rig/tasks.lock` is git's own while it updates the ref: holding a file of that name would make update-ref fail."""
    assert ts.lock_age(str(store)) is None
    assert os.path.basename(os.path.join(ts.git_dir(str(store)), "rig-tasks.lock")) != "tasks.lock"
    assert put(store, "docs/TASKS/a.md", "a\n")[0]
    assert ts.lock_age(str(store)) is None, "released"


def test_only_store_paths_are_written(store):
    for rel in ("docs/TASKS/index.json", "docs/plans/PLAN-x.md", "../x.md", "docs/TASKS/../x.md", "/docs/TASKS/a.md", "docs/TASKS/a*.md",
                "docs/TASKS/.git/x", "src/a.py"):
        sha, why = ts.commit(str(store), {rel: (ts.NEW, "x")}, "x")
        assert not sha and why, rel
    assert put(store, "rig/shamap/2026-10-23-demo.txt", "a b\n")[0]


def test_put_files_a_folder_as_new_proposals(store, tmp_path):
    folder = tmp_path / "batch"
    (folder / "evidence" / "x").mkdir(parents=True)
    (folder / "one.md").write_text("one\n", encoding="utf-8")
    (folder / "evidence" / "x" / "log.txt").write_text("log\n", encoding="utf-8")
    sha, why = ts.put(str(store), str(folder), "task: a batch")
    assert sha and not why, why
    assert ts.store_read(str(store), "docs/TASKS/proposed/one.md")[1] == "one\n"
    assert ts.store_read(str(store), "docs/TASKS/evidence/x/log.txt")[1] == "log\n"
    assert ts.put(str(store), str(folder), "again")[1], "a batch never overwrites"


# ------------------------------------------------------------------------------------------------------ the script form


def run_steps(root, steps):
    out = ""
    for step in steps:
        done = subprocess.run(["bash", "-c", step], capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr
        out = done.stdout
    return out


def test_a_300_kb_file_goes_through_the_script_form_in_chunks_under_64_kb(store):
    body = ("line of task text with some ünïcode 0123456789\n" * 7000).encode("utf-8")
    assert len(body) > 300000
    steps, why = ts.commit_steps(str(store), {"docs/TASKS/big.md": (ts.NEW, body)}, "task: big", token="abc123")
    assert steps and not why
    assert max(len(step) for step in steps) < 64 * 1024, "no command carries a payload past 64 KB"
    sha, why = ts.parse_said(run_steps(store, steps))
    assert sha and not why, why
    blob, text = ts.store_read(str(store), "docs/TASKS/big.md")
    assert text.encode("utf-8") == body and blob == ts.blob_id(body)
    assert not os.path.exists(os.path.join(ts.git_dir(str(store)), "rig-tasks-in", "abc123")), "the staging directory is removed"
    assert sh(store, "log", "-1", "--format=%s", ts.REF) == "task: big"


def test_the_script_form_checks_the_same_expected_blobs(store):
    put(store, "docs/TASKS/a.md", "a\n")
    stale = ts.store_read(str(store), "docs/TASKS/a.md")[0]
    put(store, "docs/TASKS/a.md", "a2\n", expected=stale)
    steps, _ = ts.commit_steps(str(store), {"docs/TASKS/a.md": (stale, "a3\n"), "docs/TASKS/n.md": (ts.NEW, "n\n")}, "task: stale")
    sha, why = ts.parse_said(run_steps(store, steps))
    assert not sha and "docs/TASKS/a.md changed meanwhile" in why
    assert ts.store_read(str(store), "docs/TASKS/n.md")[1] is None, "a refused write wrote nothing"
    current = ts.store_read(str(store), "docs/TASKS/a.md")[0]
    steps, _ = ts.commit_steps(str(store), {"docs/TASKS/a.md": (current, None), "docs/TASKS/n.md": (ts.NEW, "n\n")}, "task: both")
    sha, why = ts.parse_said(run_steps(store, steps))
    assert sha and not why, why
    assert ts.store_read(str(store), "docs/TASKS/a.md") == ("", None) and ts.store_read(str(store), "docs/TASKS/n.md")[1] == "n\n"


def test_the_script_form_leaves_head_and_the_work_tree_alone(store):
    before = snapshot(store)
    steps, _ = ts.commit_steps(str(store), {"docs/TASKS/a.md": (ts.NEW, "a\n")}, "task: a")
    assert ts.parse_said(run_steps(store, steps))[0]
    assert snapshot(store) == before


def test_parse_said_never_invents_a_sha():
    assert ts.parse_said("") == ("", "the task store gave no answer")
    assert ts.parse_said("TASKSTORE:lost\n")[1]
    assert ts.parse_said("TASKSTORE:same") == ("", "")


# ------------------------------------------------------------------------------------------------------ the on-disk copy


def test_sync_restores_a_deleted_and_an_emptied_file_and_leaves_a_file_equal_to_the_tip_alone(store):
    put(store, "docs/TASKS/a.md", "alpha\n")
    put(store, "docs/TASKS/b.md", "bravo\n")
    put(store, "docs/TASKS/done/c.md", "charlie\n")
    first = ts.sync(str(store))
    assert sorted(first["written"]) == ["docs/TASKS/a.md", "docs/TASKS/b.md", "docs/TASKS/done/c.md"] and not first["restored"]
    tasks = store / "docs" / "TASKS"
    os.remove(tasks / "a.md")
    (tasks / "b.md").write_text("", encoding="utf-8")
    kept = tasks / "done" / "c.md"
    old = time.time() - 3600
    os.utime(kept, (old, old))
    report = ts.sync(str(store))
    assert sorted(report["restored"]) == ["docs/TASKS/a.md", "docs/TASKS/b.md"]
    assert (tasks / "a.md").read_text(encoding="utf-8") == "alpha\n" and (tasks / "b.md").read_text(encoding="utf-8") == "bravo\n"
    assert os.stat(kept).st_mtime == pytest.approx(old, abs=1), "a file equal to the tip's blob is not rewritten"
    assert not report["outside"], "a deleted or emptied file has no text to set aside"
    assert ts.sync(str(store))["restored"] == [] and ts.sync(str(store))["written"] == []


def test_sync_sets_aside_an_outside_edit_and_restores_the_store_version(store):
    put(store, "docs/TASKS/a.md", "alpha\n")
    ts.sync(str(store))
    path = store / "docs" / "TASKS" / "a.md"
    path.write_text("alpha, edited on the PC\n", encoding="utf-8")
    report = ts.sync(str(store), now=1792000000)
    assert report["restored"] == ["docs/TASKS/a.md"]
    assert path.read_text(encoding="utf-8") == "alpha\n"
    assert len(report["outside"]) == 1 and report["outside"][0].startswith("docs/TASKS/outside/")
    assert ts.store_read(str(store), report["outside"][0])[1] == "alpha, edited on the PC\n"
    assert not (store / "docs" / "TASKS" / "outside").exists(), "set-aside texts stay in the store"


def test_sync_lays_down_what_the_store_moved_on_to_without_calling_it_outside(store):
    put(store, "docs/TASKS/a.md", "v1\n")
    ts.sync(str(store))
    blob = ts.store_read(str(store), "docs/TASKS/a.md")[0]
    ts.commit(str(store), {"docs/TASKS/a.md": (blob, "v2\n")}, "task: v2")
    report = ts.sync(str(store))
    assert report["written"] == ["docs/TASKS/a.md"] and not report["restored"] and not report["outside"]
    assert (store / "docs" / "TASKS" / "a.md").read_text(encoding="utf-8") == "v2\n"


def test_sync_names_files_the_store_does_not_hold_and_leaves_them(store):
    put(store, "docs/TASKS/a.md", "a\n")
    (store / "docs" / "TASKS").mkdir(parents=True, exist_ok=True)
    (store / "docs" / "TASKS" / "stray.md").write_text("stray\n", encoding="utf-8")
    (store / "docs" / "TASKS" / "index.json").write_text("{}\n", encoding="utf-8")          # derived: never stored, never "extra"
    report = ts.sync(str(store))
    assert report["extra"] == ["docs/TASKS/stray.md"]
    assert (store / "docs" / "TASKS" / "stray.md").exists()


def test_sync_removes_a_file_the_store_dropped_only_when_it_is_the_one_it_laid_down(store):
    put(store, "docs/TASKS/a.md", "a\n")
    put(store, "docs/TASKS/b.md", "b\n")
    ts.sync(str(store))
    (store / "docs" / "TASKS" / "b.md").write_text("b edited\n", encoding="utf-8")
    for rel in ("docs/TASKS/a.md", "docs/TASKS/b.md"):
        ts.commit(str(store), {rel: (ts.store_read(str(store), rel)[0], None)}, "task: drop")
    ts.sync(str(store))
    assert not (store / "docs" / "TASKS" / "a.md").exists()
    assert (store / "docs" / "TASKS" / "b.md").exists(), "an edited copy is not deleted behind its owner's back"


def test_status_and_log(store):
    put(store, "docs/TASKS/a.md", "a\n")
    state = ts.status(str(store))
    assert state["tip"] == ts.tip(str(store)) and state["files"] == 1 and state["commits"] == 2 and state["lock_age_s"] is None
    assert ts.store_log(str(store))[0].endswith("task: docs/TASKS/a.md")


# ------------------------------------------------------------------------------------------------------ merge-back helpers


def test_merge_text_merges_two_edits_of_different_lines_and_reports_a_conflict(store):
    base = "one\ntwo\nthree\nfour\nfive\n"
    text, clean = ts.merge_text("ONE\ntwo\nthree\nfour\nfive\n", base, "one\ntwo\nthree\nfour\nFIVE\n")
    assert clean and text == "ONE\ntwo\nthree\nfour\nFIVE\n"
    text, clean = ts.merge_text("one\nTWO\nthree\nfour\nfive\n", base, "one\ntwo!\nthree\nfour\nfive\n")
    assert not clean


def test_seed_blob_is_the_seed_commit_of_the_branch_or_the_merge_base(store):
    sh(store, "checkout", "-q", "-b", "task/x")
    (store / "docs" / "TASKS").mkdir(parents=True)
    (store / "docs" / "TASKS" / "x.md").write_text("seeded\n", encoding="utf-8")
    sh(store, "add", "-f", "docs/TASKS/x.md")
    sh(store, "commit", "-q", "-m", "task: x seeded (abc123def456)")
    (store / "docs" / "TASKS" / "x.md").write_text("seeded\nroom notes\n", encoding="utf-8")
    sh(store, "commit", "-q", "-am", "work")
    assert ts.seed_blob(str(store), "task/x", "master", "docs/TASKS/x.md") == ts.blob_id("seeded\n")
    sh(store, "checkout", "-q", "master")
    assert ts.seed_blob(str(store), "task/x", "master", "docs/TASKS/nothing.md") == ""


# ------------------------------------------------------------------------------------------------------ the taskfile additions


def test_place_rev_is_the_base_until_a_project_is_listed(store, monkeypatch):
    monkeypatch.delenv(tf.STORE_PROJECTS_KEY, raising=False)
    monkeypatch.delenv(tf.HISTORY_PROJECTS_KEY, raising=False)
    assert tf.place_rev(str(store)) == "$BASE" and tf.place_rev(str(store), "master") == "master"
    assert tf.history_rev(str(store)) == "HEAD"
    monkeypatch.setenv(tf.HISTORY_PROJECTS_KEY, "proj")
    assert tf.history_rev(str(store)) == tf.TASKS_REF and tf.place_rev(str(store), "master") == "master"
    monkeypatch.setenv(tf.STORE_PROJECTS_KEY, "other, proj")
    assert tf.place_rev(str(store), "master") == tf.TASKS_REF and tf.cut_over(str(store))
    monkeypatch.setenv(tf.STORE_PROJECTS_KEY, "somewhere/else")
    monkeypatch.delenv(tf.HISTORY_PROJECTS_KEY)
    assert tf.place_rev(str(store), "master") == "master" and tf.history_rev(str(store)) == "HEAD"


def test_the_store_holds_docs_tasks_and_not_the_derived_index():
    assert tf.in_store("docs/TASKS/a.md") and tf.in_store("docs/TASKS/done/a.md")
    assert not tf.in_store("docs/TASKS/index.json") and not tf.in_store("docs/plans/PLAN-a.md") and not tf.in_store("src/a.py")


def test_a_project_with_only_the_ref_still_counts_as_a_task_project(store, tmp_path):
    assert tf.is_task_project(str(store)), "the store alone makes it one"
    bare = tmp_path / "plain"
    bare.mkdir()
    sh(bare, "init", "-q", "-b", "master")
    assert not tf.is_task_project(str(bare))
    (bare / "docs" / "TASKS").mkdir(parents=True)
    assert tf.is_task_project(str(bare)), "the folder alone, before the store exists"
