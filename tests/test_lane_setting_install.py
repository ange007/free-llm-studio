"""Tier 1: the gateway install script of the audit fixes and the lane setting (rig/one-lane-setting-and-paid-free-audit-gateway.py, LXC 104)
and the policy migration (rig/migrate-policy-to-lanes-gateway.py).

The live files are stood in for, under a temporary `--root`, by the files of origin/main at the script's BASE (`git show`); the new content is
this checkout. Nothing here touches a host. The 'from' md5s are the live files' (measured on 104 on 2026-10-06, equal to BASE) and are pinned to
BASE; the 'to' md5s are the repo's files - while the script still holds the placeholder the tests run a copy with the real ones written in.
"""
import fcntl
import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys

import pytest
import yaml

import conftest
from test_lane_policy import LEGACY

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "one-lane-setting-and-paid-free-audit-gateway.py")
MIGRATE = os.path.join(conftest.REPO_ROOT, "rig", "migrate-policy-to-lanes-gateway.py")
TO = "TO_MD5_TO_FILL"
SLUG = "lane-setting-gateway"
LITELLM = conftest.GATEWAY_DIR


def _load(path):
    spec = importlib.util.spec_from_file_location("t_lane_setting_" + str(abs(hash(path))), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _show(ref, repo):
    shown = subprocess.run(["git", "show", "%s:%s" % (ref, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
    return shown.stdout if shown.returncode == 0 else None


def _md5(data):
    return hashlib.md5(data).hexdigest()


def _source():
    """The files the script installs: as of the commit that last changed it (conftest.install_source)."""
    return conftest.install_source("rig/one-lane-setting-and-paid-free-audit-gateway.py", [row[0] for row in _load(SCRIPT).ORDER], TO)


def _repo_bytes(repo):
    with open(os.path.join(_source(), *repo.split("/")), "rb") as handle:
        return handle.read().replace(b"\r\n", b"\n")


def _base_bytes(module, repo):
    before = _show(module.BASE, repo)
    if before is None:
        pytest.skip("commit %s is not in this checkout" % module.BASE)
    return before.replace(b"\r\n", b"\n")


def _runnable(tmp_path):
    module = _load(SCRIPT)
    text = open(SCRIPT, encoding="utf-8").read()
    if TO not in text:
        return module, SCRIPT
    for repo, _live, _old, _new in module.ORDER:
        text = text.replace('"%s"' % TO, '"%s"' % _md5(_repo_bytes(repo)), 1)
    path = str(tmp_path / "gateway-install.py")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return _load(path), path


def _tree(tmp_path):
    module, script = _runnable(tmp_path)
    root = str(tmp_path / "live")
    for repo, live, old, _new in module.ORDER:
        if old == module.ABSENT:
            os.makedirs(os.path.dirname(root + live), exist_ok=True)
            continue
        path = root + live
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(_base_bytes(module, repo))
        os.chmod(path, 0o755 if "/bin/" in live else 0o644)
    return module, script, root


def _snapshot(root):
    out = {}
    for base, _dirs, files in os.walk(root):
        for name in files:
            if name == "model-plan.lock":
                continue                                         # the planner's lock file: created empty by a run
            path = os.path.join(base, name)
            with open(path, "rb") as handle:
                out[path[len(root):]] = (handle.read(), os.stat(path).st_mode & 0o7777)
    return out


def _run(script, *args, env=None):
    return subprocess.run([sys.executable, script] + list(args), capture_output=True, text=True,
                          env=dict(os.environ, **(env or {})))


def test_it_installs_the_new_reader_first_and_the_files_that_import_it_after():
    module = _load(SCRIPT)
    lives = [live for _r, live, _o, _n in module.ORDER]
    assert lives[:2] == ["/etc/litellm/lane_policy.py", "/etc/litellm/last_chance.py"], "a library before the commands that use it"
    assert module.ORDER[0][2] == module.ABSENT and all(old != module.ABSENT for _r, _l, old, _n in module.ORDER[1:])
    assert len(lives) == len(set(lives)) == 14 and "/usr/local/bin/provider-apply" in lives and "/usr/local/bin/quota-watch" in lives


def test_the_steps_rebuild_the_whole_catalogue_and_name_the_migration():
    steps = _load(SCRIPT).STEPS
    assert "model-catalog && provider-discover --all --merge" in steps
    assert "model-plan --apply --write" in steps and "migrate-policy-to-lanes-gateway.py" in steps and "litellm-reload" in steps


def test_the_from_md5s_are_the_files_at_base_and_the_to_md5s_are_this_checkouts_or_still_the_placeholder():
    module = _load(SCRIPT)
    for repo, _live, old, new, in module.ORDER:
        if old != module.ABSENT:
            assert old == _md5(_base_bytes(module, repo)), "%s: the 'from' md5 is not origin/main's at %s" % (repo, module.BASE)
        if new != TO:
            assert new == _md5(_repo_bytes(repo)), "%s: the 'to' md5 is not this checkout's" % repo


def test_unfilled_constants_stop_a_real_run_with_nothing_written(tmp_path):
    if TO not in open(SCRIPT, encoding="utf-8").read():
        pytest.skip("the constants are filled in")
    _module, _script, root = _tree(tmp_path)
    before = _snapshot(root)
    done = _run(SCRIPT, "--root", root, "--source-dir", _source(), "--apply")
    assert done.returncode != 0 and "not filled in" in (done.stdout + done.stderr) and before == _snapshot(root)


def test_a_dry_run_writes_nothing(tmp_path):
    _module, script, root = _tree(tmp_path)
    before = _snapshot(root)
    done = _run(script, "--root", root, "--source-dir", _source())
    assert done.returncode == 0, done.stdout + done.stderr
    assert "nothing was written" in done.stdout and done.stdout.count("to install") == 14 and before == _snapshot(root)


def test_apply_installs_keeps_the_first_backup_and_a_second_run_says_already_installed(tmp_path):
    module, script, root = _tree(tmp_path)
    before = _snapshot(root)
    first = _run(script, "--root", root, "--source-dir", _source(), "--apply")
    assert first.returncode == 0, first.stdout + first.stderr
    for repo, live, old, _new in module.ORDER:
        assert _md5(open(root + live, "rb").read()) == _md5(_repo_bytes(repo)), live
        if old == module.ABSENT:
            assert os.path.exists(root + live + ".new-" + SLUG) and not os.path.exists(root + live + ".bak-" + SLUG), "a new file has no backup"
            assert os.stat(root + live).st_mode & 0o7777 == 0o644
        else:
            assert open(root + live + ".bak-" + SLUG, "rb").read() == before[live][0], live
            assert os.stat(root + live).st_mode & 0o7777 == before[live][1], "a file keeps its mode"
    assert "litellm-reload" in first.stdout and "model-plan --check" in first.stdout and "lanes" in first.stdout
    assert os.path.exists(root + "/run/model-plan.lock"), "the planner's lock was taken for the write"
    stamp = {live: os.stat(root + live).st_mtime_ns for _r, live, _o, _n in module.ORDER}
    second = _run(script, "--root", root, "--source-dir", _source(), "--apply")
    assert second.returncode == 0 and "\nalready installed" in second.stdout and "written" not in second.stdout, second.stdout
    assert stamp == {live: os.stat(root + live).st_mtime_ns for _r, live, _o, _n in module.ORDER}


def test_a_run_that_stopped_half_way_resumes_and_does_not_back_up_a_new_file(tmp_path):
    module, script, root = _tree(tmp_path)
    repo, live = module.ORDER[0][0], module.ORDER[0][1]
    with open(root + live, "wb") as handle:
        handle.write(_repo_bytes(repo))
    done = _run(script, "--root", root, "--source-dir", _source(), "--apply")
    assert done.returncode == 0 and done.stdout.count("already installed") >= 1, done.stdout + done.stderr
    assert not os.path.exists(root + live + ".bak-" + SLUG)
    assert os.path.exists(root + module.ORDER[1][1] + ".bak-" + SLUG)


def test_a_live_file_that_is_neither_from_nor_to_stops_the_install_with_nothing_written(tmp_path):
    _module, script, root = _tree(tmp_path)
    with open(root + "/usr/local/bin/model-plan", "ab") as handle:
        handle.write(b"# edited by hand\n")
    before = _snapshot(root)
    done = _run(script, "--root", root, "--source-dir", _source(), "--apply")
    out = done.stdout + done.stderr
    assert done.returncode != 0 and "model-plan" in out and "DRIFTED" in out and "nothing written" in out and before == _snapshot(root)


def test_a_different_file_where_the_new_library_goes_is_not_overwritten(tmp_path):
    module, script, root = _tree(tmp_path)
    with open(root + module.ORDER[0][1], "w") as handle:
        handle.write("# somebody else's lane_policy\n")
    before = _snapshot(root)
    done = _run(script, "--root", root, "--source-dir", _source(), "--apply")
    assert done.returncode != 0 and "DRIFTED" in done.stdout + done.stderr and before == _snapshot(root)


def test_a_source_that_is_not_what_the_script_installs_or_does_not_compile_is_refused(tmp_path):
    module, script, root = _tree(tmp_path)
    source = tmp_path / "src"
    for repo, _live, _old, _new in module.ORDER:
        target = source / repo
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(os.path.join(_source(), *repo.split("/")), target)
    before = _snapshot(root)
    with open(str(source / module.ORDER[3][0]), "ab") as handle:
        handle.write(b"\n# another ref\n")
    done = _run(script, "--root", root, "--source-dir", str(source), "--apply")
    assert done.returncode != 0 and "nothing written" in (done.stdout + done.stderr) and before == _snapshot(root)
    shutil.copy(os.path.join(_source(), *module.ORDER[3][0].split("/")), str(source / module.ORDER[3][0]))
    with open(str(source / module.ORDER[0][0]), "ab") as handle:
        handle.write(b"def broken(:\n")
    done = _run(script, "--root", root, "--source-dir", str(source), "--apply")
    assert done.returncode != 0 and before == _snapshot(root)


def test_a_model_plan_in_progress_holds_the_lock_and_nothing_is_written(tmp_path):
    _module, script, root = _tree(tmp_path)
    lock = os.path.join(root, "run", "model-plan.lock")
    os.makedirs(os.path.dirname(lock))
    with open(lock, "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        before = _snapshot(root)
        done = _run(script, "--root", root, "--source-dir", _source(), "--apply", env={"LANE_SETTING_LOCK_WAIT": "1"})
        assert done.returncode != 0 and "is held by a running model-plan" in (done.stdout + done.stderr)
        assert before == _snapshot(root)


def test_the_source_can_come_as_a_tar_on_stdin(tmp_path):
    module, script, root = _tree(tmp_path)
    archive = tmp_path / "src.tar"
    subprocess.run(["tar", "-cf", str(archive), "-C", _source()] + [repo for repo, _l, _o, _n in module.ORDER], check=True)
    done = _run(script, "--root", root, "--source-tar", str(archive), "--apply")
    assert done.returncode == 0, done.stdout + done.stderr
    for repo, live, _old, _new in module.ORDER:
        assert _md5(open(root + live, "rb").read()) == _md5(_repo_bytes(repo)), live


def test_rollback_restores_every_file_byte_for_byte_and_removes_the_new_library(tmp_path):
    module, script, root = _tree(tmp_path)
    before = _snapshot(root)
    assert _run(script, "--root", root, "--source-dir", _source(), "--apply").returncode == 0
    dry = _run(script, "--root", root, "--rollback")
    assert dry.returncode == 0 and "would restore" in dry.stdout and "nothing was changed" in dry.stdout
    undone = _run(script, "--root", root, "--rollback", "--apply")
    assert undone.returncode == 0, undone.stdout + undone.stderr
    assert not os.path.exists(root + module.ORDER[0][1]), "the file this install created is gone"
    after = {k: v for k, v in _snapshot(root).items() if not k.endswith((".bak-" + SLUG, ".new-" + SLUG))}
    assert after == before


# ------------------------------------------------------------------------------------------------ the policy migration

def _policy_tree(tmp_path, text=LEGACY):
    root = tmp_path / "live"
    lib = root / "etc" / "litellm"
    lib.mkdir(parents=True)
    for name in ("lane_policy.py", "provider_map.py", "providers-registry.json", "identity.py"):      # provider_map imports identity (a helper, beside it or in the lib)
        shutil.copy(conftest.gateway_file(name) if name != "identity.py" else os.path.join(conftest.GATEWAY_LIB, name), str(lib / name))
    (lib / "providers.yaml").write_text(text)
    return str(root), lib / "providers.yaml"


def test_the_migration_dry_run_prints_the_lanes_and_changes_nothing(tmp_path):
    root, policy = _policy_tree(tmp_path)
    done = _run(MIGRATE, "--root", root)
    assert done.returncode == 0, done.stdout + done.stderr
    assert policy.read_text() == LEGACY and "nothing was written" in done.stdout
    assert "lanes:" in done.stdout and "github_copilot" in done.stdout and "implied by lanes" in done.stdout


def test_the_migration_writes_the_lanes_keeps_the_backup_and_is_idempotent_and_reversible(tmp_path):
    root, policy = _policy_tree(tmp_path)
    done = _run(MIGRATE, "--root", root, "--apply")
    assert done.returncode == 0, done.stdout + done.stderr
    migrated = yaml.safe_load(policy.read_text())
    assert not {"paid", "lead", "last_chance", "last_hope"} & set(migrated) and set(migrated["lanes"]) >= {"github_copilot", "groq", "opencode-go"}
    assert migrated["min_context"] == 25000 and migrated["enabled"][0] == "nim"
    assert (policy.parent / "providers.yaml.bak-lanes-migration").read_text() == LEGACY
    assert os.path.exists(root + "/run/model-plan.lock")
    again = _run(MIGRATE, "--root", root, "--apply")
    assert again.returncode == 0 and "already migrated" in again.stdout
    back = _run(MIGRATE, "--root", root, "--rollback", "--apply")
    assert back.returncode == 0 and policy.read_text() == LEGACY, back.stdout + back.stderr


def test_a_policy_edited_after_the_migration_is_not_rolled_back_over_the_edit(tmp_path):
    root, policy = _policy_tree(tmp_path)
    assert _run(MIGRATE, "--root", root, "--apply").returncode == 0
    edited = policy.read_text() + "min_steps_per_minute: 4\n"
    policy.write_text(edited)
    refused = _run(MIGRATE, "--root", root, "--rollback", "--apply")
    assert refused.returncode != 0 and "changed after the migration" in refused.stdout + refused.stderr and policy.read_text() == edited
    forced = _run(MIGRATE, "--root", root, "--rollback", "--apply", "--force")
    assert forced.returncode == 0 and policy.read_text() == LEGACY


def test_the_migration_needs_the_installed_reader(tmp_path):
    root, policy = _policy_tree(tmp_path)
    os.remove(str(policy.parent / "lane_policy.py"))
    done = _run(MIGRATE, "--root", root, "--apply")
    assert done.returncode != 0 and "is not installed" in done.stdout + done.stderr and policy.read_text() == LEGACY
