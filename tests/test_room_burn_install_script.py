"""rig/.room-burn-2026-10-04.py: the idempotent install of the rooms-per-task count on LXC 109 (review-server and cards.js).

The proof is against commits, not the working tree: each entry's "before" md5 is the file as committed in b4d6ac8 (what is
installed, measured with md5sum on 109 on 2026-10-04), each "after" md5 the file as committed in the commit that carries the
script. The check writes nothing, `--apply` produces exactly those files and keeps a backup of each, a second run says
"already installed", a live file that moved on is drift (nothing at all is written), and nothing is written before the new
rigcore module the file imports is there. The rigcore half goes through rig-core/install, first.
"""
import hashlib
import importlib.util
import os
import stat
import subprocess
import sys

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", ".room-burn-2026-10-04.py")
_spec = importlib.util.spec_from_file_location("room_burn_install", SCRIPT)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)
INSTALLED = "b4d6ac8"
SHIPPED = subprocess.run(["git", "log", "-n1", "--format=%H", conftest.HISTORY_REF, "--", "rig/.room-burn-2026-10-04.py"],
                         cwd=conftest.REPO_ROOT, capture_output=True, text=True).stdout.strip()
BAK = ".bak-room-burn-2026-10-04"
REPO_PATH = {"/usr/local/bin/review-server": "devtools-stacks/host-scripts/review-server",
             "/usr/local/share/review-panel/cards.js": "devtools-stacks/review-panel/cards.js"}


def _md5_at(ref, live):
    return hashlib.md5(conftest.git_show("%s:%s" % (ref, REPO_PATH[live])).encode("utf-8")).hexdigest()


def _run(root, *args):
    return subprocess.run([sys.executable, SCRIPT, "--root", str(root)] + list(args), capture_output=True, text=True)


def _md5(path):
    with open(path, "rb") as handle:
        return hashlib.md5(handle.read()).hexdigest()


def _live_tree(root, rigcore=True):
    for live, before, _after, _hunks in script.ENTRIES:
        path = str(root) + live
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(conftest.git_show("%s:%s" % (INSTALLED, REPO_PATH[live])))
        os.chmod(path, 0o755)
        assert _md5(path) == before
    if rigcore:
        path = str(root) + script.ROOMBURN
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w").close()


def test_the_entries_are_the_files_of_b4d6ac8_and_of_the_commit_that_carries_the_script():
    assert {e[0] for e in script.ENTRIES} == set(REPO_PATH)
    assert SHIPPED, "the script is committed together with the files it installs"
    for live, before, after, _hunks in script.ENTRIES:
        assert before == _md5_at(INSTALLED, live) and after == _md5_at(SHIPPED, live), live
        assert before != after


def test_check_changes_nothing_and_apply_installs_keeps_backups_and_is_idempotent(tmp_path):
    _live_tree(tmp_path)
    before = {e[0]: _md5(str(tmp_path) + e[0]) for e in script.ENTRIES}
    out = _run(tmp_path)
    assert out.returncode == 0 and out.stdout.count("would be replaced") == 2, out.stdout + out.stderr
    assert {p: _md5(str(tmp_path) + p) for p in before} == before
    out = _run(tmp_path, "--apply")
    assert out.returncode == 0 and "installed: every file has the repo's md5" in out.stdout, out.stdout + out.stderr
    for live, old, after, _hunks in script.ENTRIES:
        path = str(tmp_path) + live
        assert _md5(path) == after and _md5(path + BAK) == old, live
        assert os.stat(path).st_mode & stat.S_IXUSR
    again = _run(tmp_path, "--apply")
    assert again.returncode == 0 and "already installed: every file" in again.stdout and "[->]" not in again.stdout
    assert again.stdout.count("[ok]") == 2


def test_a_live_file_that_moved_on_is_drift_and_nothing_is_written(tmp_path):
    _live_tree(tmp_path)
    path = str(tmp_path) + "/usr/local/bin/review-server"
    with open(path, "a", encoding="utf-8", newline="") as handle:
        handle.write("# edited by hand\n")
    other = str(tmp_path) + "/usr/local/share/review-panel/cards.js"
    kept = _md5(other)
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "DRIFT" in out.stdout and "nothing written" in out.stdout, out.stdout
    assert _md5(other) == kept and not os.path.exists(other + BAK) and not os.path.exists(path + BAK)


def test_a_missing_live_file_is_drift_not_a_crash(tmp_path):
    _live_tree(tmp_path)
    os.remove(str(tmp_path) + "/usr/local/share/review-panel/cards.js")
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "cannot read" in out.stdout


def test_nothing_is_written_before_the_rigcore_module_review_server_imports_is_installed(tmp_path):
    _live_tree(tmp_path, rigcore=False)
    kept = {e[0]: _md5(str(tmp_path) + e[0]) for e in script.ENTRIES}
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "install rigcore first" in out.stdout, out.stdout
    assert {p: _md5(str(tmp_path) + p) for p in kept} == kept
    assert _run(tmp_path).returncode == 0, "the check alone does not need it"
