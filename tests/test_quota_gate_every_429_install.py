"""Tier 1: the install script that makes quota_gate hold every provider's 429 (rig/quota-gate-holds-every-429.py). The live
file is stood in for by the file of origin/main at the script's BASE (read with `git show`), under a temporary `--root`;
nothing here touches a host. The 'from' md5 is the live file's (measured on LXC 104) and must equal the file at BASE."""
import hashlib
import importlib.util
import os
import subprocess
import sys

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "quota-gate-holds-every-429.py")
SLUG = "quota-gate-every-429"
TIP = "46c95f2"            # the commit that shipped this change: the state the script is meant to produce
GATE = "etc/litellm/quota_gate.py"


def _module():
    spec = importlib.util.spec_from_file_location("t_quota_gate_every_429_install", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _show(ref, repo):
    shown = subprocess.run(["git", "show", "%s:%s" % (ref, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
    return shown.stdout if shown.returncode == 0 else None


def _norm(data):
    return data.replace(b"\r\n", b"\n")


def _tree(tmp_path):
    module = _module()
    for repo, live in module.PATCHED.items():
        before = _show(module.BASE, repo)
        if before is None:
            pytest.skip("commit %s is not in this checkout" % module.BASE)
        target = tmp_path / live.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(before)
        os.chmod(str(target), 0o644)
    return module


def _run(tmp_path, *extra):
    return subprocess.run([sys.executable, SCRIPT, "--root", str(tmp_path)] + list(extra), capture_output=True, text=True)


def _snapshot(tmp_path):
    return {str(p.relative_to(tmp_path)): p.read_bytes() for p in sorted(tmp_path.rglob("*"))
            if p.is_file() and p.relative_to(tmp_path).parts[0] != "run"}          # run/: the planner's lock file


def test_the_from_md5_is_the_file_at_base_and_nothing_is_written_without_apply(tmp_path):
    module = _tree(tmp_path)
    for repo in module.PATCHED:
        assert hashlib.md5(_show(module.BASE, repo)).hexdigest() == module.BASE_MD5[repo], repo
    before = _snapshot(tmp_path)
    out = _run(tmp_path)
    assert out.returncode == 0, out.stderr + out.stdout
    assert _snapshot(tmp_path) == before
    assert out.stdout.count("= origin/main at %s" % module.BASE) == len(module.PATCHED)
    assert "would be patched" in out.stdout and "nothing was written: add --apply" in out.stdout


def test_apply_gives_the_repo_file_keeps_the_first_backup_and_is_idempotent(tmp_path):
    module = _tree(tmp_path)
    original = (tmp_path / GATE).read_bytes()
    first = _run(tmp_path, "--apply")
    assert first.returncode == 0, first.stderr + first.stdout
    want = _show(TIP, "devtools-stacks/litellm/quota_gate.py")      # what this change produced, not what later changes made of the file
    assert _norm((tmp_path / GATE).read_bytes()) == _norm(want)
    assert open(str(tmp_path / GATE) + ".bak-" + SLUG, "rb").read() == original
    assert "litellm-reload" in first.stdout and "HOLD_PROVIDERS" not in (tmp_path / GATE).read_text()
    before = _snapshot(tmp_path)
    second = _run(tmp_path, "--apply")
    assert second.returncode == 0, second.stderr
    assert second.stdout.count("already installed") == len(module.PATCHED)
    assert _snapshot(tmp_path) == before, "a second run changes nothing, backups included"


def test_only_quota_gate_is_written_and_providers_yaml_is_not_touched(tmp_path):
    _tree(tmp_path)
    (tmp_path / "etc/litellm/providers.yaml").write_text("paused: {}\n")
    before = set(_snapshot(tmp_path))
    assert _run(tmp_path, "--apply").returncode == 0
    assert (tmp_path / "etc/litellm/providers.yaml").read_text() == "paused: {}\n"
    assert set(_snapshot(tmp_path)) - before == {GATE + ".bak-" + SLUG}


def test_a_drifted_live_file_stops_the_install_before_anything_is_written(tmp_path):
    _tree(tmp_path)
    gate = tmp_path / GATE
    marker = "HOLD_FIRST = 60.0"                                  # a context line of the first hunk that touches it
    assert gate.read_text().count(marker) == 1
    gate.write_text(gate.read_text().replace(marker, "HOLD_FIRST = 61.0"))
    before = _snapshot(tmp_path)
    ran = _run(tmp_path, "--apply")
    assert ran.returncode != 0 and "drifted" in ran.stderr + ran.stdout
    assert _snapshot(tmp_path) == before, "nothing may be written when any hunk misses"


def test_rollback_restores_the_file_byte_for_byte(tmp_path):
    _tree(tmp_path)
    original = (tmp_path / GATE).read_bytes()
    assert _run(tmp_path, "--apply").returncode == 0
    dry = _run(tmp_path, "--rollback")
    assert dry.returncode == 0 and "would restore the backup" in dry.stdout
    assert (tmp_path / GATE).read_bytes() != original
    done = _run(tmp_path, "--rollback", "--apply")
    assert done.returncode == 0 and "litellm-reload" in done.stdout
    assert (tmp_path / GATE).read_bytes() == original


def test_nothing_is_written_while_a_model_plan_run_holds_the_planners_lock(tmp_path):
    import fcntl
    _tree(tmp_path)
    (tmp_path / "run").mkdir()
    held = open(str(tmp_path / "run/model-plan.lock"), "w")
    fcntl.flock(held, fcntl.LOCK_EX)
    before = _snapshot(tmp_path)
    env = dict(os.environ, QUOTA_GATE_EVERY_429_LOCK_WAIT="2")
    for args in (("--apply",), ("--rollback", "--apply")):
        ran = subprocess.run([sys.executable, SCRIPT, "--root", str(tmp_path)] + list(args), capture_output=True,
                             text=True, env=env)
        assert ran.returncode != 0 and "model-plan.lock is held by a running model-plan" in ran.stderr + ran.stdout
        assert _snapshot(tmp_path) == before
    held.close()
    assert _run(tmp_path, "--apply").returncode == 0
