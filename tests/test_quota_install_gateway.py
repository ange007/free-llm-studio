"""Tier 1: the gateway install script of the one quota state (rig/quota-one-state-gateway.py). The live files are stood in for,
under a temporary `--root`, by the files of origin/main at the script's BASE (read with `git show`); the new content is this
checkout. The files the change removes (the old readers) are not in git any more: fixtures with their md5 patched into the
script's REMOVE table. The live providers.yaml is stood in for by BASE's text plus the live file's ending (a comment block and
an empty `last_chance:`). The script runs in this process (`main(argv)`); nothing here touches a host or calls systemctl."""
import fcntl
import hashlib
import importlib.util
import os
import subprocess

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "quota-one-state-gateway.py")
TO = "TO_MD5_TO_FILL"
POLICY_REPO = "devtools-stacks/litellm/providers.yaml"
LIVE_ENDING = ("# Lane membership comment, as the panel leaves it: two lines above the key.\n"
               "# A scarce allowance is the last link.\n"
               "last_chance:\n")


def _module():
    spec = importlib.util.spec_from_file_location("t_quota_install_gateway", SCRIPT)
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
    return conftest.install_source("rig/quota-one-state-gateway.py", [row[0] for row in _module().ORDER], TO)


def _repo_bytes(repo):
    with open(os.path.join(_source(), *repo.split("/")), "rb") as handle:
        return _norm(handle.read())


def _put(root, live, data, mode):
    path = root + live
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)
    os.chmod(path, mode)


def _live_policy():
    base = _show("8c6e6db", POLICY_REPO)
    if base is None:
        pytest.skip("commit 8c6e6db is not in this checkout")
    return _norm(base).decode("utf-8") + LIVE_ENDING


@pytest.fixture
def gateway(tmp_path, monkeypatch):
    """(module, root): a fake gateway holding BASE's version of every file the script replaces, the old readers, and a
    live-shaped providers.yaml. The module's REMOVE table is patched to the fixtures' md5s."""
    pytest.importorskip("yaml")
    module = _module()
    root = str(tmp_path / "live")
    for repo, live, accepted, _mode in module.ORDER:
        if accepted is None:
            continue
        before = _show(module.BASE, repo)
        if before is None:
            pytest.skip("commit %s is not in this checkout" % module.BASE)
        _put(root, live, _norm(before), 0o755 if "/bin/" in live else 0o644)
    removals = []
    for number, (live, _md5_) in enumerate(module.REMOVE):
        data = ("# old reader %d: %s\n" % (number, live)).encode("utf-8")
        _put(root, live, data, 0o755 if "/bin/" in live else 0o644)
        removals.append((live, _md5(data)))
    monkeypatch.setattr(module, "REMOVE", removals)
    _put(root, module.POLICY, _live_policy().encode("utf-8"), 0o644)

    real_run = subprocess.run

    def guarded(command, *args, **kwargs):
        assert command[0] != "systemctl", "a --root run must never call systemctl"
        return real_run(command, *args, **kwargs)
    monkeypatch.setattr(module.subprocess, "run", guarded)
    return module, root


def _run(module, capsys, *args):
    try:
        code = module.main(list(args))
        message = ""
    except SystemExit as stop:
        code = stop.code
        message = str(stop.code) if isinstance(stop.code, str) else ""
    captured = capsys.readouterr()
    return (0 if code in (0, None) else 1), captured.out + captured.err + message


def _snapshot(root):
    """Every file under root except /run: path -> (bytes, mode)."""
    out = {}
    for base, _dirs, files in os.walk(root):
        for name in files:
            path = os.path.join(base, name)
            if path.startswith(root + "/run/"):
                continue
            with open(path, "rb") as handle:
                out[path[len(root):]] = (handle.read(), os.stat(path).st_mode & 0o7777)
    return out


def _install(module, capsys, root, *extra):
    return _run(module, capsys, "--root", root, "--source-dir", _source(), *extra)


def test_the_from_md5s_are_the_files_at_base():
    module = _module()
    for repo, _live, accepted, _mode in module.ORDER:
        if accepted is None:
            continue
        before = _show(module.BASE, repo)
        if before is None:
            pytest.skip("commit %s is not in this checkout" % module.BASE)
        assert _md5(_norm(before)) in accepted, "%s: the 'from' md5 is not origin/main's at %s" % (repo, module.BASE)


def test_the_registry_accepts_its_three_states_and_the_removals_are_listed():
    module = _module()
    registry = next(row for row in module.ORDER if row[0].endswith("providers-registry.json"))
    assert set(registry[2]) == {"bc64109a873c3e9e04da9e53933bb08e", "7179d9753ecf575ec14627ca1bca0fb6",
                                "1b879a027f766a73f5809451df945eb7"}
    assert len(module.REMOVE) == 9 and {live for live, _m in module.REMOVE} >= {
        "/usr/local/bin/opencode-usage", "/usr/local/bin/openrouter-watch", "/usr/local/bin/cloudflare-watch",
        "/etc/systemd/system/cloudflare-watch.timer"}


def test_new_modules_come_first_and_callers_last():
    module = _module()
    names = [os.path.basename(live) for _repo, live, _from, _mode in module.ORDER]
    assert names[:5] == ["quota_state.py", "quota_rows.py", "quota-watch", "quota-watch.service", "quota-watch.timer"]
    assert [row[2] for row in module.ORDER[:5]] == [None] * 5 and all(row[2] for row in module.ORDER[5:])
    assert len({live for _r, live, _f, _m in module.ORDER}) == len(module.ORDER)


def test_a_dry_run_writes_nothing(gateway, capsys):
    module, root = gateway
    before = _snapshot(root)
    code, text = _install(module, capsys, root)
    assert code == 0 and "nothing was written" in text, text
    assert before == _snapshot(root)
    assert not os.path.exists(root + "/run/model-plan.lock"), "a dry run does not take the planner's lock"


def test_apply_installs_everything_and_a_second_run_says_already_installed(gateway, capsys):
    module, root = gateway
    before = _snapshot(root)
    code, text = _install(module, capsys, root, "--apply")
    assert code == 0, text
    for repo, live, accepted, mode in module.ORDER:
        assert _md5(open(root + live, "rb").read()) == _md5(_repo_bytes(repo)), live
        if accepted is not None:
            assert open(root + live + ".bak-quota-one-state", "rb").read() == before[live][0], live
    assert os.stat(root + "/usr/local/bin/quota-watch").st_mode & 0o777 == 0o755
    assert os.stat(root + "/etc/litellm/quota_state.py").st_mode & 0o777 == 0o644
    assert os.stat(root + "/usr/local/bin/model-plan").st_mode & 0o777 == before["/usr/local/bin/model-plan"][1], "a tool keeps its mode"
    for live, _md5_ in module.REMOVE:
        assert not os.path.exists(root + live) and open(root + live + ".bak-quota-one-state", "rb").read() == before[live][0]
    assert open(root + module.POLICY + ".bak-quota-one-state", "rb").read() == before[module.POLICY][0]
    assert text.index("quota_state.py: written") < text.index("quota_gate.py: written") < text.index("opencode-usage: removed")
    assert "systemctl enable --now quota-watch.timer" in text and "quota-watch --print" in text and "model-plan --apply --write" in text
    assert "HYPERVISOR" in text and "left in place" in text
    stamp = _snapshot(root)
    mtimes = {path: os.stat(root + path).st_mtime_ns for path in stamp}
    code, again = _install(module, capsys, root, "--apply")
    assert code == 0 and "already installed" in again and "written" not in again and "removed (" not in again, again
    assert stamp == _snapshot(root) and mtimes == {path: os.stat(root + path).st_mtime_ns for path in stamp}


def test_a_live_file_that_drifted_stops_the_install_with_nothing_written(gateway, capsys):
    module, root = gateway
    with open(root + "/usr/local/bin/model-guard", "ab") as handle:
        handle.write(b"# edited by hand\n")
    before = _snapshot(root)
    code, text = _install(module, capsys, root, "--apply")
    assert code != 0 and "model-guard" in text and "nothing written" in text
    assert before == _snapshot(root)


def test_a_removal_that_is_not_the_old_reader_stops_the_install_with_nothing_written(gateway, capsys):
    module, root = gateway
    with open(root + "/usr/local/bin/cloudflare-watch", "ab") as handle:
        handle.write(b"# edited by hand\n")
    before = _snapshot(root)
    code, text = _install(module, capsys, root, "--apply")
    assert code != 0 and "cloudflare-watch" in text and "nothing written" in text
    assert before == _snapshot(root)


def test_a_policy_anchor_that_is_not_found_exactly_once_stops_the_install_with_nothing_written(gateway, capsys):
    module, root = gateway
    path = root + module.POLICY
    text = open(path, "rb").read().decode("utf-8")
    # the anchor twice (a duplicate key is still valid YAML): not "exactly once"
    open(path, "wb").write((text.rstrip("\n") + "\nflat_rate_providers:\n- opencode-go\n").encode("utf-8"))
    before = _snapshot(root)
    code, out = _install(module, capsys, root, "--apply")
    assert code != 0 and "flat_rate_providers" in out and "nothing written" in out
    assert before == _snapshot(root)


def test_a_run_that_stopped_half_way_resumes(gateway, capsys):
    module, root = gateway
    original = _snapshot(root)
    assert _install(module, capsys, root, "--apply")[0] == 0
    _put(root, "/usr/local/bin/model-plan", original["/usr/local/bin/model-plan"][0], 0o755)
    _put(root, "/usr/local/bin/opencode-usage", original["/usr/local/bin/opencode-usage"][0], 0o755)
    code, text = _install(module, capsys, root, "--apply")
    assert code == 0 and text.count(": written") == 1 and text.count(": removed (") == 1, text
    assert "model-plan: written" in text and "opencode-usage: removed" in text


def test_rollback_restores_every_file_byte_for_byte_and_removes_the_new_ones(gateway, capsys):
    module, root = gateway
    before = _snapshot(root)
    assert _install(module, capsys, root, "--apply")[0] == 0
    code, text = _run(module, capsys, "--root", root, "--rollback")
    assert code == 0 and "nothing was changed" in text and _snapshot(root) != before, "a rollback without --apply changes nothing"
    code, text = _run(module, capsys, "--root", root, "--rollback", "--apply")
    assert code == 0, text
    after = _snapshot(root)
    assert {k: v for k, v in after.items() if not k.endswith(".bak-quota-one-state")} == before
    assert not os.path.exists(root + "/etc/litellm/quota_state.py") and not os.path.exists(root + "/usr/local/bin/quota-watch")
    assert open(root + module.POLICY, "rb").read() == before[module.POLICY][0]
    assert "enable --now opencode-usage.timer" in text


def test_the_install_waits_for_a_running_planner_and_gives_up_without_writing(gateway, capsys, monkeypatch):
    module, root = gateway
    monkeypatch.setattr(module, "LOCK_WAIT", 1)
    monkeypatch.setattr(module.time, "sleep", lambda _s: None)
    lock = root + "/run/model-plan.lock"
    os.makedirs(os.path.dirname(lock), exist_ok=True)
    before = _snapshot(root)
    with open(lock, "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        code, text = _install(module, capsys, root, "--apply")
    assert code != 0 and "held by a running model-plan" in text
    assert before == _snapshot(root)


@pytest.mark.parametrize("variant", [0, 1, 2])
def test_each_accepted_registry_md5_installs(gateway, capsys, monkeypatch, variant):
    module, root = gateway
    registry = [i for i, row in enumerate(module.ORDER) if row[0].endswith("providers-registry.json")][0]
    stale = ('{"stale": %d}\n' % variant).encode("utf-8")
    _put(root, "/etc/litellm/providers-registry.json", stale, 0o644)
    order = list(module.ORDER)
    repo, live, accepted, mode = order[registry]
    assert len(accepted) == 3
    accepted = tuple(_md5(stale) if i == variant else md5 for i, md5 in enumerate(accepted))      # the variant's md5 stands in
    order[registry] = (repo, live, accepted, mode)
    monkeypatch.setattr(module, "ORDER", order)
    code, text = _install(module, capsys, root, "--apply")
    assert code == 0, text
    assert open(root + live, "rb").read() == _repo_bytes(repo)
    assert open(root + live + ".bak-quota-one-state", "rb").read() == stale


# ---- the policy patch ----------------------------------------------------------------------------------------------------

def _facts(text):
    import yaml
    data = yaml.safe_load(text)
    for key in ("last_hope", "flat_rate_providers", "opencode_purse", "copilot_owner_reserve"):
        assert key not in data, key
    assert data["paid"]["opencode-go"] is True
    assert "github_copilot" in data["lead"] and "github_copilot" in data["last_chance"]
    return data


def test_the_policy_patch_of_a_live_shaped_file_is_valid_idempotent_and_changes_only_what_it_names():
    pytest.importorskip("yaml")
    module = _module()
    live = _live_policy()
    assert "last_hope:" in live and live.endswith("last_chance:\n") and "opencode-go: false  # paid for" in live
    patched, notes = module.patch_policy(live)
    _facts(patched)
    assert len(notes) >= 6 and patched.count("\nlead:\n") == 1
    assert patched.index("\nlead:\n") < patched.index("# Lane membership comment, as the panel leaves it") < patched.index("\nlast_chance:\n")
    assert patched.endswith("last_chance:\n  github_copilot: 1\n")
    again, none = module.patch_policy(patched)
    assert again == patched and none == []
    kept = patched.replace("opencode-go: true   # owner switch; a used-up window is paused by the quota gate until its reset",
                           "opencode-go: false  # paid for; managed by opencode-usage")
    for gone in ("flat_rate_providers:\n- opencode-go\n", module.DEAD_COMMENT_BLOCK):
        assert gone not in kept
    assert "provenance:" in patched and "min_context: 25000" in patched and "chain_depth: 6" in patched


def test_the_policy_patch_adds_to_an_existing_lead_and_leaves_a_member_alone():
    pytest.importorskip("yaml")
    module = _module()
    live = _live_policy()
    stem = live[:-len("last_chance:\n")]
    lead_first = stem + "lead:\n  somebody: 1\nlast_chance:\n"
    patched, _notes = module.patch_policy(lead_first)
    data = _facts(patched)
    assert data["lead"] == {"somebody": 1, "github_copilot": 1}
    already = stem + "lead:\n  github_copilot: 2\nlast_chance:\n  github_copilot: 3\n"
    patched, _notes = module.patch_policy(already)
    data = _facts(patched)
    assert data["lead"] == {"github_copilot": 2} and data["last_chance"] == {"github_copilot": 3}


def test_the_policy_patch_refuses_a_missing_or_doubled_anchor():
    pytest.importorskip("yaml")
    module = _module()
    live = _live_policy()
    with pytest.raises(module.PolicyError):
        module.patch_policy(live.replace("opencode-go: false  # paid for; managed by opencode-usage", "opencode-go: false"))
    with pytest.raises(module.PolicyError):
        module.patch_policy(live + module.DEAD_COMMENT_BLOCK)
    with pytest.raises(module.PolicyError):
        module.patch_policy(live.replace("opencode_purse:\n", "opencode_purse:\n  extra: 1\n"))
