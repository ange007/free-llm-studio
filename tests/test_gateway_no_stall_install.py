"""The install script of the gateway no-stall change turns the live files (as they are on origin/main at its BASE) into the
repo files of the change, removes rpm_gate.py only when it is exactly the file at BASE, turns `rpm_gate.handler` into
`lane_wait.handler` in the live config.yaml (callbacks stay at nine) and puts the rpm comment block on providers.yaml;
it writes only with `--apply`, keeps the first backup of every file, says "already installed" the second time, stops
on a drifted file before writing anything, and rolls back. Run against real copies of the BASE files from git under a
temporary `--root`; nothing here touches a host."""
import importlib.util
import os
import subprocess
import sys

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", ".gateway-no-stall-lane-wait-and-latency-plan.py")
SLUG = "gateway-no-stall"
TIP = "59bd11e"             # origin/main when the gateway quota_gate hold began: the last state this script is meant to produce
CALLBACKS = ["lead_gate.handler", "last_chance_gate.handler", "strip_thinking.handler", "rpm_gate.handler",
             "cooldown_bound.handler", "local_window.handler", "stream_deadline.handler", "chain_deadline.handler",
             "quota_gate.handler"]


def _module():
    spec = importlib.util.spec_from_file_location("t_gateway_no_stall_install", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _show(ref, repo):
    shown = subprocess.run(["git", "show", "%s:%s" % (ref, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
    return shown.stdout if shown.returncode == 0 else None


def _norm(data):
    return data.replace(b"\r\n", b"\n")


def _config():
    return ("model_list:\n- model_name: code\n  litellm_params:\n    model: nvidia_nim/x\n    timeout: 120\n"
            "litellm_settings:\n  modify_params: true\n  callbacks:\n" + "".join("  - %s\n" % c for c in CALLBACKS) +
            "  drop_params: true\n")


def _tree(tmp_path):
    module = _module()
    if _show(module.BASE, module.L + "model-plan") is None:
        pytest.skip("commit %s is not in this checkout" % module.BASE)
    for repo, live in list(module.PATCHED.items()) + list(module.GONE.items()):
        before = _show(module.BASE, repo)
        assert before is not None, repo
        target = tmp_path / live.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(before)
        os.chmod(str(target), 0o755 if not live.endswith(".py") else 0o644)
    (tmp_path / "etc/litellm").mkdir(parents=True, exist_ok=True)
    (tmp_path / "etc/litellm/config.yaml").write_text(_config())
    (tmp_path / "etc/litellm/providers.yaml").write_text("enabled:\n- nim\nprovider_rpm:\n  nim: 40\n")
    return module


def _run(tmp_path, *extra):
    return subprocess.run([sys.executable, SCRIPT, "--root", str(tmp_path)] + list(extra), capture_output=True,
                          text=True)


def _snapshot(tmp_path):
    return {str(p.relative_to(tmp_path)): p.read_bytes() for p in sorted(tmp_path.rglob("*"))
            if p.is_file() and p.relative_to(tmp_path).parts[0] != "run"}          # run/: the planner's lock file


def test_without_apply_nothing_is_written_and_every_live_file_is_seen_equal_to_base(tmp_path):
    module = _tree(tmp_path)
    before = _snapshot(tmp_path)
    out = _run(tmp_path)
    assert out.returncode == 0, out.stderr + out.stdout
    assert _snapshot(tmp_path) == before, "no --apply, no write"
    assert "nothing was written: add --apply" in out.stdout
    for live in module.PATCHED.values():
        line = next(row for row in out.stdout.splitlines() if row.startswith("%s: md5" % (tmp_path / live.lstrip("/"))))
        assert "= origin/main at %s" % module.BASE in line, line
    assert out.stdout.count("would be") == len(module.PATCHED) + len(module.NEW) + 2      # rpm_gate.py is left alone


def test_apply_produces_the_files_of_the_change_and_is_idempotent(tmp_path):
    module = _tree(tmp_path)
    first = _run(tmp_path, "--apply")
    assert first.returncode == 0, first.stderr + first.stdout
    for repo, live in module.PATCHED.items():
        want = _show(TIP, repo)                     # what this change produced, not what later changes made of the file
        assert _norm((tmp_path / live.lstrip("/")).read_bytes()) == _norm(want), live
    for repo, (live, _mode) in module.NEW.items():
        want = _show(TIP, repo)                     # likewise: the file as this change shipped it
        assert _norm((tmp_path / live.lstrip("/")).read_bytes()) == _norm(want), live
    gone = tmp_path / "etc/litellm/rpm_gate.py"
    assert gone.exists(), "rpm_gate.py stays on disk, inert once unlisted, until --remove-rpm-gate"
    config = (tmp_path / "etc/litellm/config.yaml").read_text()
    listed = [line[4:].strip() for line in config.splitlines() if line.startswith("  - ")]
    assert len(listed) == 9 and listed[3] == "lane_wait.handler" and "rpm_gate.handler" not in listed, listed
    policy = (tmp_path / "etc/litellm/providers.yaml").read_text()
    assert policy.startswith(module.POLICY_MARK) and policy.endswith("provider_rpm:\n  nim: 40\n")
    assert policy == module.POLICY_HEAD + "enabled:\n- nim\nprovider_rpm:\n  nim: 40\n"
    repo_policy = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks/litellm/providers.yaml")).read()
    assert repo_policy.startswith(module.POLICY_HEAD), "the block the script writes is the one in the repo copy"
    assert os.stat(str(tmp_path / "usr/local/bin/model-plan")).st_mode & 0o777 == 0o755
    assert os.stat(str(tmp_path / "etc/litellm/lane_wait.py")).st_mode & 0o777 == 0o644
    before = _snapshot(tmp_path)
    second = _run(tmp_path, "--apply")
    assert second.returncode == 0, second.stderr
    assert second.stdout.count("already installed") == len(module.PATCHED) + len(module.NEW) + 2
    assert _snapshot(tmp_path) == before, "a second run changes nothing, backups included"


def test_the_first_backup_survives_a_second_apply_after_a_partial_run(tmp_path):
    module = _tree(tmp_path)
    plan = tmp_path / "usr/local/bin/model-plan"
    original = plan.read_bytes()
    assert _run(tmp_path, "--apply").returncode == 0
    assert open("%s.bak-%s" % (plan, SLUG), "rb").read() == original
    plan.write_bytes(original)                                           # as if the first run had stopped midway
    assert _run(tmp_path, "--apply").returncode == 0
    assert open("%s.bak-%s" % (plan, SLUG), "rb").read() == original, "the pristine file is not overwritten"


def test_a_live_file_that_has_drifted_stops_the_install_before_anything_is_written(tmp_path):
    module = _tree(tmp_path)
    plan = tmp_path / "usr/local/bin/model-plan"
    marker = "def slow_tail(item, pol):"
    assert plan.read_text().count(marker) == 1, "the line the change anchors on moved - update this test's anchor"
    plan.write_text(plan.read_text().replace(marker, marker + "  # drifted"))
    before = _snapshot(tmp_path)
    ran = _run(tmp_path, "--apply")
    assert ran.returncode != 0 and "drifted" in (ran.stderr + ran.stdout)
    assert _snapshot(tmp_path) == before, "nothing may be written when any hunk misses"


def test_a_callbacks_list_that_is_not_what_it_expects_stops_the_install(tmp_path):
    _tree(tmp_path)
    config = tmp_path / "etc/litellm/config.yaml"
    config.write_text(config.read_text().replace("  - rpm_gate.handler\n", ""))
    ran = _run(tmp_path, "--apply")
    assert ran.returncode != 0 and "callbacks list is not what this expects" in (ran.stderr + ran.stdout)
    assert not (tmp_path / "etc/litellm/lane_wait.py").exists()


def test_a_different_file_where_a_new_one_goes_and_a_changed_rpm_gate_are_never_touched(tmp_path):
    module = _tree(tmp_path)
    other = tmp_path / "etc/litellm/lane_wait.py"
    other.write_text("# somebody else's\n")
    ran = _run(tmp_path, "--apply")
    assert ran.returncode != 0 and "refusing to overwrite" in ran.stderr + ran.stdout
    assert other.read_text() == "# somebody else's\n"
    other.unlink()
    gate = tmp_path / "etc/litellm/rpm_gate.py"
    gate.write_text(gate.read_text() + "# a local edit\n")
    ran = _run(tmp_path, "--apply")
    assert ran.returncode != 0 and "look before going on" in ran.stderr + ran.stdout
    assert gate.exists()
    assert not (tmp_path / "etc/litellm/lane_wait.py").exists(), "nothing was written"


def test_rpm_gate_is_removed_only_in_a_separate_step_and_only_once_the_config_no_longer_lists_it(tmp_path):
    """Review 2026-10-04 must-fix 1: a gateway restarted between the install and the removal must start."""
    _tree(tmp_path)
    gate = tmp_path / "etc/litellm/rpm_gate.py"
    refused = _run(tmp_path, "--remove-rpm-gate", "--apply")
    assert refused.returncode != 0 and "still lists rpm_gate.handler" in refused.stderr + refused.stdout and gate.exists()
    assert _run(tmp_path, "--apply").returncode == 0 and gate.exists()
    dry = _run(tmp_path, "--remove-rpm-gate")
    assert dry.returncode == 0 and "would be removed" in dry.stdout and gate.exists()
    done = _run(tmp_path, "--remove-rpm-gate", "--apply")
    assert done.returncode == 0 and not gate.exists() and os.path.exists("%s.bak-%s" % (gate, SLUG))
    assert "already removed" in _run(tmp_path, "--remove-rpm-gate", "--apply").stdout
    rolled = _run(tmp_path, "--rollback", "--apply")
    assert rolled.returncode == 0 and gate.exists(), "rollback puts rpm_gate.py back BEFORE the callback line"
    assert "rpm_gate.handler" in (tmp_path / "etc/litellm/config.yaml").read_text()
    assert "model-plan --apply --write" in rolled.stdout


def test_nothing_is_written_while_a_model_plan_run_holds_the_planners_lock(tmp_path):
    """Review 2026-10-04 must-fix 1: apply and rollback wait for /run/model-plan.lock and give up with nothing written."""
    import fcntl
    _tree(tmp_path)
    (tmp_path / "run").mkdir()
    held = open(str(tmp_path / "run/model-plan.lock"), "w")
    fcntl.flock(held, fcntl.LOCK_EX)
    before = _snapshot(tmp_path)
    env = dict(os.environ, GATEWAY_NO_STALL_LOCK_WAIT="2")
    for args in (("--apply",), ("--rollback", "--apply")):
        ran = subprocess.run([sys.executable, SCRIPT, "--root", str(tmp_path)] + list(args), capture_output=True, text=True,
                             env=env)
        assert ran.returncode != 0 and "model-plan.lock is held by a running model-plan" in ran.stderr + ran.stdout
        assert {k: v for k, v in _snapshot(tmp_path).items() } == \
            {k: v for k, v in before.items() }
    held.close()
    assert _run(tmp_path, "--apply").returncode == 0


def test_rollback_puts_everything_back(tmp_path):
    module = _tree(tmp_path)
    before = _snapshot(tmp_path)
    assert _run(tmp_path, "--apply").returncode == 0
    dry = _run(tmp_path, "--rollback")
    assert dry.returncode == 0 and "nothing was changed" in dry.stdout
    rolled = _run(tmp_path, "--rollback", "--apply")
    assert rolled.returncode == 0, rolled.stderr + rolled.stdout
    after = {k: v for k, v in _snapshot(tmp_path).items() if ".bak-" not in k and ".rolled-back-" not in k}
    assert after == {k: v for k, v in before.items()}, sorted(set(after) ^ set(before))
    for repo, (live, _mode) in module.NEW.items():
        assert os.path.exists(str(tmp_path / live.lstrip("/")) + ".rolled-back-" + SLUG)


def test_the_script_stays_under_the_patch_script_ceiling_with_room_to_spare():
    assert os.path.getsize(SCRIPT) < 100 * 1024, "tests/test_patch_scripts_stay_small.py would fail it"
