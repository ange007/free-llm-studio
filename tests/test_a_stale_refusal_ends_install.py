"""Tier 1: `rig/a-stale-refusal-ends-devtools.py` - the host half of the stale-refusal change (rig-autodispatch, and the panel's cards.js and
now.html) on LXC 109. The rigcore half (`rigcore/common/stale.py`, the panel modules) goes through `devtools-stacks/rig-core/install --ref <sha>`.

The 'from' md5 of each file is the live file's (measured with md5sum on 109 on 2026-10-04) and must equal the file as committed at BASE
(origin/main, 002f1f1); the 'to' md5 must equal the file as committed in the commit that carries the script. The live files are stood in
for by `git show BASE:path` under a tmp `--root`; nothing here touches a host.
"""
import hashlib
import importlib.util
import os
import stat
import subprocess
import sys

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "a-stale-refusal-ends-devtools.py")
SLUG = "a-stale-refusal-ends"


def _module():
    spec = importlib.util.spec_from_file_location("t_stale_refusal_install", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _shipped():
    done = subprocess.run(["git", "log", "-n1", "--format=%H", "--", "rig/" + os.path.basename(SCRIPT)],
                          cwd=conftest.REPO_ROOT, capture_output=True, text=True)
    return done.stdout.strip()


def _show(ref, repo):
    done = subprocess.run(["git", "show", "%s:%s" % (ref, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
    if done.returncode != 0:
        pytest.skip("commit %s is not in this checkout" % ref)
    return done.stdout


def _md5(data):
    return hashlib.md5(data).hexdigest()


def _tree(tmp_path, with_rigcore=True):
    module = _module()
    for repo, (live, _before, _after, _py) in module.FILES.items():
        target = tmp_path / live.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_show(module.BASE, repo))
        os.chmod(str(target), 0o755 if repo.endswith("rig-autodispatch") else 0o644)
    if with_rigcore:
        core = tmp_path / module.RIGCORE_MODULE.lstrip("/")
        core.parent.mkdir(parents=True, exist_ok=True)
        core.write_text("# the rigcore half is installed\n")
    return module


def _run(tmp_path, *extra):
    return subprocess.run([sys.executable, SCRIPT, "--root", str(tmp_path)] + list(extra), capture_output=True, text=True)


def _snapshot(tmp_path):
    return {str(p.relative_to(tmp_path)): p.read_bytes() for p in sorted(tmp_path.rglob("*")) if p.is_file()}


def test_the_md5s_are_the_files_at_base_and_in_the_commit_that_carries_the_script():
    module, shipped = _module(), _shipped()
    assert shipped, "the script is committed together with the files it installs"
    assert module.BASE == "002f1f1", "the live rig-autodispatch is origin/main at 002f1f1"
    for repo, (_live, before, after, _py) in module.FILES.items():
        assert _md5(_show(shipped, repo)) == after, repo
        assert _md5(_show(module.BASE, repo)) == before, repo
        assert before != after, "a file that changes nothing does not belong in the script: " + repo
    assert sorted(module.FILES) == ["devtools-stacks/host-scripts/rig-autodispatch", "devtools-stacks/review-panel/cards.js",
                                    "devtools-stacks/review-panel/pages/now.html"]


def test_the_check_writes_nothing_and_apply_installs_the_repo_files_with_backups_then_says_already_installed(tmp_path):
    module, shipped = _tree(tmp_path), _shipped()
    before = _snapshot(tmp_path)
    check = _run(tmp_path)
    assert check.returncode == 0 and check.stdout.count("would be patched") == 3, check.stdout + check.stderr
    assert "nothing was written: add --apply" in check.stdout and _snapshot(tmp_path) == before
    first = _run(tmp_path, "--apply")
    assert first.returncode == 0, first.stdout + first.stderr
    for repo, (live, old, new, _py) in module.FILES.items():
        path = tmp_path / live.lstrip("/")
        assert _md5(path.read_bytes()) == new and path.read_bytes() == _show(shipped, repo), repo
        assert _md5((tmp_path / (live.lstrip("/") + ".bak-" + SLUG)).read_bytes()) == old, "the first backup is the live file"
        assert stat.S_IMODE(os.stat(str(path)).st_mode) == (0o755 if repo.endswith("rig-autodispatch") else 0o644)
    after = _snapshot(tmp_path)
    second = _run(tmp_path, "--apply")
    assert second.returncode == 0 and "already installed: every file has the repo's md5" in second.stdout, second.stdout
    assert second.stdout.count("already installed (md5") == 3 and "patched" not in second.stdout
    assert _snapshot(tmp_path) == after, "a second run changes nothing, backups included"


def test_a_drifted_file_stops_everything_before_anything_is_written(tmp_path):
    module = _tree(tmp_path)
    drifted = tmp_path / module.FILES["devtools-stacks/review-panel/cards.js"][0].lstrip("/")
    drifted.write_bytes(drifted.read_bytes() + b"\n// edited by hand\n")
    before = _snapshot(tmp_path)
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "DRIFT" in out.stdout and "nothing written" in out.stdout, out.stdout
    assert _snapshot(tmp_path) == before, "the files that did match are not installed either"


def test_a_missing_file_is_drift_not_a_crash(tmp_path):
    module = _tree(tmp_path)
    os.remove(str(tmp_path / module.FILES["devtools-stacks/review-panel/pages/now.html"][0].lstrip("/")))
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "does not exist" in out.stdout


def test_a_host_without_the_rigcore_half_is_refused_before_anything_is_written(tmp_path):
    """The new rig-autodispatch imports rigcore.common.stale at the top: on an older rigcore every tick would end in a traceback."""
    _tree(tmp_path, with_rigcore=False)
    before = _snapshot(tmp_path)
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "the rigcore half goes first" in out.stdout and "rig-core/install --ref" in out.stdout, out.stdout
    assert _snapshot(tmp_path) == before


def test_rollback_restores_the_live_files_and_does_nothing_without_apply(tmp_path):
    module = _tree(tmp_path)
    original = _snapshot(tmp_path)
    assert _run(tmp_path, "--apply").returncode == 0
    installed = _snapshot(tmp_path)
    dry = _run(tmp_path, "--rollback")
    assert "would restore the backup" in dry.stdout and _snapshot(tmp_path) == installed
    done = _run(tmp_path, "--rollback", "--apply")
    assert done.returncode == 0 and "Rolled back" in done.stdout, done.stdout + done.stderr
    for _repo, (live, old, _new, _py) in module.FILES.items():
        assert _md5((tmp_path / live.lstrip("/")).read_bytes()) == old
    assert {k: v for k, v in _snapshot(tmp_path).items() if ".bak-" not in k} == original
    assert "patched" in _run(tmp_path, "--apply").stdout                                      # and it installs again
