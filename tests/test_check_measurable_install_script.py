"""rig/.check-measurable-before-dispatch-2026-10-04.py: the idempotent install of the pre-dispatch check rule on 109.

Three live files: rig-autodispatch, review-server and the panel's Now page. The proof is against commits, not the working tree:
every entry's "before" md5 is the file as committed in d45591c (what was live, measured with md5sum on 109 on 2026-10-04), every
"after" md5 is the file as committed in the commit that carries the script. The check writes nothing, `--apply` produces exactly
those files and keeps a backup of each, a second run says "already installed", and a live file that moved on is drift: nothing
at all is written. The rigcore half (`rigcore.onbase` is new) goes through rig-core/install, first.
"""
import hashlib
import importlib.util
import os
import stat
import subprocess
import sys

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", ".check-measurable-before-dispatch-2026-10-04.py")
_spec = importlib.util.spec_from_file_location("check_measurable_install", SCRIPT)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)
INSTALLED = "d45591c"
SHIPPED = subprocess.run(["git", "log", "-n1", "--format=%H", conftest.HISTORY_REF, "--", "rig/.check-measurable-before-dispatch-2026-10-04.py"],
                         cwd=conftest.REPO_ROOT, capture_output=True, text=True).stdout.strip()
BAK = ".bak-check-measurable-before-dispatch-2026-10-04"
LIVE = {"/usr/local/bin/rig-autodispatch": "devtools-stacks/host-scripts/rig-autodispatch",
        "/usr/local/bin/review-server": "devtools-stacks/host-scripts/review-server",
        "/usr/local/share/review-panel/pages/now.html": "devtools-stacks/review-panel/pages/now.html"}


def _md5_at(ref, live):
    return hashlib.md5(conftest.git_show("%s:%s" % (ref, LIVE[live])).encode("utf-8")).hexdigest()


def _run(root, *args):
    return subprocess.run([sys.executable, SCRIPT, "--host", "devtools", "--root", str(root)] + list(args),
                          capture_output=True, text=True)


def _md5(path):
    with open(path, "rb") as handle:
        return hashlib.md5(handle.read()).hexdigest()


def _live_tree(root):
    for live, before, _after, _key in script.ENTRIES["devtools"]:
        path = str(root) + live
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(conftest.git_show("%s:%s" % (INSTALLED, LIVE[live])))
        os.chmod(path, 0o755)
        assert _md5(path) == before


def test_the_entries_are_the_files_of_d45591c_and_of_the_commit_that_carries_the_script():
    assert {e[0] for e in script.ENTRIES["devtools"]} == set(LIVE)
    assert SHIPPED, "the script is committed together with the files it installs"
    for live, before, after, _key in script.ENTRIES["devtools"]:
        assert before == _md5_at(INSTALLED, live) and after == _md5_at(SHIPPED, live), live
        assert before != after, "an entry that changes nothing does not belong in the script: " + live


def test_check_changes_nothing_and_apply_installs_keeps_backups_and_is_idempotent(tmp_path):
    entries = script.ENTRIES["devtools"]
    _live_tree(tmp_path)
    before = {e[0]: _md5(str(tmp_path) + e[0]) for e in entries}
    out = _run(tmp_path)
    assert out.returncode == 0 and out.stdout.count("would be replaced") == len(entries), out.stdout + out.stderr
    assert {p: _md5(str(tmp_path) + p) for p in before} == before
    out = _run(tmp_path, "--apply")
    assert out.returncode == 0 and "installed: every file has the repo's md5" in out.stdout, out.stdout + out.stderr
    for live, old, after, _key in entries:
        path = str(tmp_path) + live
        assert _md5(path) == after and _md5(path + BAK) == old, live
        assert os.stat(path).st_mode & stat.S_IXUSR, "the scripts stay executable: " + live
    again = _run(tmp_path, "--apply")
    assert again.returncode == 0 and "already installed: every file" in again.stdout and "[->]" not in again.stdout
    assert again.stdout.count("[ok]") == len(entries)


def test_a_live_file_that_moved_on_is_drift_and_nothing_is_written(tmp_path):
    _live_tree(tmp_path)
    path = str(tmp_path) + "/usr/local/bin/review-server"
    with open(path, "a", encoding="utf-8", newline="") as handle:
        handle.write("# edited by hand\n")
    other = str(tmp_path) + "/usr/local/bin/rig-autodispatch"
    kept = _md5(other)
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "DRIFT" in out.stdout and "nothing written" in out.stdout, out.stdout
    assert _md5(other) == kept and not os.path.exists(other + BAK) and not os.path.exists(path + BAK)


def test_an_anchor_that_no_longer_matches_once_is_drift_not_a_half_install(tmp_path):
    _live_tree(tmp_path)
    page = str(tmp_path) + "/usr/local/share/review-panel/pages/now.html"
    with open(page, "w", encoding="utf-8", newline="") as handle:
        handle.write("<html>a different page with the same name</html>\n")
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "DRIFT" in out.stdout and "nothing written" in out.stdout
    assert not any(os.path.exists(str(tmp_path) + e[0] + BAK) for e in script.ENTRIES["devtools"])


def test_a_missing_live_file_is_drift_not_a_crash(tmp_path):
    _live_tree(tmp_path)
    os.remove(str(tmp_path) + "/usr/local/bin/rig-autodispatch")
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "cannot read" in out.stdout
