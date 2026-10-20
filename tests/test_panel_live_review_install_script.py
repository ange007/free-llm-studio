"""rig/.panel-live-review-1-2026-10-04.py: the idempotent install of the live-review-1 panel fixes, with drift checks.

Run against a scratch root laid out like devtools (LXC 109), holding the files as they are at 42eb31b: the check passes
and writes nothing, `--apply` produces exactly the files of 16fa04a (the repo has moved on since), a second `--apply` is "already installed", a live file that
moved on (a hand edit) is drift and nothing at all is written, and a stored dark theme is removed once and never again.
"""
import hashlib
import json
import os
import subprocess
import sys

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", ".panel-live-review-1-2026-10-04.py")
LIVE = {
    "/usr/local/share/review-panel/panel.js": "devtools-stacks/review-panel/panel.js",
    "/usr/local/share/review-panel/panel.css": "devtools-stacks/review-panel/panel.css",
    "/usr/local/share/review-panel/pages/now.html": "devtools-stacks/review-panel/pages/now.html",
    "/usr/local/share/review-panel/pages/inbox.html": "devtools-stacks/review-panel/pages/inbox.html",
}
SETTINGS = "/var/lib/review-server/settings.json"
SHIPPED = "16fa04a"        # the commit whose files this script installs; the repo has moved on since (the task page slice)


def _md5(path):
    with open(path, "rb") as handle:
        return hashlib.md5(handle.read()).hexdigest()


def _run(root, *args):
    return subprocess.run([sys.executable, SCRIPT, "--root", str(root)] + list(args), capture_output=True, text=True)


def _live_tree(root, settings=None):
    for live, repo in LIVE.items():
        path = str(root) + live
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(conftest.git_show("42eb31b:" + repo))
    if settings is not None:
        os.makedirs(os.path.dirname(str(root) + SETTINGS), exist_ok=True)
        with open(str(root) + SETTINGS, "w", encoding="utf-8") as handle:
            json.dump(settings, handle)


def test_check_changes_nothing_and_apply_produces_the_repos_files_and_is_idempotent(tmp_path):
    _live_tree(tmp_path, {"theme": "dark", "density": "compact"})
    before = {live: _md5(str(tmp_path) + live) for live in LIVE}
    out = _run(tmp_path)
    assert out.returncode == 0, out.stdout + out.stderr
    assert {live: _md5(str(tmp_path) + live) for live in LIVE} == before and "theme" in out.stdout
    assert json.load(open(str(tmp_path) + SETTINGS))["theme"] == "dark", "a check writes nothing"
    out = _run(tmp_path, "--apply")
    assert out.returncode == 0 and "installed: every file has the repo's md5" in out.stdout, out.stdout + out.stderr
    for live, repo in LIVE.items():
        assert _md5(str(tmp_path) + live) == hashlib.md5(conftest.git_show("%s:%s" % (SHIPPED, repo)).encode("utf-8")).hexdigest(), live
        assert os.path.exists(str(tmp_path) + live + ".bak-panel-live-review-1-2026-10-04")
    assert json.load(open(str(tmp_path) + SETTINGS)) == {"density": "compact"}, "the stored dark goes, the rest stays"
    again = _run(tmp_path, "--apply")
    assert again.returncode == 0 and again.stdout.count("already installed") == len(LIVE), again.stdout


def test_a_dark_chosen_after_the_reset_is_never_reset_again(tmp_path):
    _live_tree(tmp_path, {"theme": "dark"})
    assert _run(tmp_path, "--apply").returncode == 0
    with open(str(tmp_path) + SETTINGS, "w", encoding="utf-8") as handle:
        json.dump({"theme": "dark"}, handle)             # the owner picked dark on purpose
    assert _run(tmp_path, "--apply").returncode == 0
    assert json.load(open(str(tmp_path) + SETTINGS)) == {"theme": "dark"}


def test_a_live_file_that_moved_on_is_drift_and_nothing_is_written(tmp_path):
    _live_tree(tmp_path, {"theme": "dark"})
    drifted = str(tmp_path) + "/usr/local/share/review-panel/panel.css"
    with open(drifted, "a", encoding="utf-8") as handle:
        handle.write("/* a hand edit */\n")
    others = {live: _md5(str(tmp_path) + live) for live in LIVE if live != "/usr/local/share/review-panel/panel.css"}
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "DRIFT" in out.stdout and "nothing written" in out.stdout, out.stdout
    assert {live: _md5(str(tmp_path) + live) for live in others} == others
    assert json.load(open(str(tmp_path) + SETTINGS))["theme"] == "dark", "drift stops the theme step too"
