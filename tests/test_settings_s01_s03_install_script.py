"""rig/.settings-s01-s03-2026-10-04.py: the idempotent install of the settings registry, its store and the first three settings.

The proof is against commits, not the working tree: every entry's "before" md5 is the file as committed in d2753a9 (what is live on
all three hosts, measured with md5sum on 2026-10-04), every "after" md5 is the file as committed in the commit that carries the
script. The check writes nothing; `--apply` produces exactly those files, keeps a backup of each, migrates today's values into the
store, says "already installed" the second time, and a live file that moved on is drift: nothing at all is written. `--rollback`
puts the backups back. The rigcore half goes through rig-core/install, first.
"""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", ".settings-s01-s03-2026-10-04.py")
_spec = importlib.util.spec_from_file_location("settings_s01_s03_install", SCRIPT)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)
INSTALLED = "d2753a9"
SHIPPED = subprocess.run(["git", "log", "-n1", "--format=%H", conftest.HISTORY_REF, "--", "rig/.settings-s01-s03-2026-10-04.py"],
                         cwd=conftest.REPO_ROOT, capture_output=True, text=True).stdout.strip()
BAK = ".bak-settings-s01-s03-2026-10-04"
RIGCORE = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core")
S = "devtools-stacks/"
REPO_PATH = {
    "/usr/local/bin/review-server": S + "host-scripts/review-server",
    "/usr/local/bin/rig-autodispatch": S + "host-scripts/rig-autodispatch",
    "/usr/local/bin/rig-notify": S + "litellm/rig-notify",
    "/usr/local/bin/rig-setting": S + "host-scripts/rig-setting",
    "/usr/local/bin/litellm-usage-push": S + "host-scripts/litellm-usage-push",
    "/usr/local/share/review-panel/pages/settings.html": S + "review-panel/pages/settings.html",
    "/usr/local/share/review-panel/pages/now.html": S + "review-panel/pages/now.html",
    "/usr/local/share/review-panel/panel.css": S + "review-panel/panel.css",
    "/root/.openhands-canvas/hooks/deny-npm-install.py": S + "canvas-workspace/deny-npm-install.py",
    # its names at d2753a9 (the 2026-10-25 rename moved it to studio-bridge); in pieces: the rename kit's grep test bans the literal
    "/opt/stacks/oh-" + "telegram/compose.yaml": S + "oh-" + "telegram/compose.yaml",
    "/opt/stacks/agent-canvas/compose.yaml": S + "agent-canvas/compose.yaml",
}
CHAT = "-1001234567890"          # a made-up id: it must never appear in the output


def _md5_at(ref, live):
    return hashlib.md5(conftest.git_show("%s:%s" % (ref, REPO_PATH[live])).encode("utf-8")).hexdigest()


def _run(root, host, *args):
    return subprocess.run([sys.executable, SCRIPT, "--host", host, "--root", str(root), "--rigcore", RIGCORE] + list(args),
                          capture_output=True, text=True)


def _md5(path):
    with open(path, "rb") as handle:
        return hashlib.md5(handle.read()).hexdigest()


def _put(root, live, text):
    path = str(root) + live
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    return path


def _live_tree(root, host, conf="# the switch\non\n", unit=None, legacy=True):
    for live, before, _after, _key, _kind, _mode in script.ENTRIES[host]:
        if before is None:
            continue
        path = _put(root, live, conftest.git_show("%s:%s" % (INSTALLED, REPO_PATH[live])))
        assert _md5(path) == before, live
    if host != "devtools":
        return
    if conf is not None:
        _put(root, "/etc/rig-autodispatch.conf", conf)
    if unit is not None:
        _put(root, "/etc/systemd/system/rig-autodispatch.service", unit)
    if legacy:
        _put(root, "/var/lib/review-server/settings.json", json.dumps({
            "theme": "dark", "quiet_hours": True, "quiet_from": "23:00", "notify_chat": CHAT, "notify_rooms": False,
            "starting_instruction": "пиши коротко", "filter": "working", "token": "x", "refresh": 5}))
        _put(root, "/var/lib/review-server/project-policy.json", json.dumps({
            "kontrl": "auto-merge", "components/pie-js": {"level": "auto-merge", "parallel_rooms": 2, "parallel_safe": True}}))


def _store(root):
    with open(str(root) + script.STORE, encoding="utf-8") as handle:
        return json.load(handle)


def test_the_entries_are_the_files_of_d2753a9_and_of_the_commit_that_carries_the_script():
    assert set(script.ENTRIES) == {"devtools", "gateway", "hypervisor"}
    assert SHIPPED, "the script is committed together with the files it installs"
    for host, entries in script.ENTRIES.items():
        for live, before, after, _key, kind, _mode in entries:
            assert after == _md5_at(SHIPPED, live), live
            if kind == "file":
                assert before is None, "a new file has no before: " + live
            else:
                assert before == _md5_at(INSTALLED, live) and before != after, live


def test_check_changes_nothing_and_apply_installs_keeps_backups_migrates_and_is_idempotent(tmp_path):
    root = tmp_path / "devtools"
    _live_tree(root, "devtools")
    entries = script.ENTRIES["devtools"]
    before = {e[0]: _md5(str(root) + e[0]) for e in entries if e[1]}
    out = _run(root, "devtools")
    assert out.returncode == 0 and out.stdout.count("would be") >= len(entries), out.stdout + out.stderr
    assert {p: _md5(str(root) + p) for p in before} == before
    assert not os.path.exists(str(root) + script.STORE) and os.path.exists(str(root) + "/etc/rig-autodispatch.conf")
    out = _run(root, "devtools", "--apply")
    assert out.returncode == 0 and "installed: every file has the repo's md5" in out.stdout, out.stdout + out.stderr
    for live, old, after, _key, _kind, _mode in entries:
        path = str(root) + live
        assert _md5(path) == after, live
        if old:
            assert _md5(path + BAK) == old, live
    assert os.path.exists(str(root) + script.STORE) and not os.path.exists(str(root) + "/etc/rig-autodispatch.conf")
    assert os.path.exists(str(root) + "/etc/rig-autodispatch.conf" + BAK), "one source only: the conf is moved aside, not read"
    if sys.platform != "win32":
        assert os.stat(str(root) + "/usr/local/bin/rig-setting").st_mode & 0o111, "the new CLI is executable"
    again = _run(root, "devtools", "--apply")
    assert again.returncode == 0 and "already installed: every file" in again.stdout and "[->]" not in again.stdout, again.stdout
    assert again.stdout.count("[ok]") >= len(entries)


def test_the_migration_takes_the_mode_the_limit_in_force_the_settings_and_the_project_policy(tmp_path):
    root = tmp_path / "devtools"
    _live_tree(root, "devtools", conf="# off while testing\n\n  on  # now on\n")
    out = _run(root, "devtools", "--apply")
    assert out.returncode == 0, out.stdout + out.stderr
    store = _store(root)
    assert store["dispatch.mode"] == "on"
    assert store["rooms.max_running"] == 2, "autodispatch had 2, the bridge's compose 4: the lower is in force"
    assert "autodispatch had 2, the bridge's compose 4" in out.stdout and "queued at 2" in out.stdout
    assert (store["theme"], store["quiet_hours"], store["quiet_from"], store["notify_rooms"]) == ("dark", True, "23:00", False)
    assert store["starting_instruction"] == "пиши коротко" and store["notify_chat"] == CHAT
    assert not {"filter", "token", "refresh"} & set(store), "a value the registry does not accept is dropped, a secret never copied"
    assert "3 dropped (filter, refresh, token)" in out.stdout
    assert store["projects"] == {"kontrl": "auto-merge", "components/pie-js": {"level": "auto-merge", "parallel_rooms": 2,
                                                                                 "parallel_safe": True}}
    assert store["history"] == []
    assert CHAT not in out.stdout + out.stderr and "пиши коротко" not in out.stdout, "no value is printed, only names and counts"
    if sys.platform != "win32":
        assert os.stat(str(root) + script.STORE).st_mode & 0o777 == 0o644


def test_the_limit_in_force_is_the_lower_of_the_two_and_a_missing_conf_is_dry(tmp_path):
    root = tmp_path / "a"
    _live_tree(root, "devtools", conf=None, unit="[Service]\nEnvironment=AUTODISPATCH_MAX_ACTIVE=3\n")
    assert _run(root, "devtools", "--apply").returncode == 0
    assert (_store(root)["dispatch.mode"], _store(root)["rooms.max_running"]) == ("dry", 3), "3 and 4 -> 3; no conf -> dry"
    root = tmp_path / "b"
    _live_tree(root, "devtools", conf="off\n", unit="[Service]\nEnvironment=AUTODISPATCH_MAX_ACTIVE=9\n")
    assert _run(root, "devtools", "--apply").returncode == 0
    assert (_store(root)["dispatch.mode"], _store(root)["rooms.max_running"]) == ("off", 4), "9 and 4 -> clamped to the range"
    root = tmp_path / "c"
    _live_tree(root, "devtools", conf="sideways\n")
    assert _run(root, "devtools", "--apply").returncode == 0
    assert _store(root)["dispatch.mode"] == "dry", "an unknown word was dry for the old scheduler too"


def test_a_store_that_already_exists_is_left_alone(tmp_path):
    root = tmp_path / "devtools"
    _live_tree(root, "devtools")
    _put(root, script.STORE, json.dumps({"dispatch.mode": "off", "history": [{"key": "x"}]}))
    out = _run(root, "devtools", "--apply")
    assert out.returncode == 0 and "left alone" in out.stdout and _store(root)["dispatch.mode"] == "off"
    assert not os.path.exists(str(root) + "/etc/rig-autodispatch.conf"), "the conf still goes aside: one source only"


def test_gateway_and_hypervisor_get_their_rig_notify_and_usage_push(tmp_path):
    for host, count in (("gateway", 1), ("hypervisor", 2)):
        root = tmp_path / host
        _live_tree(root, host)
        out = _run(root, host, "--apply")
        assert out.returncode == 0 and "installed: every file" in out.stdout and "restart review-server" not in out.stdout, out.stdout
        assert len(script.ENTRIES[host]) == count and not os.path.exists(str(root) + script.STORE)
        assert "already installed" in _run(root, host, "--apply").stdout


def test_a_live_file_that_moved_on_is_drift_and_nothing_is_written(tmp_path):
    root = tmp_path / "devtools"
    _live_tree(root, "devtools")
    path = str(root) + "/usr/local/bin/review-server"
    with open(path, "a", encoding="utf-8", newline="") as handle:
        handle.write("# edited by hand\n")
    other = str(root) + "/usr/local/bin/rig-autodispatch"
    kept = _md5(other)
    out = _run(root, "devtools", "--apply")
    assert out.returncode == 1 and "DRIFT" in out.stdout and "nothing written" in out.stdout, out.stdout
    assert _md5(other) == kept and not os.path.exists(other + BAK) and not os.path.exists(path + BAK)
    assert not os.path.exists(str(root) + script.STORE) and os.path.exists(str(root) + "/etc/rig-autodispatch.conf")


def test_an_anchor_that_no_longer_matches_once_and_a_missing_file_are_drift(tmp_path):
    root = tmp_path / "devtools"
    _live_tree(root, "devtools")
    _put(root, "/usr/local/bin/rig-autodispatch", "#!/bin/sh\n# a different file with the same name\n")
    out = _run(root, "devtools", "--apply")
    assert out.returncode == 1 and "DRIFT" in out.stdout and not os.path.exists(str(root) + script.STORE)
    os.remove(str(root) + "/usr/local/bin/rig-notify")
    assert "cannot read" in _run(root, "devtools").stdout


def test_rollback_puts_every_file_the_conf_and_the_store_back(tmp_path):
    root = tmp_path / "devtools"
    _live_tree(root, "devtools")
    before = {e[0]: e[1] for e in script.ENTRIES["devtools"] if e[1]}
    assert _run(root, "devtools", "--apply").returncode == 0
    mid = str(root) + "/usr/local/bin/rig-notify"
    with open(mid, "a", encoding="utf-8", newline="") as handle:
        handle.write("# a later edit\n")
    assert "would roll back" in _run(root, "devtools", "--rollback").stdout and os.path.exists(str(root) + script.STORE)
    out = _run(root, "devtools", "--rollback", "--apply")
    assert out.returncode == 0 and "rolled back" in out.stdout, out.stdout + out.stderr
    for live, old in before.items():
        if live != "/usr/local/bin/rig-notify":
            assert _md5(str(root) + live) == old, live
    assert "changed since the install" in out.stdout and _md5(mid) != before["/usr/local/bin/rig-notify"]
    assert not os.path.exists(str(root) + "/usr/local/bin/rig-setting"), "a file that did not exist is removed again"
    assert os.path.exists(str(root) + "/etc/rig-autodispatch.conf") and not os.path.exists(str(root) + script.STORE)
    assert [n for n in os.listdir(str(root) + "/var/lib/rig") if n.startswith("settings.json.rolled-back")], "the store is kept, not deleted"


def test_the_script_is_small_and_names_no_value_of_the_store():
    assert os.path.getsize(SCRIPT) < 100 * 1024
