"""Tier 1: the install script of provider_map (rig/provider-map-s01-s03.py). The 23 live files are stood in for, under a
temporary `--root`, by the files of origin/main at the script's BASE (read with `git show`); the new content is this checkout.
Nothing here touches a host. The 'from' md5s are the live files' (measured on LXC 104) and must equal the files at BASE -
the registry excepted: the live one lacks the `discover` line origin/main has, so both of its md5s are accepted."""
import fcntl
import hashlib
import importlib.util
import os
import subprocess
import sys

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "provider-map-s01-s03.py")
TO = "TO_MD5_TO_FILL"
GENERIC_REGISTRY_EXTRA = "providers-registry.json"


def _module():
    spec = importlib.util.spec_from_file_location("t_provider_map_install", SCRIPT)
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
    return conftest.install_source("rig/provider-map-s01-s03.py", [row[0] for row in _module().ORDER], TO)


def _tree(tmp_path):
    """A fake gateway under tmp_path/live holding BASE's version of every file the script replaces."""
    module = _module()
    root = tmp_path / "live"
    for repo, live, accepted in module.ORDER:
        if accepted is None:
            continue
        before = _show(module.BASE, repo)
        if before is None:
            pytest.skip("commit %s is not in this checkout" % module.BASE)
        path = str(root) + live
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(_norm(before))
        os.chmod(path, 0o755 if "/bin/" in live else 0o644)
    return module, str(root)


def _run(*args, **env):
    environment = dict(os.environ, **env)
    return subprocess.run([sys.executable, SCRIPT] + list(args), capture_output=True, text=True, env=environment)


def test_the_from_md5s_are_the_files_at_base_and_the_registry_accepts_both_states():
    module = _module()
    for repo, live, accepted in module.ORDER:
        if accepted is None:
            continue
        before = _show(module.BASE, repo)
        if before is None:
            pytest.skip("commit %s is not in this checkout" % module.BASE)
        assert _md5(_norm(before)) in accepted, "%s: the 'from' md5 is not origin/main's at %s" % (repo, module.BASE)
    registry = next(row for row in module.ORDER if row[0].endswith(GENERIC_REGISTRY_EXTRA))
    assert len(registry[2]) == 2 and module.REGISTRY_BASE in registry[2]


def test_new_modules_come_first_and_callers_last():
    module = _module()
    names = [os.path.basename(live) for _repo, live, _from in module.ORDER]
    assert names[:2] == ["provider_map.py", "providers-registry.json"]
    assert len(module.ORDER) == 23 and len({live for _r, live, _f in module.ORDER}) == 23


def test_a_dry_run_writes_nothing(tmp_path):
    module, root = _tree(tmp_path)
    before = {live: _md5(open(root + live, "rb").read()) for _r, live, a in module.ORDER if a}
    done = _run("--root", root, "--source-dir", _source())
    assert done.returncode == 0, done.stdout + done.stderr
    assert "nothing was written" in done.stdout and not os.path.exists(root + "/etc/litellm/provider_map.py")
    assert before == {live: _md5(open(root + live, "rb").read()) for _r, live, a in module.ORDER if a}
    assert not os.path.exists(root + "/run/model-plan.lock"), "a dry run does not take the planner's lock"


def test_apply_installs_all_23_keeps_the_first_backup_and_a_second_run_says_already_installed(tmp_path):
    module, root = _tree(tmp_path)
    first = _run("--root", root, "--source-dir", _source(), "--apply")
    assert first.returncode == 0, first.stdout + first.stderr
    assert "provider_map answers from the installed registry: ('nim', True, 'openrouter')" in first.stdout
    written = [line.split(":")[0] for line in first.stdout.splitlines() if ": written" in line]
    assert [os.path.basename(path) for path in written][:2] == ["provider_map.py", "providers-registry.json"]
    assert first.stdout.index("provider_map answers") < first.stdout.index("last_chance.py: written"), (
        "the reader is asked before any caller is switched")
    for repo, live, accepted in module.ORDER:
        source = _norm(open(os.path.join(_source(), *repo.split("/")), "rb").read())
        assert _md5(open(root + live, "rb").read()) == _md5(source), live
        if accepted is not None:
            assert _md5(open(root + live + ".bak-provider-map", "rb").read()) in accepted, live
    assert os.access(root + "/usr/local/bin/model-plan", os.X_OK), "a tool keeps its mode"
    stamp = {live: os.stat(root + live).st_mtime_ns for _r, live, _a in module.ORDER}
    second = _run("--root", root, "--source-dir", _source(), "--apply")
    assert second.returncode == 0 and "already installed" in second.stdout and "written" not in second.stdout, second.stdout
    assert stamp == {live: os.stat(root + live).st_mtime_ns for _r, live, _a in module.ORDER}


def test_a_live_file_that_drifted_stops_the_install_with_nothing_written(tmp_path):
    module, root = _tree(tmp_path)
    drifted = root + "/usr/local/bin/model-guard"
    with open(drifted, "ab") as handle:
        handle.write(b"# edited by hand\n")
    done = _run("--root", root, "--source-dir", _source(), "--apply")
    assert done.returncode != 0 and "model-guard" in (done.stdout + done.stderr) and "nothing written" in (done.stdout + done.stderr)
    assert not os.path.exists(root + "/etc/litellm/provider_map.py")
    assert not os.path.exists(root + "/usr/local/bin/model-plan.bak-provider-map")


def test_rollback_restores_every_file_and_removes_the_new_module(tmp_path):
    module, root = _tree(tmp_path)
    before = {live: _md5(open(root + live, "rb").read()) for _r, live, a in module.ORDER if a}
    assert _run("--root", root, "--source-dir", _source(), "--apply").returncode == 0
    undone = _run("--root", root, "--rollback", "--apply")
    assert undone.returncode == 0, undone.stdout + undone.stderr
    assert before == {live: _md5(open(root + live, "rb").read()) for _r, live, a in module.ORDER if a}
    assert not os.path.exists(root + "/etc/litellm/provider_map.py")
    assert "litellm-reload" in undone.stdout


def test_the_install_waits_for_a_running_planner_and_gives_up_without_writing(tmp_path):
    module, root = _tree(tmp_path)
    lock = root + "/run/model-plan.lock"
    os.makedirs(os.path.dirname(lock), exist_ok=True)
    with open(lock, "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        done = _run("--root", root, "--source-dir", _source(), "--apply", PROVIDER_MAP_LOCK_WAIT="1")
    assert done.returncode != 0 and "held by a running model-plan" in (done.stdout + done.stderr)
    assert not os.path.exists(root + "/etc/litellm/provider_map.py")
