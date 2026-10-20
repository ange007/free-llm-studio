"""Tier 1: the panel install script of the one quota state (rig/quota-one-state-panel.py). The four live files are stood in
for, under a temporary `--root`, by the files of origin/main at the script's BASE (read with `git show`); the new content is
this checkout. Nothing here touches a host. The rigcore package is NOT installed by this script: the steps name the command."""
import hashlib
import importlib.util
import os
import subprocess
import sys

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "quota-one-state-panel.py")
TO = "TO_MD5_TO_FILL"


def _module():
    spec = importlib.util.spec_from_file_location("t_quota_install_panel", SCRIPT)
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
    return conftest.install_source("rig/quota-one-state-panel.py", [row[0] for row in _module().ORDER], TO)


def _tree(tmp_path):
    module = _module()
    root = str(tmp_path / "live")
    for repo, live, _accepted, mode in module.ORDER:
        before = _show(module.BASE, repo)
        if before is None:
            pytest.skip("commit %s is not in this checkout" % module.BASE)
        path = root + live
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(_norm(before))
        os.chmod(path, mode)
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


def test_the_from_md5s_are_the_files_at_base():
    module = _module()
    assert len(module.ORDER) == 4
    for repo, _live, accepted, _mode in module.ORDER:
        before = _show(module.BASE, repo)
        if before is None:
            pytest.skip("commit %s is not in this checkout" % module.BASE)
        assert _md5(_norm(before)) in accepted, "%s: the 'from' md5 is not origin/main's at %s" % (repo, module.BASE)


def test_a_dry_run_writes_nothing(tmp_path):
    module, root = _tree(tmp_path)
    before = _snapshot(root)
    done = _run("--root", root, "--source-dir", _source())
    assert done.returncode == 0, done.stdout + done.stderr
    assert "nothing was written" in done.stdout and before == _snapshot(root)


def test_apply_installs_keeps_the_first_backup_and_a_second_run_says_already_installed(tmp_path):
    module, root = _tree(tmp_path)
    before = _snapshot(root)
    first = _run("--root", root, "--source-dir", _source(), "--apply", "--ref", "abc1234def")
    assert first.returncode == 0, first.stdout + first.stderr
    for repo, live, _accepted, _mode in module.ORDER:
        assert _md5(open(root + live, "rb").read()) == _md5(_repo_bytes(repo)), live
        assert open(root + live + ".bak-quota-one-state-panel", "rb").read() == before[live][0], live
        assert os.stat(root + live).st_mode & 0o7777 == before[live][1], "a file keeps its mode"
    # the steps: rig-core first (with the sha), then this script, then the restart
    assert "rig-core/install --ref abc1234def" in first.stdout and "systemctl restart review-server" in first.stdout
    assert first.stdout.index("rig-core install") < first.stdout.index("2. this script") < first.stdout.index("3. systemctl restart")
    stamp = {live: os.stat(root + live).st_mtime_ns for _r, live, _a, _m in module.ORDER}
    second = _run("--root", root, "--source-dir", _source(), "--apply")
    assert second.returncode == 0 and "already installed" in second.stdout and "written" not in second.stdout, second.stdout
    assert stamp == {live: os.stat(root + live).st_mtime_ns for _r, live, _a, _m in module.ORDER}


def test_the_steps_default_the_sha_to_a_placeholder(tmp_path):
    module, root = _tree(tmp_path)
    done = _run("--root", root, "--source-dir", _source(), "--apply")
    assert done.returncode == 0 and "--ref <sha>" in done.stdout, done.stdout + done.stderr


def test_a_live_file_that_drifted_stops_the_install_with_nothing_written(tmp_path):
    module, root = _tree(tmp_path)
    with open(root + "/usr/local/share/review-panel/panel.js", "ab") as handle:
        handle.write(b"// edited by hand\n")
    before = _snapshot(root)
    done = _run("--root", root, "--source-dir", _source(), "--apply")
    assert done.returncode != 0 and "panel.js" in (done.stdout + done.stderr) and "nothing written" in (done.stdout + done.stderr)
    assert before == _snapshot(root)


def test_rollback_restores_every_file_byte_for_byte(tmp_path):
    module, root = _tree(tmp_path)
    before = _snapshot(root)
    assert _run("--root", root, "--source-dir", _source(), "--apply").returncode == 0
    undone = _run("--root", root, "--rollback", "--apply")
    assert undone.returncode == 0, undone.stdout + undone.stderr
    after = {k: v for k, v in _snapshot(root).items() if not k.endswith(".bak-quota-one-state-panel")}
    assert after == before
    assert "systemctl restart review-server" in undone.stdout
