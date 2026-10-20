"""rig/.panel-task-2026-10-04.py: the idempotent install of the task page slice's panel files over the live-review-1 fixes.

Run against a scratch root laid out like devtools (LXC 109), holding the files as they are live: panel.js, panel.css,
pages/now.html and pages/inbox.html as committed in 16fa04a (what the live-review script installed), every other file as committed
in 42eb31b. The proof is against those commits, not the working tree (which moves on): each entry's "before" md5 is that
commit's file, each "after" md5 is the file of the merge commit that carried the script (b0d92b2), the check writes nothing,
`--apply` produces exactly those files, creates the three new ones, deletes the old /review page keeping a backup, and a second
run says "already installed". A live file that moved on (a hand edit) is drift: nothing at all is written, not even the others.
"""
import hashlib
import importlib.util
import os
import subprocess
import sys

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", ".panel-task-2026-10-04.py")
_spec = importlib.util.spec_from_file_location("panel_task_install", SCRIPT)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)
SHARE = "/usr/local/share/review-panel/"
LIVE_REVIEW, TASK_PAGE, SHIPPED = "16fa04a", "42eb31b", "b0d92b2"
TOUCHED_BY_LIVE_REVIEW = {SHARE + "panel.js", SHARE + "panel.css", SHARE + "pages/now.html", SHARE + "pages/inbox.html"}
CSS = SHARE + "panel.css"


def _repo(live):
    if live.startswith("/usr/local/bin/"):
        return "devtools-stacks/host-scripts/" + live[len("/usr/local/bin/"):]
    return "devtools-stacks/review-panel/" + live[len(SHARE):]


def _md5_at(ref, live):
    return hashlib.md5(conftest.git_show("%s:%s" % (ref, _repo(live))).encode("utf-8")).hexdigest()


def _run(root, *args):
    return subprocess.run([sys.executable, SCRIPT, "--root", str(root)] + list(args), capture_output=True, text=True)


def _md5(path):
    with open(path, "rb") as handle:
        return hashlib.md5(handle.read()).hexdigest()


def _live_tree(root):
    for live, before, _after, _key, _kind in script.ENTRIES:
        if before is None:
            continue
        ref = LIVE_REVIEW if live in TOUCHED_BY_LIVE_REVIEW else TASK_PAGE
        path = str(root) + live
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(conftest.git_show("%s:%s" % (ref, _repo(live))))
        assert _md5(path) == before, "the entry's 'before' md5 is the file at %s: %s" % (ref, live)


def test_the_entries_name_the_live_files_and_the_shipped_files_by_commit():
    kinds = {e[0]: e[4] for e in script.ENTRIES}
    assert {e[0] for e in script.ENTRIES if e[1] is None} == {SHARE + "cards.js", SHARE + "review.js", SHARE + "pages/task.html"}
    assert kinds[SHARE + "pages/review.html"] == "delete"
    for live, before, after, _key, kind in script.ENTRIES:
        if before is not None:
            assert before == _md5_at(LIVE_REVIEW if live in TOUCHED_BY_LIVE_REVIEW else TASK_PAGE, live), live
        if kind != "delete":
            assert after == _md5_at(SHIPPED, live), live


def test_check_changes_nothing_and_apply_installs_creates_and_deletes_and_is_idempotent(tmp_path):
    _live_tree(tmp_path)
    live_before = {e[0]: _md5(str(tmp_path) + e[0]) for e in script.ENTRIES if e[1] is not None}
    out = _run(tmp_path)
    assert out.returncode == 0, out.stdout + out.stderr
    assert {p: _md5(str(tmp_path) + p) for p in live_before} == live_before and not os.path.exists(str(tmp_path) + SHARE + "cards.js")
    out = _run(tmp_path, "--apply")
    assert out.returncode == 0 and "installed: every file has the repo's md5" in out.stdout, out.stdout + out.stderr
    for live, before, after, _key, kind in script.ENTRIES:
        path = str(tmp_path) + live
        if kind == "delete":
            assert not os.path.exists(path) and os.path.exists(path + ".bak-panel-task-2026-10-04"), "the old page is gone, its backup is kept"
        else:
            assert _md5(path) == _md5_at(SHIPPED, live), live
            assert os.path.exists(path + ".bak-panel-task-2026-10-04") == (before is not None)
    again = _run(tmp_path, "--apply")
    assert again.returncode == 0 and "already installed: every file" in again.stdout and "[->]" not in again.stdout, again.stdout
    assert again.stdout.count("[ok]") == len(script.ENTRIES), again.stdout


def test_a_live_file_that_moved_on_is_drift_and_nothing_is_written(tmp_path):
    _live_tree(tmp_path)
    with open(str(tmp_path) + CSS, "a", encoding="utf-8") as handle:
        handle.write("/* a hand edit */\n")
    others = {e[0]: _md5(str(tmp_path) + e[0]) for e in script.ENTRIES if e[1] is not None and e[0] != CSS}
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "DRIFT" in out.stdout and "nothing written" in out.stdout, out.stdout
    assert {p: _md5(str(tmp_path) + p) for p in others} == others
    assert not os.path.exists(str(tmp_path) + SHARE + "cards.js")


def test_a_live_file_still_at_42eb31b_where_16fa04a_is_expected_is_drift(tmp_path):
    """The live-review script has to be installed first: the older inbox page is not the live one."""
    _live_tree(tmp_path)
    page = str(tmp_path) + SHARE + "pages/inbox.html"
    with open(page, "w", encoding="utf-8", newline="") as handle:
        handle.write(conftest.git_show("%s:%s" % (TASK_PAGE, _repo(SHARE + "pages/inbox.html"))))
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "inbox.html" in out.stdout and "DRIFT" in out.stdout, out.stdout


def test_a_hand_edited_page_that_would_be_deleted_is_drift_too(tmp_path):
    _live_tree(tmp_path)
    page = str(tmp_path) + SHARE + "pages/review.html"
    with open(page, "a", encoding="utf-8") as handle:
        handle.write("<!-- a hand edit -->\n")
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "to delete it" in out.stdout and os.path.exists(page)
