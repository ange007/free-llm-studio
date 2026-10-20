"""Tier 1: the gateway install script of the planner / quota items of 2026-10-06 (rig/gateway-planner-2026-10-06b-gateway.py, LXC 104).

The live files are stood in for, under a temporary `--root`, by the files of origin/main at the script's BASE (`git show`); the new content is
this checkout. A file the script adds (`free_tier.py`) is absent from the stand-in. Nothing here touches a host.
"""
import hashlib
import importlib.util
import os
import subprocess
import sys

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "gateway-planner-2026-10-06b-gateway.py")
SCRIPT_REL = "rig/" + os.path.basename(SCRIPT)
SLUG = "gateway-planner-2026-10-06b"


def _load():
    spec = importlib.util.spec_from_file_location("t_gateway_planner_install", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _md5(data):
    return hashlib.md5(data).hexdigest()


def _source():
    """The files the script installs: as of the commit that last changed it (conftest.install_source)."""
    return conftest.install_source(SCRIPT_REL, [row[0] for row in _load().ORDER], "TO_MD5_TO_FILL")


def _repo_bytes(repo):
    with open(os.path.join(_source(), *repo.split("/")), "rb") as handle:
        return handle.read().replace(b"\r\n", b"\n")


def _base_bytes(module, repo):
    shown = subprocess.run(["git", "show", "%s:%s" % (module.BASE, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
    if shown.returncode:
        return None
    return shown.stdout.replace(b"\r\n", b"\n")


def _tree(tmp_path):
    module = _load()
    root = str(tmp_path / "live")
    for repo, live, old, _new, mode in module.ORDER:
        if old == module.ABSENT:
            continue
        base = _base_bytes(module, repo)
        if base is None:
            pytest.skip("commit %s is not in this checkout" % module.BASE)
        path = root + live
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(base)
        os.chmod(path, mode)
    return module, root


def _run(*args):
    return subprocess.run([sys.executable, SCRIPT, "--source-dir", _source()] + list(args), capture_output=True, text=True)


def test_the_from_md5s_are_the_files_at_base_and_the_to_md5s_are_this_checkouts():
    module = _load()
    for repo, _live, old, new, _mode in module.ORDER:
        if old == module.ABSENT:
            assert _base_bytes(module, repo) is None, "%s exists at BASE: it is not a new file" % repo
        else:
            base = _base_bytes(module, repo)
            if base is None:
                pytest.skip("commit %s is not in this checkout" % module.BASE)
            assert old == _md5(base), "%s: the 'from' md5 is not origin/main's at %s" % (repo, module.BASE)
        assert new == _md5(_repo_bytes(repo)), "%s: the 'to' md5 is not this checkout's" % repo


def test_a_dry_run_writes_nothing_and_apply_installs_every_file_with_a_first_backup(tmp_path):
    module, root = _tree(tmp_path)
    before = {live: open(root + live, "rb").read() for _r, live, old, _n, _m in module.ORDER if old != module.ABSENT}
    dry = _run("--root", root)
    assert dry.returncode == 0 and "dry run: %d file(s) would be written" % len(module.ORDER) in dry.stdout, dry.stdout + dry.stderr
    assert not os.path.exists(root + "/etc/litellm/free_tier.py")
    done = _run("--root", root, "--apply")
    assert done.returncode == 0, done.stdout + done.stderr
    for repo, live, old, new, mode in module.ORDER:
        assert _md5(open(root + live, "rb").read()) == new
        assert os.stat(root + live).st_mode & 0o777 == mode
        if old != module.ABSENT:
            assert open(root + live + ".bak-" + SLUG, "rb").read() == before[live]
    assert "already installed" in _run("--root", root, "--apply").stdout


def test_a_live_file_at_neither_md5_stops_the_install_with_nothing_written(tmp_path):
    module, root = _tree(tmp_path)
    with open(root + "/usr/local/bin/model-plan", "ab") as handle:
        handle.write(b"# somebody's edit\n")
    stopped = _run("--root", root, "--apply")
    assert stopped.returncode == 2 and "STOP" in stopped.stdout
    assert not os.path.exists(root + "/etc/litellm/quota_gate.py.bak-" + SLUG)
    assert not os.path.exists(root + "/etc/litellm/free_tier.py")


def test_rollback_restores_the_first_backups_and_removes_the_new_file(tmp_path):
    module, root = _tree(tmp_path)
    before = {live: open(root + live, "rb").read() for _r, live, old, _n, _m in module.ORDER if old != module.ABSENT}
    assert _run("--root", root, "--apply").returncode == 0
    assert _run("--root", root, "--rollback").returncode == 0
    assert os.path.exists(root + "/etc/litellm/free_tier.py"), "a dry rollback changes nothing"
    assert _run("--root", root, "--rollback", "--apply").returncode == 0
    assert {live: open(root + live, "rb").read() for live in before} == before
    assert not os.path.exists(root + "/etc/litellm/free_tier.py")
