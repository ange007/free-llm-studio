"""Tier 1: `rig/test-slots-clean-up-after-themselves-devtools.py` - the install of the slot sweep (slotenv.py, rig-test-env, the rig-worktree-gc
service and timer on 109) and of the storage guard's slot line (on the hypervisor).

The 'from' md5 of each file is the live file's (measured on the host on 2026-10-05); for slotenv.py, the units and the guard it must equal the
file as committed at BASE (origin/main), for rig-test-env the BASE file without the tier "1b" choice the live one lacks. The 'to' md5 must equal the
file as committed in the commit that carries the script. The live files are stood in for under a tmp `--root`; nothing here touches a host.
"""
import hashlib
import importlib.util
import os
import stat
import subprocess
import sys

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "test-slots-clean-up-after-themselves-devtools.py")
SLUG = "slot-gc"


def _module():
    spec = importlib.util.spec_from_file_location("t_slot_gc_install", SCRIPT)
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


def _live_before(module, repo):
    """What the live file is: origin/main at BASE, except rig-test-env which lacks the tier 1b choice."""
    data = _show(module.BASE, repo)
    if repo.endswith("/rig-test-env"):
        data = data.replace(b'choices=["1", "1b", "2", "3", "4", "all"]', b'choices=["1", "2", "3", "4", "all"]')
    return data


def _md5(data):
    return hashlib.md5(data).hexdigest()


def _tree(tmp_path, host="devtools"):
    module = _module()
    for repo, live, _before, _after, _py in module.FILES[host]:
        target = tmp_path / live.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_live_before(module, repo))
        os.chmod(str(target), 0o755 if _py else 0o644)
    return module


def _run(tmp_path, *extra):
    return subprocess.run([sys.executable, SCRIPT, "--root", str(tmp_path)] + list(extra), capture_output=True, text=True)


def _snapshot(tmp_path):
    return {str(p.relative_to(tmp_path)): p.read_bytes() for p in sorted(tmp_path.rglob("*")) if p.is_file()}


def test_the_from_md5s_are_the_live_files_and_the_to_md5s_are_the_committed_ones():
    module, shipped = _module(), _shipped()
    for host, files in module.FILES.items():
        for repo, _live, before, after, _py in files:
            assert _md5(_live_before(module, repo)) == before, repo
            committed = _show(shipped, repo) if shipped else open(os.path.join(conftest.REPO_ROOT, repo), "rb").read()
            assert _md5(committed) == after, "%s (%s) is not the file this script installs" % (repo, host)


def test_the_live_rig_test_env_differs_from_origin_main_only_by_the_tier_1b_choice():
    module = _module()
    repo = "devtools-stacks/app-host-scripts/rig-test-env"
    based = _show(module.BASE, repo)
    assert based != _live_before(module, repo)
    assert based.replace(b'"1b", ', b"") == _live_before(module, repo)


@pytest.mark.parametrize("host", ["devtools", "hypervisor"])
def test_without_apply_nothing_is_written(tmp_path, host):
    _tree(tmp_path, host)
    before = _snapshot(tmp_path)
    done = _run(tmp_path, "--host", host)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "would be patched" in done.stdout and "add --apply" in done.stdout
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("host", ["devtools", "hypervisor"])
def test_apply_installs_the_repo_files_keeps_a_backup_and_the_mode(tmp_path, host):
    module = _tree(tmp_path, host)
    before = _snapshot(tmp_path)
    done = _run(tmp_path, "--host", host, "--apply")
    assert done.returncode == 0, done.stdout + done.stderr
    for _repo, live, old, new, is_py in module.FILES[host]:
        path = tmp_path / live.lstrip("/")
        assert _md5(path.read_bytes()) == new
        backup = tmp_path / (live.lstrip("/") + ".bak-" + SLUG)
        assert backup.read_bytes() == before[live.lstrip("/")] and _md5(backup.read_bytes()) == old
        assert stat.S_IMODE(os.stat(str(path)).st_mode) == (0o755 if is_py else 0o644)


def test_a_second_run_says_already_installed_and_writes_nothing(tmp_path):
    _tree(tmp_path)
    assert _run(tmp_path, "--apply").returncode == 0
    after_first = _snapshot(tmp_path)
    done = _run(tmp_path, "--apply")
    assert done.returncode == 0
    assert "already installed" in done.stdout
    assert _snapshot(tmp_path) == after_first


def test_the_library_is_written_before_the_tool_that_calls_it():
    module = _module()
    order = [live for _repo, live, _b, _a, _p in module.FILES["devtools"]]
    assert order.index("/usr/local/lib/slotenv.py") < order.index("/usr/local/bin/rig-test-env")


def test_a_drifted_file_writes_nothing_at_all(tmp_path):
    module = _tree(tmp_path)
    drifted = tmp_path / module.FILES["devtools"][1][1].lstrip("/")
    drifted.write_bytes(drifted.read_bytes() + b"# somebody else's edit\n")
    before = _snapshot(tmp_path)
    done = _run(tmp_path, "--apply")
    assert done.returncode == 1
    assert "DRIFT" in done.stdout and "nothing written" in done.stdout
    assert _snapshot(tmp_path) == before


def test_a_missing_file_is_drift_not_a_crash(tmp_path):
    module = _tree(tmp_path)
    os.remove(str(tmp_path / module.FILES["devtools"][0][1].lstrip("/")))
    done = _run(tmp_path, "--apply")
    assert done.returncode == 1 and "does not exist" in done.stdout


def test_rollback_restores_every_file_byte_for_byte(tmp_path):
    _tree(tmp_path)
    before = {k: v for k, v in _snapshot(tmp_path).items()}
    assert _run(tmp_path, "--apply").returncode == 0
    dry = _run(tmp_path, "--rollback")
    assert "would restore the backup" in dry.stdout
    done = _run(tmp_path, "--rollback", "--apply")
    assert done.returncode == 0 and "Rolled back" in done.stdout
    restored = {k: v for k, v in _snapshot(tmp_path).items() if not k.endswith(".bak-" + SLUG)}
    assert restored == before


def test_the_script_says_a_slot_a_run_holds_is_not_removed():
    text = open(SCRIPT, encoding="utf-8").read()
    assert "free-llm-rig__refactor" in text and "refactor-t1" in text and "holds" in text
