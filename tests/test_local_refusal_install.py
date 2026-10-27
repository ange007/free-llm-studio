"""Tier 1: `rig/a-local-model-the-host-cannot-load-is-not-placed-gateway.py`, the install script of the local-refusal change (LXC 104).

The 'from' md5 of each file is the live file's (measured with md5sum on the gateway on 2026-10-05) and must equal the file as committed at the script's
BASE (origin/main); the 'to' md5 must equal the repo's file now. The live files are stood in for by `git show BASE:path` under a tmp `--root`; nothing
here touches a host.
"""
import fcntl
import hashlib
import importlib.util
import os
import subprocess
import sys

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "a-local-model-the-host-cannot-load-is-not-placed-gateway.py")
SUPERSEDED = {"devtools-stacks/litellm/model-plan", "devtools-stacks/litellm/provider-state"}


def _module():
    spec = importlib.util.spec_from_file_location("t_local_refusal_install", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _show(ref, repo):
    done = subprocess.run(["git", "show", "%s:%s" % (ref, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
    if done.returncode != 0:
        pytest.skip("commit %s is not in this checkout" % ref)
    return done.stdout


def _md5(data):
    return hashlib.md5(data).hexdigest()


def _tree(tmp_path):
    module = _module()
    for repo, (live, _before, _after, _py) in module.FILES.items():
        target = tmp_path / live.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_show(module.BASE, repo))
        os.chmod(str(target), 0o644 if repo.endswith(".py") else 0o755)
    return module


def _run(tmp_path, *extra):
    return subprocess.run([sys.executable, SCRIPT, "--root", str(tmp_path)] + list(extra), capture_output=True, text=True)


def _snapshot(tmp_path):
    return {str(p.relative_to(tmp_path)): p.read_bytes() for p in sorted(tmp_path.rglob("*"))
            if p.is_file() and p.relative_to(tmp_path).parts[0] != "run"}


def test_the_from_md5_is_origin_main_and_the_to_md5_is_the_repos_file():
    module = _module()
    for repo, (_live, before, after, _py) in module.FILES.items():
        assert _md5(_show(module.BASE, repo)) == before, repo
        if repo in SUPERSEDED:       # rig/quota-one-state-gateway.py installs a newer version of these; its 'from' md5 is this 'after'
            continue
        path = os.path.join(conftest.REPO_ROOT, repo)
        if not os.path.exists(path):  # moved into core/ (the pinned gateway): the file this script installed is not in the tree any more
            continue
        assert _md5(open(path, "rb").read()) == after, repo


def test_without_apply_nothing_is_written(tmp_path):
    _tree(tmp_path)
    before = _snapshot(tmp_path)
    done = _run(tmp_path)
    assert done.returncode == 0 and "nothing was written" in done.stdout, done.stdout + done.stderr
    assert _snapshot(tmp_path) == before


def test_apply_installs_the_repos_files_keeps_a_backup_and_a_second_run_says_so(tmp_path):
    module = _tree(tmp_path)
    original = _snapshot(tmp_path)
    done = _run(tmp_path, "--apply")
    assert done.returncode == 0, done.stdout + done.stderr
    for repo, (live, before, after, _py) in module.FILES.items():
        path = tmp_path / live.lstrip("/")
        assert _md5(path.read_bytes()) == after
        assert _md5((tmp_path / (live.lstrip("/") + ".bak-" + module.SLUG)).read_bytes()) == before
        assert oct(path.stat().st_mode & 0o777) == oct(0o644 if repo.endswith(".py") else 0o755)
    again = _run(tmp_path, "--apply")
    assert again.returncode == 0 and "already installed" in again.stdout, again.stdout
    assert "would" not in again.stdout and "patched" not in again.stdout
    rolled = _run(tmp_path, "--rollback", "--apply")
    assert rolled.returncode == 0, rolled.stdout + rolled.stderr
    assert {k: v for k, v in _snapshot(tmp_path).items() if ".bak-" not in k} == {k: v for k, v in original.items() if ".bak-" not in k}


def test_a_drifted_file_stops_everything_and_writes_nothing(tmp_path):
    module = _tree(tmp_path)
    drifted = tmp_path / "usr/local/bin/provider-state"
    drifted.write_bytes(drifted.read_bytes() + b"# someone else's unfinished change\n")
    before = _snapshot(tmp_path)
    done = _run(tmp_path, "--apply")
    assert done.returncode == 1 and "DRIFT" in done.stdout and "nothing written" in done.stdout, done.stdout
    assert _snapshot(tmp_path) == before and module.SLUG


def test_apply_waits_for_the_planners_lock_and_gives_up_without_writing(tmp_path):
    _tree(tmp_path)
    lock = tmp_path / "run" / "model-plan.lock"
    lock.parent.mkdir(parents=True)
    held = open(str(lock), "w")
    fcntl.flock(held, fcntl.LOCK_EX)
    before = _snapshot(tmp_path)
    done = subprocess.run([sys.executable, SCRIPT, "--root", str(tmp_path), "--apply"], capture_output=True, text=True,
                          env=dict(os.environ, LOCAL_REFUSAL_LOCK_WAIT="1"))
    held.close()
    assert done.returncode != 0 and "held by a running model-plan" in (done.stdout + done.stderr)
    assert _snapshot(tmp_path) == before
