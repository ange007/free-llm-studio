"""Tier 1: the two install scripts of the dispatch-gate change - `rig/the-dispatch-gate-reads-the-gateways-holds-gateway.py` (LXC 104) and
`...-devtools.py` (LXC 109).

The 'from' md5 of each file is the live file's (measured with md5sum on the host on 2026-10-04) and must equal the file as committed at the
scripts' BASE (origin/main, 3e52c4b); the 'to' md5 must equal the file as committed in the commit that carries the script. The live files
are stood in for by `git show BASE:path` under a tmp `--root`; nothing here touches a host. The rigcore half is not in these scripts
(`devtools-stacks/rig-core/install --ref <sha>` carries it).
"""
import fcntl
import glob
import hashlib
import importlib.util
import os
import stat
import subprocess
import sys

import pytest

import conftest

NAMES = ("gateway", "devtools")


def _script(name):
    """In rig/ until it is applied and archived under rig/applied/<month>/ (rig/applied/INDEX.tsv); either place is the script."""
    base = "the-dispatch-gate-reads-the-gateways-holds-%s.py" % name
    live = os.path.join(conftest.REPO_ROOT, "rig", base)
    if os.path.exists(live):
        return live
    found = sorted(glob.glob(os.path.join(conftest.REPO_ROOT, "rig", "applied", "*", base)))
    return found[-1] if found else live


SCRIPT = {n: _script(n) for n in NAMES}
SLUG = {n: "dispatch-gate-holds-" + n for n in NAMES}


def _module(name):
    spec = importlib.util.spec_from_file_location("t_dispatch_holds_" + name, SCRIPT[name])
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _shipped(name):
    done = subprocess.run(["git", "log", "-n1", "--format=%H", "--diff-filter=A", "--", "rig/" + os.path.basename(SCRIPT[name])],
                          cwd=conftest.REPO_ROOT, capture_output=True, text=True)
    return done.stdout.strip()


def _show(ref, repo):
    done = subprocess.run(["git", "show", "%s:%s" % (ref, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
    if done.returncode != 0:
        pytest.skip("commit %s is not in this checkout" % ref)
    return done.stdout


def _md5(data):
    return hashlib.md5(data).hexdigest()


def _tree(tmp_path, name):
    module = _module(name)
    for repo, (live, before, _after, _py) in module.FILES.items():
        if before is None:                                                  # a file the script ADDS: not there yet
            continue
        target = tmp_path / live.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_show(module.BASE, repo))
        os.chmod(str(target), 0o755 if repo.endswith(("model-cooldowns", "rig-autodispatch")) else 0o644)
    return module


def _run(tmp_path, name, *extra, env=None):
    return subprocess.run([sys.executable, SCRIPT[name], "--root", str(tmp_path)] + list(extra), capture_output=True, text=True,
                          env=dict(os.environ, **(env or {})))


def _snapshot(tmp_path):
    return {str(p.relative_to(tmp_path)): p.read_bytes() for p in sorted(tmp_path.rglob("*"))
            if p.is_file() and p.relative_to(tmp_path).parts[0] != "run"}                     # run/: the planner's lock file


@pytest.mark.parametrize("name", NAMES)
def test_the_md5s_are_the_files_at_base_and_in_the_commit_that_carries_the_script(name):
    module, shipped = _module(name), _shipped(name)
    assert shipped, "the script is committed together with the files it installs"
    for repo, (_live, before, after, _py) in module.FILES.items():
        assert _md5(_show(shipped, repo)) == after, repo
        if before is None:
            assert repo == "devtools-stacks/litellm/provider_map.py", "only provider_map.py is a new file"
            continue
        assert _md5(_show(module.BASE, repo)) == before, repo
        assert before != after, "a file that changes nothing does not belong in the script: " + repo


@pytest.mark.parametrize("name", NAMES)
def test_the_check_writes_nothing_and_apply_installs_the_repo_files_with_backups_then_says_already_installed(name, tmp_path):
    module, shipped = _tree(tmp_path, name), _shipped(name)
    before = _snapshot(tmp_path)
    check = _run(tmp_path, name)
    assert check.returncode == 0 and check.stdout.count("would be ") == len(module.FILES), check.stdout + check.stderr
    assert "nothing was written: add --apply" in check.stdout and _snapshot(tmp_path) == before
    first = _run(tmp_path, name, "--apply")
    assert first.returncode == 0, first.stdout + first.stderr
    for repo, (live, old, new, _py) in module.FILES.items():
        path = tmp_path / live.lstrip("/")
        assert _md5(path.read_bytes()) == new and path.read_bytes() == _show(shipped, repo), repo
        if old is None:
            assert not (tmp_path / (live.lstrip("/") + ".bak-" + SLUG[name])).exists(), "a new file has nothing to back up"
        else:
            assert _md5((tmp_path / (live.lstrip("/") + ".bak-" + SLUG[name])).read_bytes()) == old, "the first backup is the live file"
        assert stat.S_IMODE(os.stat(str(path)).st_mode) == (0o755 if repo.endswith(("model-cooldowns", "rig-autodispatch")) else 0o644)
    after = _snapshot(tmp_path)
    second = _run(tmp_path, name, "--apply")
    assert second.returncode == 0 and "already installed: every file has the repo's md5" in second.stdout, second.stdout
    assert second.stdout.count("already installed (md5") == len(module.FILES) and "patched" not in second.stdout
    assert _snapshot(tmp_path) == after, "a second run changes nothing, backups included"


@pytest.mark.parametrize("name", NAMES)
def test_a_drifted_file_stops_everything_before_anything_is_written(name, tmp_path):
    module = _tree(tmp_path, name)
    repos = sorted(module.FILES)
    drifted = tmp_path / module.FILES[repos[-1]][0].lstrip("/")
    drifted.write_bytes(drifted.read_bytes() + b"\n# edited by hand\n")
    before = _snapshot(tmp_path)
    out = _run(tmp_path, name, "--apply")
    assert out.returncode == 1 and "DRIFT" in out.stdout and "nothing written" in out.stdout, out.stdout
    assert _snapshot(tmp_path) == before, "the file that did match is not installed either"


@pytest.mark.parametrize("name", NAMES)
def test_a_missing_file_is_drift_not_a_crash(name, tmp_path):
    module = _tree(tmp_path, name)
    os.remove(str(tmp_path / module.FILES[sorted(module.FILES)[0]][0].lstrip("/")))
    out = _run(tmp_path, name, "--apply")
    assert out.returncode == 1 and "does not exist" in out.stdout


@pytest.mark.parametrize("name", NAMES)
def test_rollback_restores_the_live_files_and_does_nothing_without_apply(name, tmp_path):
    module = _tree(tmp_path, name)
    original = _snapshot(tmp_path)
    assert _run(tmp_path, name, "--apply").returncode == 0
    installed = _snapshot(tmp_path)
    dry = _run(tmp_path, name, "--rollback")
    assert "would restore the backup" in dry.stdout and _snapshot(tmp_path) == installed
    done = _run(tmp_path, name, "--rollback", "--apply")
    assert done.returncode == 0 and "Rolled back" in done.stdout, done.stdout + done.stderr
    for repo, (live, old, _new, _py) in module.FILES.items():
        if old is None:
            assert not (tmp_path / live.lstrip("/")).exists(), "rollback removes the file the script added"
        else:
            assert _md5((tmp_path / live.lstrip("/")).read_bytes()) == old, repo
    assert {k: v for k, v in _snapshot(tmp_path).items() if ".bak-" not in k} == original
    again = _run(tmp_path, name, "--apply")                                                    # and it installs again
    assert again.returncode == 0 and "patched" in again.stdout


def test_the_gateway_script_waits_for_the_planners_lock_and_writes_nothing_while_it_is_held(tmp_path):
    module = _tree(tmp_path, "gateway")
    lock = tmp_path / "run" / "model-plan.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(str(lock), "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        before = _snapshot(tmp_path)
        out = _run(tmp_path, "gateway", "--apply", env={"DISPATCH_HOLDS_LOCK_WAIT": "0"})
        assert out.returncode != 0 and "held by a running model-plan" in (out.stdout + out.stderr)
        assert _snapshot(tmp_path) == before
        check = _run(tmp_path, "gateway")                                                       # a check takes no lock
        assert check.returncode == 0 and "would be patched" in check.stdout
    assert _run(tmp_path, "gateway", "--apply").returncode == 0
    assert sorted(module.FILES) == ["devtools-stacks/litellm/model-cooldowns", "devtools-stacks/litellm/quota_gate.py"]


def test_the_devtools_script_takes_no_lock_and_names_the_rigcore_half(tmp_path):
    module = _tree(tmp_path, "devtools")
    assert module.USE_LOCK is False and sorted(module.FILES) == [
        "devtools-stacks/host-scripts/rig-autodispatch", "devtools-stacks/litellm/provider_map.py",
        "devtools-stacks/review-panel/pages/now.html"]
    assert module.FILES["devtools-stacks/litellm/provider_map.py"][:2] == ("/usr/local/lib/free-llm/provider_map.py", None)
    assert module.BASE == "3e52c4b", "the live rig-autodispatch is origin/main at 3e52c4b"
    assert "rig-core/install --ref" in open(SCRIPT["devtools"], encoding="utf-8").read()
    assert not (tmp_path / "run").exists() or not (tmp_path / "run" / "model-plan.lock").exists()


def test_the_gateway_script_refuses_the_quota_gate_from_before_provider_map_and_says_what_to_install_first(tmp_path):
    """The quota_gate it installs imports provider_map; on a gateway that still has the 3e52c4b file that would break the proxy's callback."""
    module = _tree(tmp_path, "gateway")
    live = tmp_path / "etc/litellm/quota_gate.py"
    live.write_bytes(_show("3e52c4b", "devtools-stacks/litellm/quota_gate.py"))
    before = _snapshot(tmp_path)
    out = _run(tmp_path, "gateway", "--apply")
    assert out.returncode == 1 and "rig/provider-map-s01-s03.py" in out.stdout and "nothing written" in out.stdout, out.stdout
    assert _snapshot(tmp_path) == before and module.BASE == "b525c8b"


def test_the_devtools_script_adds_provider_map_and_a_second_run_leaves_it_alone(tmp_path):
    module = _tree(tmp_path, "devtools")
    added = tmp_path / "usr/local/lib/free-llm/provider_map.py"
    assert not added.exists()
    assert _run(tmp_path, "devtools", "--apply").returncode == 0
    assert added.read_bytes() == _show(_shipped("devtools"), "devtools-stacks/litellm/provider_map.py")
    added.write_bytes(added.read_bytes() + b"# a hand edit" + chr(10).encode())
    out = _run(tmp_path, "devtools", "--apply")
    assert out.returncode == 1 and "DRIFT" in out.stdout and "provider_map.py" in out.stdout, "a different file in its place is not overwritten"
