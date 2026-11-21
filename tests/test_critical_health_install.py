"""Tier 1: the three `rig/critical-notices-and-daily-health-<host>.py` installs (hypervisor, gateway, devtools).

The 'from' md5 of each file is the live file's (measured 2026-10-05 on serv1, 104 and 109; it equals origin/main at BASE); the 'to' md5 equals the file as
committed with the script. Live files are stood in for under a tmp `--root`; nothing here touches a host. The BASE comparison skips when the commit is not
in this checkout (a slot loaded from a tar has no history).
"""
import glob
import hashlib
import importlib.util
import os
import subprocess

import pytest

import conftest

HOSTS = ("hypervisor", "gateway", "devtools")


def _path(host):
    """The script is in rig/ until it is applied and archived under rig/applied/<month>/ (rig/applied/INDEX.tsv); either place is the script."""
    name = "critical-notices-and-daily-health-%s.py" % host
    live = os.path.join(conftest.REPO_ROOT, "rig", name)
    if os.path.exists(live):
        return live
    found = sorted(glob.glob(os.path.join(conftest.REPO_ROOT, "rig", "applied", "*", name)))
    return found[-1] if found else live


def _module(host):
    spec = importlib.util.spec_from_file_location("t_critical_health_" + host, _path(host))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _md5(data):
    return hashlib.md5(data).hexdigest()


def _base(module, repo):
    done = subprocess.run(["git", "show", "%s:%s" % (module.BASE, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
    if done.returncode != 0:
        pytest.skip("commit %s is not in this checkout" % module.BASE)
    return done.stdout


def _tree(tmp_path, module):
    """The live files as the script expects to find them: the BASE text of every file that is not new."""
    for repo, live, before, _after, _py in module.FILES:
        if before is None:
            continue
        target = tmp_path / live.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_base(module, repo))
        target.chmod(0o755)


def _run(host, tmp_path, *args):
    return subprocess.run(["python3", _path(host), "--root", str(tmp_path)] + list(args), capture_output=True, text=True)


def _as_committed_with_the_script(host, repo):
    """The file as the commit that added the script had it: a later change to the same file (a newer install) must not break this one."""
    first = subprocess.run(["git", "log", "--diff-filter=A", "--format=%H", "-1", conftest.HISTORY_REF, "--",
                            "rig/" + os.path.basename(_path(host))],     # the script was added under rig/; archiving it later is a move, not its commit
                           cwd=conftest.REPO_ROOT, capture_output=True, text=True).stdout.strip()
    done = subprocess.run(["git", "show", "%s:%s" % (first, repo)], cwd=conftest.REPO_ROOT, capture_output=True) if first else None
    if done is None or done.returncode != 0:
        with open(os.path.join(conftest.REPO_ROOT, repo), "rb") as handle:      # no history (a slot loaded from a tar)
            return handle.read()
    return done.stdout


@pytest.mark.parametrize("host", HOSTS)
def test_the_to_md5_is_the_committed_file_and_the_from_md5_is_the_base_file(host):
    module = _module(host)
    for repo, _live, before, after, _py in module.FILES:
        # the file as committed with the script, or the text the script carries itself: the 2026-10-26 rename edited the carried text (and
        # its 'to' md5) in place, so for that script the committed first copy is no longer the one it installs
        embedded = (getattr(module, "NEW", {}).get(repo) or "").encode("utf-8")
        assert after in (_md5(_as_committed_with_the_script(host, repo)), _md5(embedded)), repo
        if before is not None:
            assert _md5(_base(module, repo)) == before, repo


@pytest.mark.parametrize("host", HOSTS)
def test_without_apply_nothing_is_written(host, tmp_path):
    module = _module(host)
    _tree(tmp_path, module)
    done = _run(host, tmp_path)
    assert done.returncode == 0 and "nothing was written" in done.stdout, done.stdout + done.stderr
    for repo, live, before, _after, _py in module.FILES:
        target = tmp_path / live.lstrip("/")
        assert (_md5(target.read_bytes()) == before) if before else (not target.exists())


@pytest.mark.parametrize("host", HOSTS)
def test_apply_installs_the_committed_files_then_says_already_installed_and_rollback_restores(host, tmp_path):
    module = _module(host)
    _tree(tmp_path, module)
    first = _run(host, tmp_path, "--apply")
    assert first.returncode == 0, first.stdout + first.stderr
    for repo, live, _before, after, _py in module.FILES:
        assert _md5((tmp_path / live.lstrip("/")).read_bytes()) == after, repo
    second = _run(host, tmp_path, "--apply")
    assert second.returncode == 0 and "already installed" in second.stdout
    back = _run(host, tmp_path, "--rollback", "--apply")
    assert back.returncode == 0, back.stdout + back.stderr
    for repo, live, before, _after, _py in module.FILES:
        target = tmp_path / live.lstrip("/")
        assert (_md5(target.read_bytes()) == before) if before else (not target.exists()), repo


@pytest.mark.parametrize("host", HOSTS)
def test_a_live_file_that_moved_on_stops_the_install_and_nothing_is_written(host, tmp_path):
    module = _module(host)
    _tree(tmp_path, module)
    repo, live, _before, _after, _py = next(row for row in module.FILES if row[2] is not None)
    drifted = tmp_path / live.lstrip("/")
    drifted.write_bytes(drifted.read_bytes() + b"\n# somebody else's edit\n")
    done = _run(host, tmp_path, "--apply")
    assert done.returncode == 1 and "DRIFT" in done.stdout and "nothing written" in done.stdout
    for other_repo, other_live, other_before, _a, _p in module.FILES:
        if other_before is not None and other_live != live:
            assert _md5((tmp_path / other_live.lstrip("/")).read_bytes()) == other_before
