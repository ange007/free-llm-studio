"""Tier 1: `rig/thought-signature-400-gateway.py` (LXC 104) installs strip_thinking.py's thought-signature learning.

The 'from' md5 is the live file's (md5sum on the gateway, 2026-10-04) and must equal the file as committed at BASE (origin/main); the 'to' md5
must equal the file as committed with the script. The live file is stood in for by `git show BASE:path` under a tmp `--root`; nothing here
touches a host. Also: the planner's lock, the seeded evidence file, rollback, and "already installed" on a second run.
"""
import fcntl
import hashlib
import importlib.util
import json
import os
import stat
import subprocess
import sys

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "thought-signature-400-gateway.py")
SLUG = "thought-signature-gateway"
REPO = "devtools-stacks/litellm/strip_thinking.py"
LIVE = "etc/litellm/strip_thinking.py"
STORE = "etc/litellm/continuation-signatures.json"


def _module():
    spec = importlib.util.spec_from_file_location("t_thought_signature_install", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _show(ref):
    done = subprocess.run(["git", "show", "%s:%s" % (ref, REPO)], cwd=conftest.REPO_ROOT, capture_output=True)
    if done.returncode != 0:
        pytest.skip("commit %s is not in this checkout" % ref)
    return done.stdout


def _shipped():
    done = subprocess.run(["git", "log", "-n1", "--format=%H", "--", "rig/thought-signature-400-gateway.py"],
                          cwd=conftest.REPO_ROOT, capture_output=True, text=True)
    return done.stdout.strip()


def _md5(data):
    return hashlib.md5(data).hexdigest()


def _tree(tmp_path):
    module = _module()
    target = tmp_path / LIVE
    target.parent.mkdir(parents=True)
    target.write_bytes(_show(module.BASE))
    os.chmod(str(target), 0o644)
    return module


def _run(tmp_path, *extra, env=None):
    return subprocess.run([sys.executable, SCRIPT, "--root", str(tmp_path)] + list(extra), capture_output=True, text=True,
                          env=dict(os.environ, **(env or {})))


def _snapshot(tmp_path):
    return {str(p.relative_to(tmp_path)): p.read_bytes() for p in sorted(tmp_path.rglob("*"))
            if p.is_file() and p.relative_to(tmp_path).parts[0] != "run"}                     # run/: the planner's lock file


def test_the_md5s_are_the_file_at_base_and_in_the_commit_that_carries_the_script():
    module, shipped = _module(), _shipped()
    assert shipped, "the script is committed together with the file it installs"
    live, before, after, _py = module.FILES[REPO]
    assert live == "/" + LIVE
    assert _md5(_show(module.BASE)) == before, "the 'from' md5 is origin/main at BASE, which is the live file"
    assert _md5(_show(shipped)) == after
    assert before != after


def test_the_check_writes_nothing_and_apply_installs_with_a_backup_and_the_seed_then_says_already_installed(tmp_path):
    module, shipped = _tree(tmp_path), _shipped()
    before = _snapshot(tmp_path)
    check = _run(tmp_path)
    assert check.returncode == 0 and "would be patched" in check.stdout and "would be seeded" in check.stdout, check.stdout + check.stderr
    assert "nothing was written: add --apply" in check.stdout and _snapshot(tmp_path) == before
    first = _run(tmp_path, "--apply")
    assert first.returncode == 0, first.stdout + first.stderr
    path = tmp_path / LIVE
    assert path.read_bytes() == _show(shipped) and _md5(path.read_bytes()) == module.FILES[REPO][2]
    assert _md5((tmp_path / (LIVE + ".bak-" + SLUG)).read_bytes()) == module.FILES[REPO][1], "the first backup is the live file"
    assert stat.S_IMODE(os.stat(str(path)).st_mode) == 0o644
    seeded = json.loads((tmp_path / STORE).read_text())["models"]
    assert sorted(seeded) == sorted(module.SEED) and all(row["count"] > 0 for row in seeded.values())
    after = _snapshot(tmp_path)
    second = _run(tmp_path, "--apply")
    assert second.returncode == 0 and "already installed: every file has the repo's md5" in second.stdout, second.stdout
    assert "patched" not in second.stdout and _snapshot(tmp_path) == after, "a second run changes nothing, backup and seed included"


def test_an_evidence_file_the_proxy_has_started_is_not_overwritten_by_the_seed(tmp_path):
    _tree(tmp_path)
    store = tmp_path / STORE
    store.write_text(json.dumps({"version": 1, "models": {"learned-model": {"count": 3}}}))
    assert _run(tmp_path, "--apply").returncode == 0
    assert list(json.loads(store.read_text())["models"]) == ["learned-model"]


def test_a_drifted_file_stops_everything_before_anything_is_written(tmp_path):
    _tree(tmp_path)
    live = tmp_path / LIVE
    live.write_bytes(live.read_bytes() + b"\n# edited by hand\n")
    before = _snapshot(tmp_path)
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "DRIFT" in out.stdout and "nothing written" in out.stdout, out.stdout
    assert _snapshot(tmp_path) == before and not (tmp_path / STORE).exists(), "the seed is not written either"


def test_a_missing_file_is_drift_not_a_crash(tmp_path):
    _tree(tmp_path)
    os.remove(str(tmp_path / LIVE))
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "does not exist" in out.stdout


def test_rollback_restores_the_live_file_removes_the_untouched_seed_and_does_nothing_without_apply(tmp_path):
    module = _tree(tmp_path)
    original = _snapshot(tmp_path)
    assert _run(tmp_path, "--apply").returncode == 0
    installed = _snapshot(tmp_path)
    dry = _run(tmp_path, "--rollback")
    assert "would restore the backup" in dry.stdout and _snapshot(tmp_path) == installed
    done = _run(tmp_path, "--rollback", "--apply")
    assert done.returncode == 0 and "Rolled back" in done.stdout, done.stdout + done.stderr
    assert _md5((tmp_path / LIVE).read_bytes()) == module.FILES[REPO][1]
    assert {k: v for k, v in _snapshot(tmp_path).items() if ".bak-" not in k} == original
    again = _run(tmp_path, "--apply")                                                    # and it installs again
    assert again.returncode == 0 and "patched" in again.stdout


def test_rollback_keeps_an_evidence_file_the_proxy_has_added_to(tmp_path):
    _tree(tmp_path)
    assert _run(tmp_path, "--apply").returncode == 0
    store = tmp_path / STORE
    data = json.loads(store.read_text())
    data["models"]["learned-model"] = {"count": 1}
    store.write_text(json.dumps(data))
    done = _run(tmp_path, "--rollback", "--apply")
    assert done.returncode == 0 and "keep the evidence file" in done.stdout and "learned-model" in store.read_text()


def test_the_script_holds_the_planners_lock_and_writes_nothing_while_another_holds_it(tmp_path):
    module = _tree(tmp_path)
    lock = tmp_path / "run" / "model-plan.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(str(lock), "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        before = _snapshot(tmp_path)
        out = _run(tmp_path, "--apply", env={"THOUGHT_SIGNATURE_LOCK_WAIT": "0"})
        assert out.returncode != 0 and "held by a running model-plan" in (out.stdout + out.stderr)
        assert _snapshot(tmp_path) == before
        assert _run(tmp_path).returncode == 0, "a check takes no lock"
    assert _run(tmp_path, "--apply").returncode == 0
    assert module.USE_LOCK is True and module.PLAN_LOCK == "/run/model-plan.lock"
    assert sorted(module.FILES) == [REPO], "model-plan is not touched by this change"
