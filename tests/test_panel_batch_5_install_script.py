"""rig/.panel-batch-5-2026-10-04.py: the idempotent install of panel batch 5 over what e8f9936 left on 109.

The proof is against commits, not the working tree: every entry's "before" md5 is the file as committed in e8f9936 (what is
installed on LXC 109, measured with md5sum on 2026-10-04), every "after" md5 is the file as committed in the commit that carries
the script (the files and their installer travel together). The check writes nothing, `--apply` produces exactly those files and
keeps a backup of each, a second run says "already installed", and a live file that moved on is drift: nothing at all is written.
The rigcore half goes through rig-core/install, first.
"""
import hashlib
import importlib.util
import os
import stat
import subprocess
import sys

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", ".panel-batch-5-2026-10-04.py")
_spec = importlib.util.spec_from_file_location("panel_batch_5_install", SCRIPT)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)
SHARE = "/usr/local/share/review-panel/"
INSTALLED = "e8f9936"
SHIPPED = subprocess.run(["git", "log", "-n1", "--format=%H", conftest.HISTORY_REF, "--", "rig/.panel-batch-5-2026-10-04.py"], cwd=conftest.REPO_ROOT,
                         capture_output=True, text=True).stdout.strip()
BAK = ".bak-panel-batch-5-2026-10-04"
AUTODISPATCH = "/usr/local/bin/rig-autodispatch"
REVIEW_SERVER = "/usr/local/bin/review-server"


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
        path = str(root) + live
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(conftest.git_show("%s:%s" % (INSTALLED, _repo(live))))
        assert _md5(path) == before
    for live in (AUTODISPATCH, REVIEW_SERVER):
        os.chmod(str(root) + live, 0o755)


def test_the_entries_are_the_files_of_e8f9936_and_of_the_commit_that_carries_the_script():
    assert {e[0] for e in script.ENTRIES} == {SHARE + n for n in (
        "panel.js", "cards.js", "review.js", "review.css", "panel.css", "pages/now.html", "pages/task.html", "pages/projects.html",
        "pages/providers.html")} | {AUTODISPATCH, REVIEW_SERVER}
    assert SHIPPED, "the script is committed together with the files it installs"
    for live, before, after, _key, _kind in script.ENTRIES:
        assert before == _md5_at(INSTALLED, live) and after == _md5_at(SHIPPED, live), live
        assert before != after, "an entry that changes nothing does not belong in the script: " + live


def test_check_changes_nothing_and_apply_installs_keeps_backups_and_is_idempotent(tmp_path):
    _live_tree(tmp_path)
    before = {e[0]: _md5(str(tmp_path) + e[0]) for e in script.ENTRIES}
    out = _run(tmp_path)
    assert out.returncode == 0 and out.stdout.count("would be replaced") == len(script.ENTRIES), out.stdout + out.stderr
    assert {p: _md5(str(tmp_path) + p) for p in before} == before
    out = _run(tmp_path, "--apply")
    assert out.returncode == 0 and "installed: every file has the repo's md5" in out.stdout, out.stdout + out.stderr
    for live, old, after, _key, _kind in script.ENTRIES:
        path = str(tmp_path) + live
        assert _md5(path) == after and _md5(path + BAK) == old, live
    for live in (AUTODISPATCH, REVIEW_SERVER):
        assert os.stat(str(tmp_path) + live).st_mode & stat.S_IXUSR, "the scripts stay executable: " + live
    again = _run(tmp_path, "--apply")
    assert again.returncode == 0 and "already installed: every file" in again.stdout and "[->]" not in again.stdout, again.stdout
    assert again.stdout.count("[ok]") == len(script.ENTRIES)


def test_a_live_file_that_moved_on_is_drift_and_nothing_is_written(tmp_path):
    _live_tree(tmp_path)
    with open(str(tmp_path) + SHARE + "cards.js", "a", encoding="utf-8") as handle:
        handle.write("/* a hand edit */\n")
    others = {e[0]: _md5(str(tmp_path) + e[0]) for e in script.ENTRIES if not e[0].endswith("cards.js")}
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "DRIFT" in out.stdout and "nothing written" in out.stdout, out.stdout
    assert {p: _md5(str(tmp_path) + p) for p in others} == others
    assert not os.path.exists(str(tmp_path) + SHARE + "cards.js" + BAK)


def test_a_hand_edited_dispatcher_or_review_server_is_drift_too_and_leaves_no_backup(tmp_path):
    for live in (AUTODISPATCH, REVIEW_SERVER):
        root = tmp_path / live.rsplit("/", 1)[1]
        root.mkdir()
        _live_tree(root)
        path = str(root) + live
        with open(path, "a", encoding="utf-8", newline="") as handle:
            handle.write("# edited by hand\n")
        out = _run(root, "--apply")
        assert out.returncode == 1 and "DRIFT" in out.stdout and not os.path.exists(path + BAK), live


def test_an_anchor_that_no_longer_matches_once_is_drift_not_a_half_install(tmp_path):
    _live_tree(tmp_path)
    path = str(tmp_path) + SHARE + "panel.css"
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write("/* a different file with the same name */\n")
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "DRIFT" in out.stdout and "nothing written" in out.stdout
    assert not any(os.path.exists(str(tmp_path) + e[0] + BAK) for e in script.ENTRIES)


def test_a_missing_live_file_is_drift_not_a_crash(tmp_path):
    _live_tree(tmp_path)
    os.remove(str(tmp_path) + SHARE + "pages/task.html")
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "cannot read" in out.stdout
