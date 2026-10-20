"""Tier 1: the install script of the pause-on-evidence change, `rig/a-guessed-allowance-pauses-a-provider-gateway.py` (LXC 104).

The 'from' md5 is the live /usr/local/bin/model-daily-cap's (measured 2026-10-04, equal to origin/main at the script's BASE) and must equal the
file as committed at BASE; the 'to' md5 must equal the file as committed in the commit that carries the script. The live file is stood in
for by `git show BASE:path` under a tmp `--root`; nothing here touches a host. The script also drops the pauses the old guess-based rule wrote
into /etc/litellm/providers.yaml (by the sentence it wrote, naming no provider) and nothing else there.
"""
import fcntl
import hashlib
import importlib.util
import os
import stat
import subprocess
import sys

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "a-guessed-allowance-pauses-a-provider-gateway.py")
SLUG = "pause-on-evidence"
REPO_FILE = "devtools-stacks/litellm/model-daily-cap"
LIVE = "/usr/local/bin/model-daily-cap"


def _module():
    spec = importlib.util.spec_from_file_location("t_pause_on_evidence_install", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _show(ref, repo=REPO_FILE):
    done = subprocess.run(["git", "show", "%s:%s" % (ref, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
    if done.returncode != 0:
        pytest.skip("commit %s is not in this checkout" % ref)
    return done.stdout


def _shipped():
    done = subprocess.run(["git", "log", "-n1", "--format=%H", "--", "rig/" + os.path.basename(SCRIPT)],
                          cwd=conftest.REPO_ROOT, capture_output=True, text=True)
    return done.stdout.strip()


def _md5(data):
    return hashlib.md5(data).hexdigest()


def _tree(tmp_path):
    module = _module()
    target = tmp_path / LIVE.lstrip("/")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(_show(module.BASE))
    os.chmod(str(target), 0o755)
    return module, target


def _run(tmp_path, *extra, env=None):
    return subprocess.run([sys.executable, SCRIPT, "--root", str(tmp_path)] + list(extra), capture_output=True, text=True,
                          env=dict(os.environ, **(env or {})))


def _snapshot(tmp_path):
    return {str(p.relative_to(tmp_path)): p.read_bytes() for p in sorted(tmp_path.rglob("*"))
            if p.is_file() and p.relative_to(tmp_path).parts[0] != "run"}                     # run/: the planner's lock file


def test_the_md5s_are_the_file_at_base_and_in_the_commit_that_carries_the_script():
    module, shipped = _module(), _shipped()
    assert shipped, "the script is committed together with the file it installs"
    assert list(module.FILES) == [REPO_FILE] and module.FILES[REPO_FILE][0] == LIVE
    _live, before, after = module.FILES[REPO_FILE]
    assert _md5(_show(shipped)) == after
    assert _md5(_show(module.BASE)) == before and before != after


def test_a_check_writes_nothing_and_apply_installs_the_repo_file_with_a_backup_then_says_already_installed(tmp_path):
    module, target = _tree(tmp_path)
    shipped = _shipped()
    before = _snapshot(tmp_path)
    check = _run(tmp_path)
    assert check.returncode == 0 and "would be patched" in check.stdout and "nothing was written: add --apply" in check.stdout
    assert _snapshot(tmp_path) == before
    first = _run(tmp_path, "--apply")
    assert first.returncode == 0, first.stdout + first.stderr
    assert target.read_bytes() == _show(shipped) and _md5(target.read_bytes()) == module.FILES[REPO_FILE][2]
    assert _md5((tmp_path / (LIVE.lstrip("/") + ".bak-" + SLUG)).read_bytes()) == module.FILES[REPO_FILE][1], "the first backup is the live file"
    assert stat.S_IMODE(os.stat(str(target)).st_mode) == 0o755
    assert "--apply" in first.stdout and "model-plan --apply --write" in first.stdout and "model-plan --apply" in first.stdout
    after = _snapshot(tmp_path)
    second = _run(tmp_path, "--apply")
    assert second.returncode == 0 and "already installed: every file has the repo's md5" in second.stdout, second.stdout
    assert "already installed (md5" in second.stdout and "patched" not in second.stdout
    assert _snapshot(tmp_path) == after, "a second run changes nothing, the backup included"


def test_a_drifted_or_missing_file_stops_before_anything_is_written(tmp_path):
    _module_, target = _tree(tmp_path)
    target.write_bytes(target.read_bytes() + b"\n# edited by hand\n")
    before = _snapshot(tmp_path)
    out = _run(tmp_path, "--apply")
    assert out.returncode == 1 and "DRIFT" in out.stdout and "nothing written" in out.stdout, out.stdout
    assert _snapshot(tmp_path) == before
    os.remove(str(target))
    gone = _run(tmp_path, "--apply")
    assert gone.returncode == 1 and "does not exist" in gone.stdout


def test_rollback_restores_the_live_file_and_does_nothing_without_apply(tmp_path):
    module, target = _tree(tmp_path)
    original = _snapshot(tmp_path)
    assert _run(tmp_path, "--apply").returncode == 0
    installed = _snapshot(tmp_path)
    dry = _run(tmp_path, "--rollback")
    assert "would restore the backup" in dry.stdout and _snapshot(tmp_path) == installed
    done = _run(tmp_path, "--rollback", "--apply")
    assert done.returncode == 0 and "Rolled back" in done.stdout, done.stdout + done.stderr
    assert _md5(target.read_bytes()) == module.FILES[REPO_FILE][1]
    assert {k: v for k, v in _snapshot(tmp_path).items() if ".bak-" not in k} == original
    again = _run(tmp_path, "--apply")                                                          # and it installs again
    assert again.returncode == 0 and "patched" in again.stdout


def test_apply_holds_the_planners_lock_and_writes_nothing_while_another_holds_it(tmp_path):
    module, _target = _tree(tmp_path)
    lock = tmp_path / "run" / "model-plan.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(str(lock), "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        before = _snapshot(tmp_path)
        out = _run(tmp_path, "--apply", env={"PAUSE_ON_EVIDENCE_LOCK_WAIT": "0"})
        assert out.returncode != 0 and "held by a running model-plan" in (out.stdout + out.stderr)
        assert _snapshot(tmp_path) == before
        check = _run(tmp_path)                                                                  # a check takes no lock
        assert check.returncode == 0 and "would be patched" in check.stdout
    assert _run(tmp_path, "--apply").returncode == 0
    assert module.PLAN_LOCK == "/run/model-plan.lock"


POLICY = "/etc/litellm/providers.yaml"
GUESSED = ("paused:\n"
           "  alpha:\n"
           "    # auto: the shared daily allowance of this provider is spent (3046 attempts, 2909\n"
           "    # answered, documented 2000 a day). Nothing is probed until it resets.\n"
           "    retry_after: 2026-10-05\n"
           "    reason: the day's allowance is spent (3046 attempts, 2909 answered)\n"
           "  beta:\n"
           "    # No `retry_after`: no key on this gateway.\n"
           "    reason: 'no key on this gateway'\n"
           "  gamma:\n"
           "    retry_after: 2026-10-05\n"
           "    reason: the day's allowance is spent (1006 attempts, 1000 answered)\n"
           "deny:\n"
           "  some-model:\n"
           "    reason: kept\n")


def test_the_pauses_the_old_guess_wrote_are_dropped_and_every_other_entry_is_kept(tmp_path):
    _tree(tmp_path)
    policy = tmp_path / POLICY.lstrip("/")
    policy.parent.mkdir(parents=True, exist_ok=True)
    policy.write_text("tiers: {}\n" + GUESSED, encoding="utf-8")
    check = _run(tmp_path)
    assert "alpha" in check.stdout and "gamma" in check.stdout and "would be dropped" in check.stdout
    assert policy.read_text(encoding="utf-8") == "tiers: {}\n" + GUESSED, "a check writes nothing"
    done = _run(tmp_path, "--apply")
    assert done.returncode == 0, done.stdout + done.stderr
    import yaml
    parsed = yaml.safe_load(policy.read_text(encoding="utf-8"))
    assert list(parsed["paused"]) == ["beta"] and parsed["deny"]["some-model"]["reason"] == "kept"
    assert (tmp_path / (POLICY.lstrip("/") + ".bak-" + SLUG)).read_text(encoding="utf-8") == "tiers: {}\n" + GUESSED
    after = _snapshot(tmp_path)
    again = _run(tmp_path, "--apply")
    assert again.returncode == 0 and "already installed: every file has the repo's md5 and no guessed pause" in again.stdout
    assert _snapshot(tmp_path) == after


def test_a_policy_with_only_guessed_pauses_still_parses_and_a_clean_one_is_untouched(tmp_path):
    _tree(tmp_path)
    policy = tmp_path / POLICY.lstrip("/")
    policy.parent.mkdir(parents=True, exist_ok=True)
    only = "paused:\n" + GUESSED.split("  beta:")[0].split("paused:\n")[1]
    policy.write_text(only, encoding="utf-8")
    assert _run(tmp_path, "--apply").returncode == 0
    import yaml
    assert not (yaml.safe_load(policy.read_text(encoding="utf-8")) or {}).get("paused")
    clean = "paused:\n  beta:\n    reason: x\n"
    policy.write_text(clean, encoding="utf-8")
    assert _run(tmp_path, "--apply").returncode == 0 and policy.read_text(encoding="utf-8") == clean


def test_the_install_code_names_no_provider():
    module = _module()
    text = open(SCRIPT, encoding="utf-8").read()
    first = text.index('"""')
    code = text[text.index('"""', first + 3) + 3:text.index("DIFF = r")]
    assert "mistral" not in code.lower()
    assert module.GUESSED.match("    reason: the day's allowance is spent (3046 attempts, 2909 answered)")
