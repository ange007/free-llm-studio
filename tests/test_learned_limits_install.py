"""Tier 1: the three install scripts of rig-model-2026-10-04-learn-each-models-real-limit-from-its-429 - one per host:
`rig/learn-each-models-real-limit-from-its-429-gateway.py` (LXC 104), `-hypervisor.py` (serv1, litellm-usage-push) and `-devtools.py` (LXC 109,
the /providers page; the rigcore half goes through `devtools-stacks/rig-core/install --ref <sha>`).

The 'from' md5 of each file is the live file's (measured with md5sum on the host on 2026-10-04) and must equal the file as committed at the
scripts' BASE (origin/main); the 'to' md5 must equal the file as committed in the commit that carries the script. The live files are stood in
for by `git show BASE:path` under a tmp `--root`; nothing here touches a host. The gateway script also carries the Copilot-only verdict file
(/var/lib/litellm/copilot-verdicts.json) into the one store, which is checked here with the real `plan_limits`.
"""
import fcntl
import glob
import hashlib
import importlib.util
import json
import os
import stat
import subprocess
import sys

import pytest

import conftest

NAMES = ("gateway", "hypervisor", "devtools")
PREFIX = "learn-each-models-real-limit-from-its-429"


def _script(name):
    """In rig/ until it is applied and archived under rig/applied/<month>/ (rig/applied/INDEX.tsv); either place is the script."""
    base = "%s-%s.py" % (PREFIX, name)
    live = os.path.join(conftest.REPO_ROOT, "rig", base)
    if os.path.exists(live):
        return live
    found = sorted(glob.glob(os.path.join(conftest.REPO_ROOT, "rig", "applied", "*", base)))
    return found[-1] if found else live


SCRIPT = {n: _script(n) for n in NAMES}
SLUG = {n: "learn-limits-" + n for n in NAMES}
OLD = "/var/lib/litellm/copilot-verdicts.json"
NEW = "/etc/litellm/model-limits.json"
VERDICTS = {"sku": "free_limited_copilot", "period": 1791849600, "probes": 2,
            "models": {"kimi-k3": {"usable": False, "at": 1780000000}, "gpt-4.1": {"usable": True, "at": 1780000100}}}


def _module(name):
    spec = importlib.util.spec_from_file_location("t_learn_limits_" + name, SCRIPT[name])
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


def _mode(repo):
    return 0o644 if repo.endswith((".py", ".html")) else 0o755


def _tree(tmp_path, name):
    module = _module(name)
    for repo, (live, before, _after, _py) in module.FILES.items():
        if before is None:                                                  # a file the script ADDS: not there yet
            continue
        target = tmp_path / live.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_show(module.BASE, repo))
        os.chmod(str(target), _mode(repo))
    return module


def _run(tmp_path, name, *extra, env=None):
    return subprocess.run([sys.executable, SCRIPT[name], "--root", str(tmp_path)] + list(extra), capture_output=True, text=True,
                          env=dict(os.environ, **(env or {})))


def _snapshot(tmp_path):
    return {str(p.relative_to(tmp_path)): p.read_bytes() for p in sorted(tmp_path.rglob("*"))
            if p.is_file() and p.relative_to(tmp_path).parts[0] != "run"}                     # run/: the planner's lock file


def _legacy(tmp_path, verdicts=VERDICTS):
    old = tmp_path / OLD.lstrip("/")
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text(json.dumps(verdicts))
    (old.parent / "copilot-verdicts.why.txt").write_text("Which GitHub Copilot models this plan lets the rig call.\n")
    return old


@pytest.mark.parametrize("name", NAMES)
def test_the_md5s_are_the_files_at_base_and_in_the_commit_that_carries_the_script(name):
    module, shipped = _module(name), _shipped(name)
    assert shipped, "the script is committed together with the files it installs"
    for repo, (_live, before, after, _py) in module.FILES.items():
        assert _md5(_show(shipped, repo)) == after, repo
        if before is None:
            assert repo == "devtools-stacks/litellm/plan_limits.py", "only plan_limits.py is a new file"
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
        assert stat.S_IMODE(os.stat(str(path)).st_mode) == _mode(repo)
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
    existing = [live for _repo, (live, before, _a, _p) in sorted(module.FILES.items()) if before is not None]
    os.remove(str(tmp_path / existing[0].lstrip("/")))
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


def test_the_gateway_script_holds_the_planners_lock_and_writes_nothing_while_another_holds_it(tmp_path):
    module = _tree(tmp_path, "gateway")
    lock = tmp_path / "run" / "model-plan.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(str(lock), "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        before = _snapshot(tmp_path)
        out = _run(tmp_path, "gateway", "--apply", env={"LEARN_LIMITS_LOCK_WAIT": "0"})
        assert out.returncode != 0 and "held by a running model-plan" in (out.stdout + out.stderr)
        assert _snapshot(tmp_path) == before
        check = _run(tmp_path, "gateway")                                                       # a check takes no lock
        assert check.returncode == 0 and "would be patched" in check.stdout
    assert _run(tmp_path, "gateway", "--apply").returncode == 0
    assert module.USE_LOCK is True and module.PLAN_LOCK == "/run/model-plan.lock"
    assert sorted(module.FILES) == [
        "devtools-stacks/litellm/copilot_quota.py", "devtools-stacks/litellm/model-plan", "devtools-stacks/litellm/plan_limits.py",
        "devtools-stacks/litellm/provider-state", "devtools-stacks/litellm/quota_gate.py"]


def test_the_other_hosts_take_no_lock_and_the_panel_script_names_the_rigcore_half(tmp_path):
    for name in ("hypervisor", "devtools"):
        assert _module(name).USE_LOCK is False and _module(name).MIGRATION is None
    assert sorted(_module("hypervisor").FILES) == ["devtools-stacks/host-scripts/litellm-usage-push"]
    assert sorted(_module("devtools").FILES) == ["devtools-stacks/review-panel/pages/providers.html"]
    assert "rig-core/install --ref" in open(SCRIPT["devtools"], encoding="utf-8").read()


def test_the_copilot_verdicts_become_rows_of_the_one_store_and_the_old_file_is_kept_aside(tmp_path):
    _tree(tmp_path, "gateway")
    old = _legacy(tmp_path)
    check = _run(tmp_path, "gateway")
    assert "would be carried into" in check.stdout and old.exists() and not (tmp_path / NEW.lstrip("/")).exists(), "a check moves nothing"
    assert _run(tmp_path, "gateway", "--apply").returncode == 0
    pl = conftest.load_plan_limits()
    store = pl.load(str(tmp_path / NEW.lstrip("/")))
    assert store["plans"]["-"] == {"plan": "free_limited_copilot", "period": 1791849600, "probes": 2}
    assert pl.unusable(pl.row_for(store, pl.KEYLESS, "kimi-k3", 1780000200.0)), "the plan's refusal is a row of the one store"
    assert pl.row_for(store, pl.KEYLESS, "gpt-4.1", 1780000200.0)["usable"] is True
    assert pl.row_for(store, pl.KEYLESS, "gpt-4.1", 1780000200.0)["at"] == 1780000100.0, "a verdict keeps the time it was given"
    assert not old.exists() and (old.parent / "copilot-verdicts.json.bak-learn-limits-gateway").exists()
    assert (old.parent / "copilot-verdicts.why.txt.bak-learn-limits-gateway").exists() and not (old.parent / "copilot-verdicts.why.txt").exists()
    after = _snapshot(tmp_path)
    again = _run(tmp_path, "gateway", "--apply")
    assert again.returncode == 0 and "already installed: every file" in again.stdout and _snapshot(tmp_path) == after


def test_a_store_the_proxy_has_already_started_gets_the_verdicts_added_and_keeps_what_it_learned(tmp_path):
    _tree(tmp_path, "gateway")
    new = tmp_path / NEW.lstrip("/")
    learned = {"version": 1, "plans": {}, "models": {"GEMINI_API_KEY|g": {"key": "GEMINI_API_KEY", "model": "g", "usable": False, "at": 5.0}}}
    new.write_text(json.dumps(learned))
    _legacy(tmp_path)
    assert _run(tmp_path, "gateway", "--apply").returncode == 0
    store = json.loads(new.read_text())
    assert set(store["models"]) == {"GEMINI_API_KEY|g", "-|kimi-k3", "-|gpt-4.1"} and store["plans"]["-"]["probes"] == 2


def test_with_no_old_verdict_file_nothing_is_migrated_and_no_store_is_made(tmp_path):
    _tree(tmp_path, "gateway")
    assert _run(tmp_path, "gateway", "--apply").returncode == 0
    assert not (tmp_path / NEW.lstrip("/")).exists(), "the proxy makes it with the first limit it learns"


def test_rollback_brings_the_old_verdict_file_back_and_removes_only_the_store_it_made(tmp_path):
    _tree(tmp_path, "gateway")
    old = _legacy(tmp_path)
    original = _snapshot(tmp_path)
    assert _run(tmp_path, "gateway", "--apply").returncode == 0
    assert _run(tmp_path, "gateway", "--rollback", "--apply").returncode == 0
    assert old.exists() and (old.parent / "copilot-verdicts.why.txt").exists() and not (tmp_path / NEW.lstrip("/")).exists()
    assert {k: v for k, v in _snapshot(tmp_path).items() if ".bak-" not in k} == original
    # a store that has learned limits since is not thrown away by a rollback
    assert _run(tmp_path, "gateway", "--apply").returncode == 0
    new = tmp_path / NEW.lstrip("/")
    store = json.loads(new.read_text())
    store["models"]["GEMINI_API_KEY|g"] = {"key": "GEMINI_API_KEY", "model": "g", "usable": False, "at": 5.0}
    new.write_text(json.dumps(store))
    done = _run(tmp_path, "gateway", "--rollback", "--apply")
    assert done.returncode == 0 and "keep the store" in done.stdout and "GEMINI_API_KEY|g" in new.read_text()
