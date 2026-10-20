"""Tier 1: `rig/bash-events-are-pruned-daily-devtools.py` - the install of the daily `bash_events` prune in `rig-worktree-gc` on 109.

The 'from' md5 is the live file's (measured on the host on 2026-10-05) and must equal the file as committed at BASE (origin/main); the 'to' md5
must equal the file as committed in the commit that carries the script. The live file is stood in for under a tmp `--root`; nothing here touches a host.
"""
import hashlib
import importlib.util
import os
import stat
import subprocess
import sys

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "bash-events-are-pruned-daily-devtools.py")
SLUG = "bash-events"


def _module():
    spec = importlib.util.spec_from_file_location("t_bash_events_install", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git(*args):
    return subprocess.run(["git"] + list(args), cwd=conftest.REPO_ROOT, capture_output=True)


def _shipped():
    return _git("log", "-n1", "--format=%H", "--", "rig/" + os.path.basename(SCRIPT)).stdout.decode().strip()


def _show(ref, repo):
    done = _git("show", "%s:%s" % (ref, repo))
    if done.returncode != 0:
        pytest.skip("commit %s is not in this checkout" % ref)
    return done.stdout


def _md5(data):
    return hashlib.md5(data).hexdigest()


def _tree(tmp_path):
    module = _module()
    for repo, live, _before, _after, _py in module.FILES:
        target = tmp_path / live.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_show(module.BASE, repo))
        os.chmod(str(target), 0o755)
    return module


def _run(tmp_path, *extra):
    return subprocess.run([sys.executable, SCRIPT, "--root", str(tmp_path)] + list(extra), capture_output=True, text=True)


def _snapshot(tmp_path):
    return {str(p.relative_to(tmp_path)): p.read_bytes() for p in sorted(tmp_path.rglob("*")) if p.is_file()}


def test_the_from_md5_is_the_live_file_and_the_to_md5_is_the_committed_one():
    module, shipped = _module(), _shipped()
    for repo, _live, before, after, _py in module.FILES:
        assert _md5(_show(module.BASE, repo)) == before, repo
        committed = _show(shipped, repo) if shipped else open(os.path.join(conftest.REPO_ROOT, repo), "rb").read()
        assert _md5(committed) == after, "%s is not the file this script installs" % repo


def test_without_apply_nothing_is_written(tmp_path):
    _tree(tmp_path)
    before = _snapshot(tmp_path)
    done = _run(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "would be patched" in done.stdout and "add --apply" in done.stdout
    assert _snapshot(tmp_path) == before


def test_apply_installs_the_repo_file_keeps_a_backup_and_the_mode(tmp_path):
    module = _tree(tmp_path)
    before = _snapshot(tmp_path)
    done = _run(tmp_path, "--apply")
    assert done.returncode == 0, done.stdout + done.stderr
    for _repo, live, old, new, _py in module.FILES:
        path = tmp_path / live.lstrip("/")
        assert _md5(path.read_bytes()) == new
        backup = tmp_path / (live.lstrip("/") + ".bak-" + SLUG)
        assert backup.read_bytes() == before[live.lstrip("/")] and _md5(backup.read_bytes()) == old
        assert stat.S_IMODE(os.stat(str(path)).st_mode) == 0o755


def test_a_second_run_says_already_installed_and_writes_nothing(tmp_path):
    _tree(tmp_path)
    assert _run(tmp_path, "--apply").returncode == 0
    after_first = _snapshot(tmp_path)
    done = _run(tmp_path, "--apply")
    assert done.returncode == 0
    assert "already installed" in done.stdout
    assert _snapshot(tmp_path) == after_first


def test_a_drifted_file_writes_nothing_at_all(tmp_path):
    module = _tree(tmp_path)
    drifted = tmp_path / module.FILES[0][1].lstrip("/")
    drifted.write_bytes(drifted.read_bytes() + b"# somebody else's edit\n")
    before = _snapshot(tmp_path)
    done = _run(tmp_path, "--apply")
    assert done.returncode == 1
    assert "DRIFT" in done.stdout and "nothing written" in done.stdout
    assert _snapshot(tmp_path) == before


def test_a_missing_file_is_drift_not_a_crash(tmp_path):
    module = _tree(tmp_path)
    os.remove(str(tmp_path / module.FILES[0][1].lstrip("/")))
    done = _run(tmp_path, "--apply")
    assert done.returncode == 1 and "does not exist" in done.stdout


def test_rollback_restores_the_file_byte_for_byte(tmp_path):
    _tree(tmp_path)
    before = _snapshot(tmp_path)
    assert _run(tmp_path, "--apply").returncode == 0
    dry = _run(tmp_path, "--rollback")
    assert "would restore the backup" in dry.stdout
    done = _run(tmp_path, "--rollback", "--apply")
    assert done.returncode == 0
    restored = {k: v for k, v in _snapshot(tmp_path).items() if not k.endswith(".bak-" + SLUG)}
    assert restored == before
