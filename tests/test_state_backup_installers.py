"""rig/state-backup-<host>.py: the four idempotent installers of the state backup (hypervisor, gateway, devtools, apphost).

Each is one self-contained file (piped to its host over ssh; the host has no checkout) with the files it installs embedded. Tier 1: every
installer, run under --root in a temp directory, makes backups, writes only with --apply, says "already installed" on a second run,
refuses a drifted file, and rolls back. The embedded copies are the repo's files (md5), the shared block is identical in all four, rest-server
is checksum-pinned, and nothing here generates, stores or asks for the owner's passphrase.
"""
import hashlib
import io
import os
import stat
import sys
import urllib.request

import pytest

import conftest

HOSTS = ["hypervisor", "gateway", "devtools", "apphost"]


def path_of(host):
    return conftest.REPO_ROOT + "/rig/state-backup-%s.py" % host


def load(host):
    return conftest._load_module_from_path(path_of(host), "sb_" + host, {})


def md5_file(rel):
    with open(os.path.join(conftest.REPO_ROOT, rel), "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


def run(mod, monkeypatch, capsys, *args):
    monkeypatch.setattr(sys, "argv", ["installer"] + list(args))
    rc = mod.main()
    return rc, capsys.readouterr().out


@pytest.mark.parametrize("host", HOSTS)
def test_the_embedded_files_are_the_repos_files_and_their_md5s_match(host):
    mod = load(host)
    assert mod.TO_MD5, host
    for repo, expect in mod.TO_MD5.items():
        assert expect == md5_file(repo), "%s: rebuild with rig/state-backup/build.sh" % repo
        assert hashlib.md5(mod.CONTENT[repo].encode("utf-8")).hexdigest() == expect
    declared = {repo for repo, _live, _before, _mode, _co in mod.FILES}
    assert declared == set(mod.TO_MD5) | set(mod.GENERATED)


def test_the_shared_installer_block_is_identical_in_all_four_and_is_the_common_file():
    marker = "# ---- shared installer"
    blocks = []
    for host in HOSTS:
        text = open(path_of(host), encoding="utf-8").read()
        blocks.append(text[text.index(marker):])
    common = open(conftest.REPO_ROOT + "/rig/state-backup/common.py", encoding="utf-8").read()
    assert all(b == common for b in blocks)


@pytest.mark.parametrize("host", HOSTS)
def test_a_dry_run_writes_nothing_and_says_what_it_would_do(host, tmp_path, monkeypatch, capsys):
    mod = load(host)
    rc, out = run(mod, monkeypatch, capsys, "--root", str(tmp_path))
    assert rc == 0 and "would: write /usr/local/bin/rig-backup" in out and "nothing was written" in out
    assert not os.path.exists(str(tmp_path / "usr"))


@pytest.mark.parametrize("host", HOSTS)
def test_apply_installs_then_a_second_run_is_already_installed(host, tmp_path, monkeypatch, capsys):
    mod = load(host)
    rc, out = run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--apply")
    assert rc == 0
    tool = tmp_path / "usr" / "local" / "bin" / "rig-backup"
    assert tool.read_text() == mod.CONTENT["devtools-stacks/host-scripts/rig-backup"]
    assert stat.S_IMODE(tool.stat().st_mode) == 0o755
    assert stat.S_IMODE((tmp_path / "etc" / "rig-backup" / "config.toml").stat().st_mode) == 0o600
    assert stat.S_IMODE((tmp_path / "etc" / "rig-backup").stat().st_mode) == 0o700, "the key directory is born 0700"
    assert stat.S_IMODE((tmp_path / "var" / "lib" / "rig-backup").stat().st_mode) == 0o700
    rc, out = run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--apply")
    assert rc == 0 and "already installed" in out and "written" not in out.replace("nothing was written", "")


@pytest.mark.parametrize("host", HOSTS)
def test_a_drifted_file_stops_everything_and_nothing_is_written(host, tmp_path, monkeypatch, capsys):
    mod = load(host)
    drifted = tmp_path / "usr" / "local" / "bin" / "rig-backup"
    drifted.parent.mkdir(parents=True)
    drifted.write_text("#!/bin/sh\necho somebody else's\n")
    rc, out = run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--apply")
    assert rc == 1 and "DRIFT" in out and "nothing written" in out
    assert drifted.read_text().startswith("#!/bin/sh") and not (tmp_path / "etc" / "rig-backup.d").exists()


@pytest.mark.parametrize("host", HOSTS)
def test_rollback_removes_what_the_install_created_and_keeps_the_credentials_config(host, tmp_path, monkeypatch, capsys):
    mod = load(host)
    run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--apply")
    rc, out = run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--rollback")
    assert rc == 0 and "nothing was changed" in out and (tmp_path / "usr" / "local" / "bin" / "rig-backup").exists()
    rc, out = run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--rollback", "--apply")
    assert rc == 0 and not (tmp_path / "usr" / "local" / "bin" / "rig-backup").exists()
    assert (tmp_path / "etc" / "rig-backup" / "config.toml").exists(), "it may hold the host's credentials: kept"


def test_a_replaced_file_keeps_its_first_backup_and_rollback_restores_it(tmp_path, monkeypatch, capsys):
    mod = load("apphost")
    live = tmp_path / "usr" / "local" / "bin" / "rig-notify"
    live.parent.mkdir(parents=True)
    old = "#!/usr/bin/env python3\nprint('old rig-notify')\n"
    live.write_text(old)
    files = [(r, l, hashlib.md5(old.encode()).hexdigest() if l.endswith("rig-notify") else b, m, c) for r, l, b, m, c in mod.FILES]
    monkeypatch.setattr(mod, "FILES", files)
    rc, out = run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--apply")
    assert rc == 0
    assert live.read_text() == mod.CONTENT["devtools-stacks/litellm/rig-notify"]
    assert open(str(live) + ".bak-state-backup").read() == old
    run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--rollback", "--apply")
    assert live.read_text() == old


def test_the_apphost_rig_notify_from_md5_is_the_file_the_host_runs_and_differs_from_the_repos():
    mod = load("apphost")
    entry = [f for f in mod.FILES if f[1] == "/usr/local/bin/rig-notify"][0]
    assert entry[2] == "57a283231ac8db7e0a9eac58ea6f5d17", "measured on 105 on 2026-10-05; equal to origin/main commit 7193f5a"
    assert entry[2] != md5_file(entry[0])


@pytest.mark.parametrize("host", ["hypervisor", "gateway", "devtools"])
def test_the_preconditions_name_the_notify_with_the_critical_severity(host):
    mod = load(host)
    assert ("/usr/local/bin/rig-notify", md5_file("devtools-stacks/litellm/rig-notify")) in mod.REQUIRE


def test_the_hypervisor_prints_the_owner_instruction_once_and_never_the_passphrase(tmp_path, monkeypatch, capsys):
    mod = load("hypervisor")
    rc, out = run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--apply")
    assert out.count("OWNER ACTION") == 1
    assert "restic -r /mnt/backup/restic/$h --password-file /etc/rig-backup/repos/$h.key key add --user owner" in out
    assert "ssh -t root@192.168.1.152" in out and "gateway devtools apphost" in out
    rc, out = run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--apply")
    assert "OWNER ACTION" not in out
    source = open(path_of("hypervisor"), encoding="utf-8").read()
    for bad in ("getpass", "--new-password-file", "input(", "owner.key"):
        assert bad not in source, bad


def test_rest_server_is_checksum_pinned_and_a_wrong_download_is_refused(monkeypatch):
    mod = load("hypervisor")
    assert len(mod.REST_SHA256) == 64 and int(mod.REST_SHA256, 16)
    assert mod.REST_VERSION in mod.REST_URL and mod.REST_URL.startswith("https://github.com/restic/rest-server/releases/download/")

    class Fake:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"not the release"

    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout=0: Fake())
    with pytest.raises(SystemExit) as err:
        mod.rest_do(mod.Ctx("", False))
    assert "NOT installed" in str(err.value)
    assert not os.path.exists("/usr/local/bin/rest-server.tmp-state-backup")


def test_the_weekly_job_and_the_nightly_exclude_say_what_the_owner_decided():
    mod = load("hypervisor")
    calls = []

    class Ctx:
        def run(self, argv, **kw):
            calls.append(argv)
            return type("D", (), {"returncode": 0, "stdout": ""})()

        def path(self, p):
            return p
    mod.weekly_do(Ctx())
    argv = calls[0]
    assert argv[:3] == ["pvesh", "create", "/cluster/backup"]
    assert argv[argv.index("--vmid") + 1] == "104,109,105" and argv[argv.index("--prune-backups") + 1] == "keep-last=1"
    excludes = [argv[i + 1] for i, a in enumerate(argv) if a == "--exclude-path"]
    assert "/root/.openhands-canvas/agent-canvas/bash_events" in excludes and "/var/lib/containerd" in excludes
    assert argv[argv.index("--id") + 1] == "rig-weekly"
    # the nightly jobs are NOT touched by the install: only the final step, run by the operator, removes them
    assert not [c for c in calls if "delete" in c]



def drop_script():
    return conftest._load_module_from_path(conftest.REPO_ROOT + "/rig/state-backup-drop-nightly-vzdump.py", "sb_drop", {})


def pvesh_create_options():
    """The option names `pvesh create /cluster/backup` accepts: recorded read-only from `pvesh usage /cluster/backup -v` on serv1 (PVE 9.1.2,
    2026-10-05), tests/fixtures/pvesh-cluster-backup-usage.txt. The earlier tests mocked pvesh, so they could not see that `--type` is not one."""
    import re
    text = open(conftest.REPO_ROOT + "/tests/fixtures/pvesh-cluster-backup-usage.txt", encoding="utf-8").read()
    names = set(re.findall(r"(?m)^  --([a-z][a-z-]*)\b", text))
    assert {"id", "schedule", "vmid", "storage", "exclude-path", "prune-backups", "node", "script"} <= names
    return names


def option_names(argv):
    return {a[2:] for a in argv if a.startswith("--")}


def recorded_jobs():
    import json
    return json.load(open(conftest.REPO_ROOT + "/tests/fixtures/pvesh-cluster-backup-jobs.json", encoding="utf-8"))


def test_pvesh_create_has_no_type_option_in_the_recorded_usage():
    assert "type" not in pvesh_create_options() and "next-run" not in pvesh_create_options()


def test_the_weekly_job_creation_uses_only_options_pvesh_create_accepts():
    mod = load("hypervisor")
    calls = []

    class Ctx:
        def run(self, argv, **kw):
            calls.append(argv)
            return type("D", (), {"returncode": 0, "stdout": ""})()
    mod.weekly_do(Ctx())
    argv = calls[0]
    assert "--type" not in argv
    assert option_names(argv) <= pvesh_create_options(), option_names(argv) - pvesh_create_options()


def test_recreating_each_recorded_job_uses_only_options_pvesh_create_accepts():
    drop = drop_script()
    jobs = recorded_jobs()
    assert [j["id"] for j in jobs] == ["rig-nightly", "home-nightly"] and all(j["type"] == "vzdump" for j in jobs)
    for job in jobs:
        argv = drop.job_to_argv(job)
        assert option_names(argv) <= pvesh_create_options(), (job["id"], option_names(argv) - pvesh_create_options())
        assert argv[argv.index("--id") + 1] == job["id"] and argv[argv.index("--vmid") + 1] == job["vmid"]
    nightly = drop.job_to_argv(jobs[0])
    assert nightly[nightly.index("--exclude-path") + 1] == "/var/lib/containerd" and nightly[nightly.index("--prune-backups") + 1] == "keep-last=1"


def test_the_stale_check_is_left_to_the_drop_step_the_install_does_not_relax_it():
    mod = load("hypervisor")
    assert not [f for f in mod.FILES if "stale-check" in f[1]], "the install keeps the nightly limit while the nightly job still runs"
    assert not os.path.exists(conftest.REPO_ROOT + "/devtools-stacks/host-scripts/rig-backup-stale-check.service")


# --------------------------------------------------------------------------- the final step: what it drops, what it requires

NIGHTLY = {"id": "rig-nightly", "type": "vzdump", "schedule": "03:30", "vmid": "110,104,109,105", "storage": "backup",
           "prune-backups": {"keep-last": "1"}, "exclude-path": ["/var/lib/containerd"], "enabled": 1, "next-run": 1791160200,
           "script": "/usr/local/bin/rig-backup-notify", "node": "serv1"}
HOME = {"id": "home-nightly", "type": "vzdump", "schedule": "04:30", "vmid": "100,101", "storage": "backup", "enabled": 1}
WEEKLY = {"id": "rig-weekly", "type": "vzdump", "schedule": "sun 06:30", "vmid": "104,109,105", "storage": "backup", "node": "serv1"}


def armed(drop, monkeypatch, tmp_path, **over):
    """Every precondition met, every path under tmp_path; returns the list of commands the script ran."""
    ran = []
    monkeypatch.setattr(drop, "jobs", lambda: {"rig-nightly": NIGHTLY, "home-nightly": HOME, "rig-weekly": WEEKLY})
    monkeypatch.setattr(drop, "verify_state", lambda prefix, now=None: (True, "restore check ok"))
    monkeypatch.setattr(drop, "weekly_state", lambda job, now=None, **kw: (True, []))
    monkeypatch.setattr(drop, "check_state", lambda now=None, path=None: (True, "check ok"))
    monkeypatch.setattr(drop, "DECISIONS", str(tmp_path / "decisions.json"))
    monkeypatch.setattr(drop, "SAVED", str(tmp_path / "saved.json"))
    monkeypatch.setattr(drop, "STALE_DROPIN", str(tmp_path / "dropin" / "weekly.conf"))
    monkeypatch.setattr(drop, "run", lambda argv, **kw: ran.append(argv) or type("D", (), {"returncode": 0, "stdout": ""})())
    for name, value in over.items():
        monkeypatch.setattr(drop, name, value)
    drop.record_decision("110", "rebuildable", "models are re-pulled, the unit drop-ins are written by the installer", str(tmp_path / "decisions.json"))
    return ran


def go(drop, monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["x"] + list(args))
    return drop.main()


def test_the_final_step_drops_only_rig_nightly_and_never_home_nightly(monkeypatch, tmp_path, capsys):
    drop = drop_script()
    assert drop.DROP == ["rig-nightly"] and drop.KEEP == "rig-weekly" and "home-nightly" not in drop.DROP
    ran = armed(drop, monkeypatch, tmp_path)
    assert go(drop, monkeypatch) == 0 and not ran, "report only: nothing runs"
    with pytest.raises(SystemExit):
        go(drop, monkeypatch, "--apply")
    assert not ran
    assert go(drop, monkeypatch, "--apply", "--i-have-seen-the-restore-check-pass") == 0
    deletes = [a for a in ran if a[:2] == ["pvesh", "delete"]]
    assert deletes == [["pvesh", "delete", "/cluster/backup/rig-nightly"]]
    import json
    assert [j["id"] for j in json.load(open(str(tmp_path / "saved.json")))] == ["rig-nightly"]
    text = open(conftest.REPO_ROOT + "/rig/state-backup-drop-nightly-vzdump.py", encoding="utf-8").read()
    assert "vzdump-qemu-100" not in text.split("After it")[1] and "vzdump-lxc-101" not in text.split("After it")[1], "HA and runtipi archives are never deleted"


def test_the_stale_check_limit_is_relaxed_by_the_drop_step_to_the_weekly_guests_only(monkeypatch, tmp_path):
    drop = drop_script()
    armed(drop, monkeypatch, tmp_path)
    assert go(drop, monkeypatch, "--apply", "--i-have-seen-the-restore-check-pass") == 0
    dropin = (tmp_path / "dropin" / "weekly.conf").read_text()
    assert "--vmids 104,109,105 --max-age-hours 192" in dropin and "\nExecStart=\n" in dropin
    assert "110" not in dropin
    # a rollback puts the job back and removes the drop-in
    ran = armed(drop, monkeypatch, tmp_path)
    assert go(drop, monkeypatch, "--rollback", "--apply") == 0
    assert not (tmp_path / "dropin" / "weekly.conf").exists()
    created = [a for a in ran if a[:3] == ["pvesh", "create", "/cluster/backup"]]
    assert len(created) == 1 and created[0][created[0].index("--id") + 1] == "rig-nightly" and "--type" not in created[0]
    assert option_names(created[0]) <= pvesh_create_options()


def test_the_final_step_refuses_when_a_host_has_no_passed_restore_check_or_the_weekly_job_is_missing(monkeypatch, tmp_path, capsys):
    drop = drop_script()
    armed(drop, monkeypatch, tmp_path)
    monkeypatch.setattr(drop, "jobs", lambda: {"rig-nightly": NIGHTLY})
    monkeypatch.setattr(drop, "verify_state", lambda prefix, now=None: (prefix != ["pct", "exec", "104", "--"], "x"))
    assert go(drop, monkeypatch, "--apply", "--i-have-seen-the-restore-check-pass") == 1
    out = capsys.readouterr().out
    assert "REFUSED" in out and "rig-weekly" in out and "gateway" in out


def test_a_restore_check_record_older_than_35_days_or_failed_does_not_count(monkeypatch):
    drop = drop_script()
    import json
    now = 1_800_000_000.0
    fake = lambda rec: (lambda argv, **kw: type("D", (), {"returncode": 0, "stdout": json.dumps(rec)})())
    monkeypatch.setattr(drop, "run", fake({"ok": True, "at": now - 3 * 86400, "date": "d"}))
    assert drop.verify_state(None, now)[0] is True
    monkeypatch.setattr(drop, "run", fake({"ok": True, "at": now - 40 * 86400, "date": "d"}))
    assert drop.verify_state(None, now)[0] is False
    monkeypatch.setattr(drop, "run", fake({"ok": False, "at": now, "date": "d"}))
    assert drop.verify_state(None, now)[0] is False


def test_a_guest_agent_exec_record_is_unwrapped_and_its_exit_code_counts(monkeypatch):
    drop = drop_script()
    import json
    now = 1_800_000_000.0
    rec = json.dumps({"ok": True, "at": now - 86400, "date": "d"})

    def agent(code):
        return lambda argv, **kw: type("D", (), {"returncode": 0, "stdout": json.dumps({"exitcode": code, "exited": 1, "out-data": rec if code == 0 else ""})})()
    monkeypatch.setattr(drop, "run", agent(0))
    assert drop.verify_state(["qm", "guest", "exec", "105", "--"], now)[0] is True
    monkeypatch.setattr(drop, "run", agent(1))
    assert drop.verify_state(["qm", "guest", "exec", "105", "--"], now)[0] is False


def test_the_check_record_must_prove_the_owner_slots_and_the_offsite_upload(tmp_path):
    drop = drop_script()
    import json
    now = 1_800_000_000.0
    path = tmp_path / "last-check.json"

    def state(**rec):
        base = {"ok": True, "at": now - 86400, "date": "d", "owner_slots_ok": True, "offsite_ok": True, "problems": []}
        base.update(rec)
        path.write_text(json.dumps(base))
        return drop.check_state(now, str(path))
    assert drop.check_state(now, str(tmp_path / "nothing"))[0] is False, "no record"
    assert state()[0] is True
    assert state(owner_slots_ok=False)[0] is False
    ok, why = state(offsite_ok=False, problems=["off-site: no upload record"])
    assert ok is False and "off-site" in why
    assert state(ok=False, problems=["x: restic check exited 1"])[0] is False
    assert state(at=now - 40 * 86400)[0] is False, "older than 35 days"


def test_the_weekly_job_must_have_run_ok_recently_and_left_an_archive_for_each_guest(tmp_path):
    drop = drop_script()
    import json
    now = 1_800_000_000.0
    started = int(now - 2 * 86400)
    state = tmp_path / "vzdump-%s.json"

    def job_state(msg="OK", st="stopped", start=started):
        (tmp_path / "vzdump-rig-weekly.json").write_text(json.dumps({"upid": "UPID:serv1:000E2CDC:06B6E068:%X:vzdump::root@pam:" % start, "msg": msg, "state": st}))
    have = {"104": started + 600, "109": started + 1200, "105": started + 1800}
    job_state()
    assert drop.weekly_state(WEEKLY, now, str(state), have) == (True, [])
    assert drop.weekly_state(WEEKLY, now, str(state), {"104": have["104"], "109": have["109"]})[0] is False, "no archive for 105"
    assert drop.weekly_state(WEEKLY, now, str(state), dict(have, **{"105": started - 5 * 86400}))[0] is False, "105's archive predates the run"
    job_state(msg="job errors")
    assert drop.weekly_state(WEEKLY, now, str(state), have)[0] is False
    job_state(start=int(now - 9 * 86400))
    assert drop.weekly_state(WEEKLY, now, str(state), have)[0] is False, "the last run is older than 8 days"
    (tmp_path / "vzdump-rig-weekly.json").unlink()
    ok, why = drop.weekly_state(WEEKLY, now, str(state), have)
    assert ok is False and "never run" in why[0]


def test_a_guest_no_weekly_job_and_no_kept_job_covers_needs_a_recorded_decision(monkeypatch, tmp_path, capsys):
    drop = drop_script()
    have = {"rig-nightly": NIGHTLY, "home-nightly": HOME, "rig-weekly": WEEKLY}
    assert drop.needing_decision(have) == ["110"], "104, 109, 105 are in the weekly job; 100 and 101 stay in home-nightly"
    ran = armed(drop, monkeypatch, tmp_path)
    (tmp_path / "decisions.json").unlink()
    assert go(drop, monkeypatch, "--apply", "--i-have-seen-the-restore-check-pass") == 1
    out = capsys.readouterr().out
    assert "guest 110" in out and "NO DECISION" in out and "REFUSED" in out
    assert not [a for a in ran if "delete" in a]
    assert go(drop, monkeypatch, "--record-decision", "110", "--decision", "rebuildable", "--reason", "models are re-pulled") == 0
    assert drop.decisions(str(tmp_path / "decisions.json"))["110"]["decision"] == "rebuildable"
    assert (tmp_path / "decisions.json").stat().st_mode & 0o077 == 0
    assert go(drop, monkeypatch, "--apply", "--i-have-seen-the-restore-check-pass") == 0
    assert [a for a in ran if a[:2] == ["pvesh", "delete"]]
    with pytest.raises(SystemExit):
        go(drop, monkeypatch, "--record-decision", "110", "--decision", "rebuildable")


# --------------------------------------------------------------------------- rollback order, the repository host's limits, the off-site sync

def test_rollback_undoes_the_steps_before_it_deletes_the_unit_files(tmp_path, monkeypatch, capsys):
    """`systemctl disable --now` needs the unit file it stops: with the file gone first, the units stayed loaded and running."""
    mod = load("gateway")
    seen = []
    unit = tmp_path / "etc" / "systemd" / "system" / "rig-backup.timer"
    monkeypatch.setattr(mod, "STEPS", [{"label": "stop the timer", "done": lambda ctx: True, "do": lambda ctx: None,
                                        "undo": lambda ctx: seen.append(("undo", unit.exists()))}])
    run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--apply")
    assert unit.exists()
    rc, out = run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--rollback", "--apply")
    assert rc == 0 and seen == [("undo", True)], "the undo saw the unit file still there"
    assert not unit.exists()
    assert out.index("undo: stop the timer") < out.index("rig-backup.timer: remove the file")


def test_the_rest_server_is_size_limited_and_needs_its_volume_mounted():
    text = open(conftest.REPO_ROOT + "/devtools-stacks/host-scripts/rig-rest-server.service", encoding="utf-8").read()
    exec_line = [l for l in text.splitlines() if l.startswith("ExecStart=")][0]
    assert "--max-size 10737418240" in exec_line and "--private-repos" in exec_line
    assert "\nRequiresMountsFor=/mnt/backup\n" in text


def test_the_store_directory_is_made_only_after_the_volume_is_proven_mounted(tmp_path, monkeypatch):
    mod = load("hypervisor")
    assert mod.STORE not in [d for d, _m in mod.DIRS], "DIRS would create it on the root filesystem before the mount check"
    store = tmp_path / "mnt" / "backup" / "restic"
    monkeypatch.setattr(mod, "STORE", str(store))

    class Ctx:
        def path(self, p):
            return str(tmp_path) + p

        def run(self, argv, **kw):
            return type("D", (), {"returncode": 0, "stdout": ""})()
    (tmp_path / "etc" / "rig-backup" / "repos").mkdir(parents=True)
    monkeypatch.setattr(os.path, "ismount", lambda p: False)
    with pytest.raises(SystemExit) as err:
        mod.repo_do(Ctx())
    assert "not a mount point" in str(err.value) and not store.exists() and not (tmp_path / "mnt").exists()
    monkeypatch.setattr(os.path, "ismount", lambda p: True)
    (tmp_path / "mnt" / "backup").mkdir(parents=True)
    mod.repo_do(Ctx())
    assert store.is_dir() and stat.S_IMODE(store.stat().st_mode) == 0o700


def test_the_hypervisor_config_names_the_volume_the_upload_record_and_the_budget():
    mod = load("hypervisor")
    cfg = mod.GENERATED["generated/config.toml"]
    for line in ('store_mount = "/mnt/backup"', 'offsite_status_file = "%s/.sync-status.json"' % mod.OFFSITE, "offsite_budget_bytes = 4294967296"):
        assert line in cfg
    import tomllib
    assert tomllib.loads(cfg)["offsite_path"] == mod.OFFSITE


def test_the_apphost_gives_the_offsite_folder_its_own_sync_with_the_ignore_file_in_place_first(tmp_path, monkeypatch, capsys):
    mod = load("apphost")
    local, remote = mod.OFFSITE_LOCAL, mod.OFFSITE_REMOTE
    assert local.endswith("/Domains/.rig-backup-offsite") and remote == "/rig-backup-offsite", "Domains/ itself is not a sync; the pair is its own"
    assert mod.STEPS[0]["label"].startswith("MEGA sync of the off-site folder")
    ignore = [f for f in mod.FILES if f[1] == local + "/.megaignore"][0]
    assert ignore[4] is True, "written once, never overwritten"
    rc, out = run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--apply")
    text = (tmp_path / local.lstrip("/") / ".megaignore").read_text()
    assert rc == 0 and "-fnG:*.part" in text and "-fnG:.sync-status.json*" in text
    assert stat.S_IMODE((tmp_path / local.lstrip("/")).stat().st_mode) == 0o757
    import tomllib
    cfg = tomllib.loads(mod.CONTENT["generated/config.toml"])
    assert cfg["offsite_sync_local"] == local and cfg["offsite_sync_remote"] == remote
    assert cfg["synced_roots"] == ["/opt/data/cloud/mega"], "the key and staging still never sit under the sync root"
    assert "ssh root@" not in mod.AFTER and "qm guest exec 105 --pass-stdin 1 --" in mod.AFTER


def test_the_sync_step_makes_the_remote_folder_then_adds_the_pair_and_is_done_once_listed(monkeypatch):
    mod = load("apphost")
    calls = []
    listing = {"out": "LOCALPATH\n/opt/data/cloud/mega/Domains/libs\n"}

    class Ctx:
        def run(self, argv, **kw):
            calls.append(argv)
            if argv[:2] == ["mega-sync", "--path-display-size=500"]:
                return type("D", (), {"returncode": 0, "stdout": listing["out"]})()
            return type("D", (), {"returncode": 0, "stdout": "Added sync: %s to %s" % (argv[-2], argv[-1])})()
    monkeypatch.setattr(mod.shutil, "which", lambda name: "/usr/bin/" + name)
    step = mod.STEPS[0]
    assert step["done"](Ctx()) is False
    step["do"](Ctx())
    assert [c[0] for c in calls[1:]] == ["mega-mkdir", "mega-sync"]
    assert calls[1] == ["mega-mkdir", "-p", mod.OFFSITE_REMOTE] and calls[2] == ["mega-sync", mod.OFFSITE_LOCAL, mod.OFFSITE_REMOTE]
    listing["out"] += mod.OFFSITE_LOCAL + "\n"
    assert step["done"](Ctx()) is True
    calls.clear()
    step["undo"](Ctx())
    assert calls == [["mega-sync", "--delete", mod.OFFSITE_LOCAL]], "removes the pair only, never files"


def test_the_sync_step_stops_loudly_where_there_is_no_sync_client(monkeypatch):
    mod = load("apphost")
    monkeypatch.setattr(mod.shutil, "which", lambda name: None)
    with pytest.raises(SystemExit) as err:
        mod.STEPS[0]["do"](type("C", (), {"run": lambda self, argv, **kw: None})())
    assert "MEGAcmd" in str(err.value)


def test_the_watch_unit_runs_the_tool_hourly_carries_no_secret_and_is_installed_on_the_sync_host_only():
    base = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/rig-backup-offsite-watch"
    service, timer = open(base + ".service", encoding="utf-8").read(), open(base + ".timer", encoding="utf-8").read()
    assert "ExecStart=/usr/local/bin/rig-backup offsite-watch" in service and "OnCalendar=hourly" in timer
    assert "Environment" not in service and "PASSWORD" not in service
    assert {"/etc/systemd/system/rig-backup-offsite-watch.service", "/etc/systemd/system/rig-backup-offsite-watch.timer"} <= {
        f[1] for f in load("apphost").FILES}
    for host in ("hypervisor", "gateway", "devtools"):
        assert "offsite-watch" not in " ".join(f[1] for f in load(host).FILES)


def test_the_devtools_host_installs_the_live_rooms_as_their_own_component():
    mod = load("devtools")
    assert "/etc/rig-backup.d/canvas-rooms.toml" in {f[1] for f in mod.FILES}


def test_the_enroll_instruction_for_the_app_host_uses_the_route_that_works_from_the_hypervisor():
    after = load("hypervisor").AFTER
    assert "qm guest exec 105 --pass-stdin 1 --" in after and "ssh root@192.168.1.247" not in after


@pytest.mark.parametrize("host", HOSTS)
def test_the_tool_already_on_the_host_is_replaced_with_a_backup_and_rollback_puts_it_back(host, tmp_path, monkeypatch, capsys):
    """The tool the first install put on every host (origin/main ef380ff, md5 092ad98a...) is the 'from' of this update: it is replaced, its
    first backup is kept, a second run is 'already installed', and rollback restores it."""
    mod = load(host)
    entry = [f for f in mod.FILES if f[1] == "/usr/local/bin/rig-backup"][0]
    assert entry[2] == "092ad98a1b3cf9e7e1bfc3fab5502d06"
    old = tmp_path / "usr" / "local" / "bin" / "rig-backup"
    old.parent.mkdir(parents=True)
    old_text = "OLD TOOL\n"
    old.write_text(old_text)
    files = [(r, l, hashlib.md5(old_text.encode()).hexdigest() if l == entry[1] else b, m, c) for r, l, b, m, c in mod.FILES]
    monkeypatch.setattr(mod, "FILES", files)
    rc, out = run(mod, monkeypatch, capsys, "--root", str(tmp_path))
    assert rc == 0 and "will be replaced" in out and old.read_text() == old_text, "a dry run writes nothing"
    rc, out = run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--apply")
    assert rc == 0 and old.read_text() == mod.CONTENT[entry[0]] and open(str(old) + ".bak-state-backup").read() == old_text
    rc, out = run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--apply")
    assert rc == 0 and "already installed" in out
    run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--rollback", "--apply")
    assert old.read_text() == old_text


def test_the_hypervisor_config_paths_follow_rig_conf_on_every_install_and_hand_set_keys_stay(tmp_path, monkeypatch, capsys):
    import tomllib
    mod = load("hypervisor")
    assert mod.projects_mount(mod.Ctx(str(tmp_path), False)) == "/mnt/pve/projects", "no rig.conf: the current real mount"
    rc, _out = run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--apply")
    cfg_path = tmp_path / "etc" / "rig-backup" / "config.toml"
    assert rc == 0 and tomllib.loads(cfg_path.read_text())["offsite_path"] == "/mnt/pve/projects/.rig-backup-offsite"
    cfg_path.write_text(cfg_path.read_text().replace("offsite_budget_bytes = 4294967296", "offsite_budget_bytes = 123456"))
    (tmp_path / "etc" / "rig.conf").write_text('# comment\nPROJECTS_MOUNT="/mnt/pve/renamed/"\n')
    rc, out = run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--apply")
    got = tomllib.loads(cfg_path.read_text())
    assert rc == 0 and got["offsite_path"] == "/mnt/pve/renamed/.rig-backup-offsite"
    assert got["offsite_status_file"] == "/mnt/pve/renamed/.rig-backup-offsite/.sync-status.json" and got["synced_roots"] == ["/mnt/pve/renamed"]
    assert got["offsite_budget_bytes"] == 123456 and got["store_mount"] == "/mnt/backup", "keys that are not paths are left as they are"
    rc, out = run(mod, monkeypatch, capsys, "--root", str(tmp_path), "--apply")
    assert rc == 0 and "already installed" in out


def test_one_source_for_the_projects_mount_rigconf_and_the_installer_default_agree():
    import rigconf
    assert load("hypervisor").PROJECTS_MOUNT_DEFAULT == rigconf.PROJECTS_MOUNT_DEFAULT == "/mnt/pve/projects"
