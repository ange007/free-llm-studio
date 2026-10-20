"""rig/.panel-projects-2026-10-04.py: the idempotent install of the Projects page over what 57a2144 left on 109.

The proof is against commits, not the working tree: every entry's "before" md5 is the file as committed in 57a2144 (what is
installed on LXC 109), every "after" md5 is the file as committed in 8d38533 (the commit that carried the page); the new page has
no "before" and the old /tasks page no "after". The check writes nothing, `--apply` produces exactly those files, keeps a backup
of each it replaces or deletes, a second run says "already installed", and a live file that moved on is drift: nothing at all is
written. The rigcore half goes through rig-core/install.
"""
import hashlib
import importlib.util
import os
import subprocess
import sys

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", ".panel-projects-2026-10-04.py")
_spec = importlib.util.spec_from_file_location("panel_projects_install", SCRIPT)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)
SHARE = "/usr/local/share/review-panel/"
INSTALLED, SHIPPED = "57a2144", "8d38533"
BAK = ".bak-panel-projects-2026-10-04"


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
        path = str(root) + live
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(conftest.git_show("%s:%s" % (INSTALLED, _repo(live))))
        assert _md5(path) == before


def _changed(kind):
    return [e for e in script.ENTRIES if e[4] == kind]


def test_the_entries_are_the_files_of_57a2144_and_of_the_commit_that_carried_the_page():
    assert {e[0] for e in script.ENTRIES} == {SHARE + n for n in (
        "panel.js", "cards.js", "pages/inbox.html", "pages/task.html", "pages/settings.html", "pages/dash.html",
        "pages/projects.html", "pages/tasks.html")} | {"/usr/local/bin/review-server"}
    for live, before, after, _key, kind in script.ENTRIES:
        if kind == "file":
            assert before is None and after == _md5_at(SHIPPED, live), live
        elif kind == "delete":
            assert after is None and before == _md5_at(INSTALLED, live), live
        else:
            assert before == _md5_at(INSTALLED, live) and after == _md5_at(SHIPPED, live), live


def test_check_changes_nothing_and_apply_installs_creates_deletes_keeps_backups_and_is_idempotent(tmp_path):
    _live_tree(tmp_path)
    before = {e[0]: _md5(str(tmp_path) + e[0]) for e in script.ENTRIES if e[1]}
    out = _run(tmp_path)
    assert out.returncode == 0 and out.stdout.count("would be") == len(script.ENTRIES), out.stdout + out.stderr
    assert {p: _md5(str(tmp_path) + p) for p in before} == before
    out = _run(tmp_path, "--apply")
    assert out.returncode == 0 and "installed: every file has the repo's md5" in out.stdout, out.stdout + out.stderr
    for live, old, after, _key, kind in script.ENTRIES:
        path = str(tmp_path) + live
        if kind == "delete":
            assert not os.path.exists(path) and _md5(path + BAK) == old, live
        else:
            assert _md5(path) == after, live
            if old:
                assert _md5(path + BAK) == old, live
    assert not os.path.exists(str(tmp_path) + SHARE + "pages/projects.html" + BAK), "a new file has nothing to back up"
    again = _run(tmp_path, "--apply")
    assert again.returncode == 0 and "already installed: every file" in again.stdout and "[->]" not in again.stdout, again.stdout


def test_a_live_file_that_moved_on_is_drift_and_nothing_is_written(tmp_path):
    _live_tree(tmp_path)
    with open(str(tmp_path) + SHARE + "cards.js", "a", encoding="utf-8") as handle:
        handle.write("// a hand edit\n")
    others = {e[0]: _md5(str(tmp_path) + e[0]) for e in script.ENTRIES if e[1] and not e[0].endswith("cards.js")}
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "DRIFT" in out.stdout and "nothing written" in out.stdout, out.stdout
    assert {p: _md5(str(tmp_path) + p) for p in others} == others
    assert not os.path.exists(str(tmp_path) + SHARE + "pages/projects.html")


def test_a_hand_edited_old_page_is_not_deleted(tmp_path):
    _live_tree(tmp_path)
    path = str(tmp_path) + SHARE + "pages/tasks.html"
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("<!-- mine -->\n")
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "DRIFT" in out.stdout and os.path.exists(path) and not os.path.exists(path + BAK)


def test_a_hand_edited_review_server_whose_anchor_is_gone_is_drift_too(tmp_path):
    _live_tree(tmp_path)
    path = str(tmp_path) + "/usr/local/bin/review-server"
    text = open(path, encoding="utf-8", newline="").read().replace("RIGCORE_NOW_WHY = str(_rigcore_now_error)[:200]", "RIGCORE_NOW_WHY = ''")
    open(path, "w", encoding="utf-8", newline="").write(text)
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "DRIFT" in out.stdout and not os.path.exists(path + BAK)
