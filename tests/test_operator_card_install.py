"""Tier 1: `rig/the-test-slot-knobs-leave-the-work-card-devtools.py`, the install of the "Оператор" card on /settings.

The 'from' md5 is the live settings.html (measured 2026-10-05 on 109; it equals origin/main at BASE); the 'to' md5 is the file as committed with the script. The live
file is stood in for under a tmp `--root`; nothing here touches a host. The BASE comparison skips when the commit is not in this checkout.
"""
import hashlib
import importlib.util
import os
import subprocess

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "the-test-slot-knobs-leave-the-work-card-devtools.py")


def _module():
    spec = importlib.util.spec_from_file_location("t_operator_card", SCRIPT)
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
    for repo, live, _before, _after, _py in module.FILES:
        target = tmp_path / live.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_base(module, repo))


def _run(tmp_path, *args):
    return subprocess.run(["python3", SCRIPT, "--root", str(tmp_path)] + list(args), capture_output=True, text=True)


def test_the_to_md5_is_the_committed_file_and_the_from_md5_is_the_base_file():
    module = _module()
    first = subprocess.run(["git", "log", "--diff-filter=A", "--format=%H", "-1", conftest.HISTORY_REF, "--", SCRIPT],
                           cwd=conftest.REPO_ROOT, capture_output=True, text=True).stdout.strip()
    for repo, _live, before, after, _py in module.FILES:
        # as the commit that added the script had it, so a later change to the page does not break this record
        done = subprocess.run(["git", "show", "%s:%s" % (first, repo)], cwd=conftest.REPO_ROOT, capture_output=True) if first else None
        if done is not None and done.returncode == 0:
            committed = done.stdout
        else:
            with open(os.path.join(conftest.REPO_ROOT, repo), "rb") as handle:
                committed = handle.read()
        assert _md5(committed) == after, repo
        assert _md5(_base(module, repo)) == before, repo


def test_without_apply_nothing_is_written(tmp_path):
    module = _module()
    _tree(tmp_path, module)
    done = _run(tmp_path)
    assert done.returncode == 0 and "nothing was written" in done.stdout, done.stdout + done.stderr
    for _repo, live, before, _after, _py in module.FILES:
        assert _md5((tmp_path / live.lstrip("/")).read_bytes()) == before


def test_apply_installs_the_committed_file_then_says_already_installed_and_rollback_restores(tmp_path):
    module = _module()
    _tree(tmp_path, module)
    first = _run(tmp_path, "--apply")
    assert first.returncode == 0, first.stdout + first.stderr
    for repo, live, _before, after, _py in module.FILES:
        target = tmp_path / live.lstrip("/")
        assert _md5(target.read_bytes()) == after, repo
        assert os.path.exists(str(target) + ".bak-" + module.SLUG), "the first backup is kept"
    second = _run(tmp_path, "--apply")
    assert second.returncode == 0 and "already installed" in second.stdout
    back = _run(tmp_path, "--rollback", "--apply")
    assert back.returncode == 0, back.stdout + back.stderr
    for _repo, live, before, _after, _py in module.FILES:
        assert _md5((tmp_path / live.lstrip("/")).read_bytes()) == before


def test_a_live_file_that_moved_on_stops_the_install_and_nothing_is_written(tmp_path):
    module = _module()
    _tree(tmp_path, module)
    live = module.FILES[0][1]
    drifted = tmp_path / live.lstrip("/")
    changed = drifted.read_bytes() + b"\n<!-- somebody else's edit -->\n"
    drifted.write_bytes(changed)
    done = _run(tmp_path, "--apply")
    assert done.returncode == 1 and "DRIFT" in done.stdout and "nothing written" in done.stdout
    assert drifted.read_bytes() == changed
