"""project-dir-perms-guard (devtools-stacks/app-host-scripts/), the VM 105 daily normaliser named in
rig-bridge-2026-09-28-a-failed-fast-forward-leaves-half-a-merge-in-the-owners-tree's acceptance 4.

Measured 2026-09-28, by hand, the same day: kontrl had 795 directories missing `o+w`, vicus 314,
components/pie-js 35, @foundation (libs) 15, php-foundation (libs) 2 - every one because 109 writes
the project tree over NFS as a uid mapped differently than whatever created the directory (often
root, from outside 109 entirely). A fast-forward merge (`git_finish_branch()` in bridge.py,
`move_task_file_committed()` in review-server) then fails part-way through with `Permission denied` -
this script is what "nothing re-checks it" (the task's own evidence) stops being true.

Run as a real subprocess (never imported directly): the script calls its own `main()` unconditionally
at module scope, the same convention `shared-perms-guard` already uses, so importing it would run a
real filesystem sweep at collection time - a real risk this file avoids the same way
`test_git_finish_branch_safe_merge.py` avoids stubbing git: exercise the real thing, safely contained.
"""
import os
import stat
import subprocess
import sys

import pytest

import conftest

SCRIPT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "devtools-stacks", "app-host-scripts", "project-dir-perms-guard")


def _mode(path):
    return stat.S_IMODE(os.lstat(path).st_mode)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits only, not NTFS")
def test_fixes_directories_missing_o_plus_rwx_and_skips_the_named_trees(tmp_path, monkeypatch):
    project = tmp_path / "kontrl"
    good = project / "app"
    locked = project / "resources" / "views"
    skipped_nm = project / "node_modules" / "leftpad"
    skipped_vendor = project / "vendor" / "some-pkg"
    skipped_git = project / ".git" / "objects"
    skipped_debris = project / ".debris" / "old"
    for d in (good, locked, skipped_nm, skipped_vendor, skipped_git, skipped_debris):
        d.mkdir(parents=True)

    project.chmod(0o755)
    (project / "resources").chmod(0o777)  # the intermediate directory - already fine, untouched, so
                                           # the only two real fixes below are unambiguous
    good.chmod(0o777)                 # already fine - must not be reported as fixed
    locked.chmod(0o750)               # missing o+w and o+x - must be fixed to o+rwx
    for d in (skipped_nm, skipped_vendor, skipped_git, skipped_debris):
        d.chmod(0o750)                # inside a skipped tree - must be left exactly alone
    (project / "node_modules").chmod(0o750)
    (project / "vendor").chmod(0o750)
    (project / ".git").chmod(0o750)
    (project / ".debris").chmod(0o750)

    conf = tmp_path / "project-dir-perms-guard.conf"
    conf.write_text(str(project) + "\n", encoding="utf-8")

    env = dict(os.environ)
    # the script's own CONF constant is a hardcoded absolute path (`/etc/...`), matching
    # `shared-perms-guard`'s own convention - so a test patches it by editing a private copy of the
    # source with the constant redirected, rather than pretending the script reads an env var it does
    # not define. `conftest.py`'s `_load_module_from_path` pattern already does the same kind of
    # source-level substitution for other scripts under test.
    source = open(SCRIPT, encoding="utf-8").read()
    patched_source = source.replace(
        'CONF = "/etc/project-dir-perms-guard.conf"',
        "CONF = %r" % str(conf))
    assert patched_source != source, "expected to find and replace the CONF constant"
    patched_path = tmp_path / "project-dir-perms-guard-patched.py"
    patched_path.write_text(patched_source, encoding="utf-8")

    result = subprocess.run([sys.executable, str(patched_path)], capture_output=True, text=True, timeout=60,
                            env=dict(os.environ, SLOTENV_LIB=conftest.host_lib(tmp_path)))
    assert result.returncode == 0, result.stderr

    assert _mode(good) == 0o777, "an already-o+rwx directory must not be touched"
    assert _mode(locked) & stat.S_IRWXO == stat.S_IRWXO, "the locked directory must now be o+rwx"
    assert _mode(project) & stat.S_IRWXO == stat.S_IRWXO, "the project root itself must be fixed too"
    for d in (skipped_nm, skipped_vendor, skipped_git, skipped_debris):
        assert _mode(d) == 0o750, "a directory inside a skipped tree must be left exactly alone: %s" % d
    for name in ("node_modules", "vendor", ".git", ".debris"):
        assert _mode(project / name) == 0o750, "the skipped tree's own top directory must be left alone too"

    assert "каталогів виправлено: 2" in result.stdout, result.stdout  # project root + `locked`


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits only, not NTFS")
def test_a_clean_tree_reports_zero_and_changes_nothing(tmp_path):
    project = tmp_path / "vicus"
    d = project / "app" / "models"
    d.mkdir(parents=True)
    project.chmod(0o777)
    (project / "app").chmod(0o777)
    d.chmod(0o777)
    before = {p: _mode(p) for p in (project, project / "app", d)}

    conf = tmp_path / "conf.txt"
    conf.write_text(str(project) + "\n", encoding="utf-8")
    source = open(SCRIPT, encoding="utf-8").read()
    patched_source = source.replace(
        'CONF = "/etc/project-dir-perms-guard.conf"', "CONF = %r" % str(conf))
    patched_path = tmp_path / "patched.py"
    patched_path.write_text(patched_source, encoding="utf-8")

    result = subprocess.run([sys.executable, str(patched_path)], capture_output=True, text=True, timeout=60,
                            env=dict(os.environ, SLOTENV_LIB=conftest.host_lib(tmp_path)))
    assert result.returncode == 0, result.stderr
    assert "каталогів виправлено: 0" in result.stdout, result.stdout
    for p, mode in before.items():
        assert _mode(p) == mode
