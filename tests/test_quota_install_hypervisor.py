"""Tier 1: the hypervisor install script of the one quota state (rig/quota-one-state-hypervisor.py). The two live files are
stood in for, under a temporary `--root`, by the files of origin/main at the script's BASE (read with `git show`); the new
content is this checkout. Nothing here touches a host. provider-request-carry has two accepted 'from' md5s: origin/main's and
the live file's, which differs from it (a fixture stands in for the live one - it is not in git)."""
import hashlib
import importlib.util
import os
import subprocess
import sys

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "quota-one-state-hypervisor.py")
TO = "TO_MD5_TO_FILL"
CARRY = "/usr/local/bin/provider-request-carry"


def _module():
    spec = importlib.util.spec_from_file_location("t_quota_install_hypervisor", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _show(ref, repo):
    shown = subprocess.run(["git", "show", "%s:%s" % (ref, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
    return shown.stdout if shown.returncode == 0 else None


def _norm(data):
    return data.replace(b"\r\n", b"\n")


def _md5(data):
    return hashlib.md5(data).hexdigest()


def _source():
    """The files the script installs: as of the commit that last changed it (conftest.install_source)."""
    return conftest.install_source("rig/quota-one-state-hypervisor.py", [row[0] for row in _module().ORDER], TO)


def _put(root, live, data):
    path = root + live
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)
    os.chmod(path, 0o755)


def _tree(tmp_path):
    module = _module()
    root = str(tmp_path / "live")
    for repo, live, accepted, _mode in module.ORDER:
        before = _show(module.BASE, repo)
        if before is None:
            pytest.skip("commit %s is not in this checkout" % module.BASE)
        _put(root, live, _norm(before))
    return module, root


def _snapshot(root):
    out = {}
    for base, _dirs, files in os.walk(root):
        for name in files:
            path = os.path.join(base, name)
            with open(path, "rb") as handle:
                out[path[len(root):]] = (handle.read(), os.stat(path).st_mode & 0o7777)
    return out


def _run(*args):
    return subprocess.run([sys.executable, SCRIPT] + list(args), capture_output=True, text=True)


def _repo_bytes(repo):
    with open(os.path.join(_source(), *repo.split("/")), "rb") as handle:
        return _norm(handle.read())


def test_the_from_md5s_are_the_files_at_base_and_the_carry_accepts_both_states():
    module = _module()
    for repo, _live, accepted, _mode in module.ORDER:
        before = _show(module.BASE, repo)
        if before is None:
            pytest.skip("commit %s is not in this checkout" % module.BASE)
        assert _md5(_norm(before)) in accepted, "%s: the 'from' md5 is not origin/main's at %s" % (repo, module.BASE)
    carry = next(row for row in module.ORDER if row[1] == CARRY)
    assert set(carry[2]) == {"cae4b7281441ec91582ece92905226ce", "9fedd72e86ca89523d3a78cac9817538"}
    push = next(row for row in module.ORDER if row[1].endswith("litellm-usage-push"))
    assert push[2] == ("6cce0ea4e1fc7dc72a91bdb6a722688c",)


def test_a_dry_run_writes_nothing(tmp_path):
    module, root = _tree(tmp_path)
    before = _snapshot(root)
    done = _run("--root", root, "--source-dir", _source())
    assert done.returncode == 0, done.stdout + done.stderr
    assert "nothing was written" in done.stdout and before == _snapshot(root)


def test_apply_installs_keeps_the_first_backup_and_a_second_run_says_already_installed(tmp_path):
    module, root = _tree(tmp_path)
    before = _snapshot(root)
    first = _run("--root", root, "--source-dir", _source(), "--apply")
    assert first.returncode == 0, first.stdout + first.stderr
    assert "BEFORE the gateway one" in first.stdout
    for repo, live, _accepted, _mode in module.ORDER:
        assert _md5(open(root + live, "rb").read()) == _md5(_repo_bytes(repo)), live
        assert open(root + live + ".bak-quota-one-state-hv", "rb").read() == before[live][0], live
        assert os.access(root + live, os.X_OK), "a script keeps its mode"
    stamp = {live: os.stat(root + live).st_mtime_ns for _r, live, _a, _m in module.ORDER}
    second = _run("--root", root, "--source-dir", _source(), "--apply")
    assert second.returncode == 0 and "already installed" in second.stdout and "written" not in second.stdout, second.stdout
    assert stamp == {live: os.stat(root + live).st_mtime_ns for _r, live, _a, _m in module.ORDER}


def test_a_live_file_that_drifted_stops_the_install_with_nothing_written(tmp_path):
    module, root = _tree(tmp_path)
    with open(root + "/usr/local/bin/litellm-usage-push", "ab") as handle:
        handle.write(b"# edited by hand\n")
    before = _snapshot(root)
    done = _run("--root", root, "--source-dir", _source(), "--apply")
    assert done.returncode != 0 and "litellm-usage-push" in (done.stdout + done.stderr) and "nothing written" in (done.stdout + done.stderr)
    assert before == _snapshot(root)


def test_the_live_carry_that_differs_from_the_repo_installs(tmp_path):
    """The live provider-request-carry (md5 cae4b728...) is not in git: a fixture whose md5 is put in the table stands in."""
    module, root = _tree(tmp_path)
    live_copy = b"#!/bin/bash\n# the live carry, which differs from origin/main\nexit 0\n"
    _put(root, CARRY, live_copy)
    patched = os.path.join(str(tmp_path), "patched.py")
    with open(SCRIPT, "r", encoding="utf-8") as handle:
        text = handle.read().replace("cae4b7281441ec91582ece92905226ce", _md5(live_copy))
    with open(patched, "w", encoding="utf-8") as handle:
        handle.write(text)
    done = subprocess.run([sys.executable, patched, "--root", root, "--source-dir", _source(), "--apply"],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    assert open(root + CARRY, "rb").read() == _repo_bytes("devtools-stacks/host-scripts/provider-request-carry")
    assert open(root + CARRY + ".bak-quota-one-state-hv", "rb").read() == live_copy


def test_rollback_restores_every_file_byte_for_byte(tmp_path):
    module, root = _tree(tmp_path)
    before = _snapshot(root)
    assert _run("--root", root, "--source-dir", _source(), "--apply").returncode == 0
    undone = _run("--root", root, "--rollback", "--apply")
    assert undone.returncode == 0, undone.stdout + undone.stderr
    after = {k: v for k, v in _snapshot(root).items() if not k.endswith(".bak-quota-one-state-hv")}
    assert after == before
