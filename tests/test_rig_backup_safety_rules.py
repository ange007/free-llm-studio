"""rig-backup: the rules it enforces in code - the synced-folder refusal, the prune guard, the dump commands, key handling.

2026-10-05 design review: the mount-type test did not see MEGA on the app host (the sync root is plain ext4 there and /etc/rig.conf does not
exist), an automatic `forget --keep-last 2` lets a compromised guest append two empty snapshots and have the good ones pruned, `pg_dump`
quotes nothing (a mixed-case table name matched no table: 1.1 GB instead of 18 MB), and a systemd Environment=RESTIC_PASSWORD is readable
through `systemctl show`. Each rule below is the proof that it holds.
"""
import json
import os
import stat
import sqlite3
import subprocess
import time
import types

import pytest

import conftest

TOOL = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/rig-backup"
HOST_SCRIPTS = conftest.REPO_ROOT + "/devtools-stacks/host-scripts"


@pytest.fixture
def rb(tmp_path):
    return conftest._load_module_from_path(TOOL, "rig_backup", {"RIG_BACKUP_CONFIG": str(tmp_path / "config.toml")})


def write_config(tmp_path, **kw):
    stub = tmp_path / "notify-stub"
    stub.write_text('#!/bin/sh\necho "$@" >> "%s"\n' % (tmp_path / "notices.log"))
    stub.chmod(0o755)
    cfg = {"host": "demo", "repository": str(tmp_path / "repo"), "password_file": str(tmp_path / "keys" / "key"),
           "state_dir": str(tmp_path / "state"), "staging": str(tmp_path / "state" / "staging"), "manifests": str(tmp_path / "m"),
           "rig_notify": str(stub), "synced_roots": []}
    cfg.update(kw)
    lines = []
    for k, v in cfg.items():
        lines.append("%s = %s" % (k, json.dumps(v)))
    (tmp_path / "config.toml").write_text("\n".join(lines) + "\n")
    (tmp_path / "keys").mkdir(exist_ok=True)
    (tmp_path / "keys" / "key").write_text("k\n")
    (tmp_path / "m").mkdir(exist_ok=True)
    return cfg


def notices(tmp_path):
    p = tmp_path / "notices.log"
    return p.read_text().splitlines() if p.exists() else []


# --------------------------------------------------------------------------- the synced-folder refusal

def test_a_sync_marker_in_any_parent_marks_the_destination_synced_even_on_plain_ext4(rb, tmp_path):
    """The app host's MEGA root is ext4 and its own parent has no marker; a project inside it has .megaignore."""
    root = tmp_path / "Domains"
    (root / "project" / "deep").mkdir(parents=True)
    (root / "project" / ".megaignore").write_text("-dnG:.git\n")
    why = rb.is_synced(str(root / "project" / "deep" / "keys" / "key"), [], [("/", "ext4")])
    assert "sync marker" in why and ".megaignore" in why


@pytest.mark.parametrize("marker", [".megaignore", ".debris", ".stfolder", ".dropbox", ".stignore"])
def test_every_known_sync_marker_counts(rb, tmp_path, marker):
    (tmp_path / "a" / "b").mkdir(parents=True)
    (tmp_path / "a" / marker).write_text("")
    assert marker in rb.is_synced(str(tmp_path / "a" / "b" / "f"), [], [])


def test_a_configured_synced_root_catches_the_sync_root_itself_where_no_marker_exists(rb, tmp_path):
    root = tmp_path / "cloud" / "mega" / "Domains"
    (root / "free").mkdir(parents=True)
    assert rb.is_synced(str(root / "free" / "state"), [str(tmp_path / "cloud" / "mega")], []) != ""
    assert rb.is_synced(str(tmp_path / "elsewhere" / "state"), [str(tmp_path / "cloud" / "mega")], []) == ""


def test_a_network_or_fuse_mount_is_synced_and_the_longest_mount_wins(rb):
    mounts = rb.parse_mountinfo(
        "22 1 8:1 / / rw,relatime shared:1 - ext4 /dev/sda1 rw\n"
        "40 22 0:35 / /mnt/mega rw,noatime shared:9 - nfs 192.0.2.7:/export rw,vers=3\n"
        "41 40 0:36 / /mnt/mega/local rw shared:10 - ext4 /dev/sdb1 rw\n"
        "42 22 0:37 / /mnt/cloud rw shared:11 - fuse.rclone remote: rw\n")
    assert rb.fs_type("/mnt/mega/free/x", mounts) == "nfs"
    assert rb.fs_type("/mnt/mega/local/x", mounts) == "ext4"
    assert "nfs mount" in rb.is_synced("/mnt/mega/free/x", [], mounts, exists=lambda p: False)
    assert "fuse.rclone" in rb.is_synced("/mnt/cloud/x", [], mounts, exists=lambda p: False)
    assert rb.is_synced("/var/lib/rig-backup", [], mounts, exists=lambda p: False) == ""


def test_refuse_synced_names_what_and_why(rb, tmp_path):
    (tmp_path / "s").mkdir()
    (tmp_path / "s" / ".megaignore").write_text("")
    with pytest.raises(rb.Refusal) as err:
        rb.refuse_synced([("key file", str(tmp_path / "ok" / "key")), ("staging directory", str(tmp_path / "s" / "staging"))], [], [])
    assert "staging directory" in str(err.value) and "refusing" in str(err.value)
    rb.refuse_synced([("key file", str(tmp_path / "ok" / "key"))], [], [])


def test_a_run_refuses_a_key_under_a_synced_root_and_says_so_critically(rb, tmp_path):
    write_config(tmp_path, password_file=str(tmp_path / "Domains" / "key"), synced_roots=[str(tmp_path / "Domains")])
    (tmp_path / "Domains").mkdir()
    (tmp_path / "Domains" / "key").write_text("k")
    assert rb.main(["run", "--dry-run"]) == 2
    assert any("--severity critical" in n and "--source rig-backup" in n for n in notices(tmp_path))


def test_the_repository_itself_may_sit_in_a_synced_folder_it_is_ciphertext(rb, tmp_path):
    synced = tmp_path / "Domains"
    synced.mkdir()
    (synced / ".megaignore").write_text("")
    write_config(tmp_path, repository=str(synced / "repo"))
    (tmp_path / "m" / "a.toml").write_text('schema = 1\ncomponent = "a"\n[[path]]\npath = "%s"\n' % (tmp_path / "keys"))
    assert rb.main(["run", "--dry-run"]) == 0


# --------------------------------------------------------------------------- the prune guard

def snap(i, nbytes, nfiles=10, host="h", tags=("c",), day=None):
    return {"id": "%064x" % i, "short_id": "%08x" % i, "hostname": host, "tags": list(tags),
            "time": "2026-10-%02dT02:40:00.123456789+03:00" % (day or i), "summary": {"total_bytes_processed": nbytes,
                                                                                    "total_files_processed": nfiles}}


def test_a_normal_nightly_may_prune(rb):
    assert rb.guard_group([snap(1, 1000), snap(2, 1010), snap(3, 995)]) == (True, "")


def test_a_single_snapshot_has_nothing_to_prune(rb):
    assert rb.guard_group([snap(1, 0, 0)])[0] is True


def test_an_empty_newest_snapshot_refuses_the_prune(rb):
    ok, why = rb.guard_group([snap(1, 1000), snap(2, 0, 0)])
    assert not ok and "empty" in why


def test_two_empty_snapshots_appended_by_a_compromised_guest_still_refuse(rb):
    """Comparing with the PREVIOUS snapshot would pass: after the second empty one, 'previous' is empty too. The largest kept is the yardstick."""
    ok, why = rb.guard_group([snap(1, 5000, 100), snap(2, 4900, 100), snap(3, 0, 0), snap(4, 0, 0)])
    assert not ok


def test_a_snapshot_under_half_the_largest_refuses(rb):
    ok, why = rb.guard_group([snap(1, 1000), snap(2, 1000), snap(3, 400)])
    assert not ok and "40%" in why
    assert rb.guard_group([snap(1, 1000), snap(3, 500)])[0] is True


def test_far_fewer_files_at_a_similar_size_refuses(rb):
    ok, why = rb.guard_group([snap(1, 1000, 1000), snap(2, 990, 100)])
    assert not ok and "files" in why


def test_a_snapshot_with_no_size_summary_cannot_be_judged_so_it_refuses(rb):
    bare = {"id": "f" * 64, "short_id": "ffffffff", "hostname": "h", "tags": ["c"], "time": "2026-10-09T02:40:00+03:00"}
    assert rb.guard_group([snap(1, 1000), bare])[0] is False


def test_accepting_the_newest_snapshot_lifts_the_refusal(rb):
    smaller = snap(3, 100)
    snaps = [snap(1, 1000), snap(2, 1000), smaller]
    assert rb.guard_group(snaps)[0] is False
    assert rb.guard_group(snaps, accepted=[smaller["id"]])[0] is True


def test_groups_are_host_plus_tags_so_a_weekly_snapshot_is_never_judged_against_a_nightly(rb):
    snaps = [snap(1, 1000, tags=("a",)), snap(2, 10, tags=("b",)), snap(3, 1000, host="other", tags=("a",))]
    groups = rb.group_snapshots(snaps)
    assert len(groups) == 3


def fake_restic(rb, snaps, calls):
    def restic(cfg, args, env=None, check=True, run=None):
        calls.append(args)
        out = json.dumps(snaps).encode() if args[:1] == ["snapshots"] else b""
        return types.SimpleNamespace(stdout=out, stderr=b"", returncode=0)
    rb.restic = restic


def store(tmp_path):
    (tmp_path / "store" / "demo").mkdir(parents=True)
    (tmp_path / "repos").mkdir(exist_ok=True)
    (tmp_path / "repos" / "demo.key").write_text("k")
    return write_config(tmp_path, store_path=str(tmp_path / "store"), repos_dir=str(tmp_path / "repos"))


def recent(i, nbytes, nfiles=10):
    s = snap(i, nbytes, nfiles)
    s["time"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - 3600 * (10 - i)))
    return s


def test_forget_runs_the_grouped_two_daily_prune_when_the_guard_passes(rb, tmp_path):
    store(tmp_path)
    calls = []
    fake_restic(rb, [recent(1, 1000), recent(2, 1005)], calls)
    assert rb.main(["forget"]) == 0
    assert ["forget", "--group-by", "host,tags", "--keep-daily", "2", "--prune"] in calls
    assert not notices(tmp_path)


def test_forget_never_runs_after_a_suspicious_snapshot_and_sends_a_critical_notice(rb, tmp_path):
    store(tmp_path)
    calls = []
    fake_restic(rb, [recent(1, 5000, 100), recent(2, 5000, 100), recent(3, 0, 0), recent(4, 0, 0)], calls)
    assert rb.main(["forget"]) == 1
    assert not [c for c in calls if c[:1] == ["forget"]]
    assert any("REFUSED" in n and "--severity critical" in n and "backup-guard:demo" in n for n in notices(tmp_path))


def test_a_guest_that_stopped_backing_up_is_a_critical_notice_next_morning(rb):
    old = snap(1, 100)
    old["time"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - 40 * 3600))
    fresh = snap(2, 100, tags=("d",))
    fresh["time"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - 3600))
    got = rb.stale_groups([old, fresh])
    assert len(got) == 1 and "h c" in got[0] and "40 h" in got[0]


def test_a_restore_check_overdue_after_forty_days_is_reported(rb, tmp_path):
    state = str(tmp_path / "state")
    os.makedirs(state)
    assert rb.verify_overdue(state, now=1000.0) == "", "first run: the clock starts now"
    assert rb.verify_overdue(state, now=1000.0 + 39 * 86400) == ""
    assert "40" in rb.verify_overdue(state, now=1000.0 + 41 * 86400) or "41" in rb.verify_overdue(state, now=1000.0 + 41 * 86400)
    json.dump({"at": 1000.0 + 40 * 86400}, open(os.path.join(state, "last-verify.json"), "w"))
    assert rb.verify_overdue(state, now=1000.0 + 41 * 86400) == "", "a verify within 40 days resets it"


# --------------------------------------------------------------------------- dump commands

def test_postgres_dump_commands(rb):
    local = {"kind": "postgres", "name": "d", "database": "litellm", "via": "local", "format": "plain",
             "exclude_table_data": ["LiteLLM_SpendLogs", "Tool Index"]}
    argv, ext = rb.dump_argv(local)
    assert argv == ["runuser", "-u", "postgres", "--", "pg_dump", "--format=plain", '--exclude-table-data="LiteLLM_SpendLogs"',
                    '--exclude-table-data="Tool Index"', "litellm"] and ext == "sql"
    docker = {"kind": "postgres", "name": "d", "database": "kontrl", "via": "docker:kontrl-db-1", "user": "app", "format": "custom",
              "only_table": ["Orders"]}
    argv, ext = rb.dump_argv(docker)
    assert argv == ["docker", "exec", "-i", "kontrl-db-1", "pg_dump", "-U", "app", "--format=custom", '--table="Orders"', "kontrl"]
    assert ext == "dump"
    roles, ext = rb.dump_argv({"kind": "postgres", "name": "r", "globals": True, "via": "local"})
    assert roles == ["runuser", "-u", "postgres", "--", "pg_dumpall", "--globals-only"] and ext == "sql"


def test_a_table_name_is_always_quoted_because_an_unquoted_mixed_case_pattern_matches_nothing(rb):
    assert rb._pg_pattern("LiteLLM_SpendLogs") == '"LiteLLM_SpendLogs"'
    assert rb._pg_pattern('we"ird') == '"we""ird"'


def test_a_command_dump_is_an_argv_never_a_shell_string(rb):
    argv, ext = rb.dump_argv({"kind": "command", "name": "n", "argv": ["ollama", "list"]})
    assert argv == ["ollama", "list"] and ext == "txt"


def fake_run(out=b"dump text\n", rc=0, err=b""):
    def run(argv, stdout=None, stderr=None, timeout=None):
        if hasattr(stdout, "write"):
            stdout.write(out)
        return types.SimpleNamespace(returncode=rc, stderr=err, stdout=out)
    return run


def test_a_staged_dump_is_a_0600_file_in_the_given_directory(rb, tmp_path):
    d = {"kind": "command", "name": "versions", "argv": ["x"]}
    f = rb.stage_dump(d, str(tmp_path), run=fake_run())
    assert f == str(tmp_path / "versions.txt") and open(f).read() == "dump text\n"
    assert stat.S_IMODE(os.stat(f).st_mode) == 0o600


def test_a_failing_empty_or_missing_dump_is_a_refusal_so_no_snapshot_is_made(rb, tmp_path):
    d = {"kind": "command", "name": "n", "argv": ["x"]}
    with pytest.raises(rb.Refusal, match="exited 3.*boom"):
        rb.stage_dump(d, str(tmp_path), run=fake_run(rc=3, err=b"boom\n"))
    with pytest.raises(rb.Refusal, match="empty"):
        rb.stage_dump(d, str(tmp_path), run=fake_run(out=b""))

    def missing(argv, **kw):
        raise FileNotFoundError(argv[0])
    with pytest.raises(rb.Refusal, match="did not run"):
        rb.stage_dump(d, str(tmp_path), run=missing)


def test_a_live_sqlite_database_is_copied_through_the_backup_api_with_its_wal_rows(rb, tmp_path):
    src = tmp_path / "live.db"
    con = sqlite3.connect(str(src))
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("create table t(x)")
    con.executemany("insert into t values (?)", [(i,) for i in range(50)])
    con.commit()                                       # the rows sit in the -wal file; the connection stays open, as in a running service
    assert os.path.exists(str(src) + "-wal")
    out = tmp_path / "staging"
    out.mkdir()
    f = rb.stage_dump({"kind": "sqlite", "name": "live", "path": str(src)}, str(out))
    copy = sqlite3.connect(f)
    assert copy.execute("select count(*) from t").fetchone()[0] == 50
    assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert stat.S_IMODE(os.stat(f).st_mode) == 0o600
    con.close()


def test_the_recorded_versions_land_in_a_file_beside_the_dumps(rb, tmp_path):
    m = {"versions": [["litellm-x", "--version"]]}
    f = rb.record_versions(m, str(tmp_path), run=lambda argv, **kw: types.SimpleNamespace(stdout=b"1.99.0\n", returncode=0))
    assert "$ litellm-x --version\n1.99.0" in open(f).read()
    assert rb.record_versions({"versions": []}, str(tmp_path)) is None


# --------------------------------------------------------------------------- keys and secrets

def test_restic_never_receives_a_password_in_the_environment_or_argv(rb, tmp_path, monkeypatch):
    monkeypatch.setenv("RESTIC_PASSWORD", "leaked-by-the-parent")
    (tmp_path / "rest-auth").write_text("gateway:s3cret\n")
    cfg = {"repository": "rest:http://x/gateway/", "password_file": "/etc/rig-backup/key", "state_dir": str(tmp_path),
           "rest_auth_file": str(tmp_path / "rest-auth")}
    env = rb.restic_env(cfg)
    assert "RESTIC_PASSWORD" not in env and env["RESTIC_PASSWORD_FILE"] == "/etc/rig-backup/key"
    assert env["RESTIC_REST_USERNAME"] == "gateway" and env["RESTIC_REST_PASSWORD"] == "s3cret"
    assert "RESTIC_REST_PASSWORD" not in rb.restic_env(cfg, rest_auth=False)


def test_no_unit_this_change_ships_carries_a_secret_in_an_environment_line():
    for name in os.listdir(HOST_SCRIPTS):
        if name.startswith("rig-backup") or name.startswith("rig-rest-server"):
            if name.endswith((".service", ".timer", ".conf")):
                text = open(os.path.join(HOST_SCRIPTS, name), encoding="utf-8").read()
                lines = [l for l in text.splitlines() if not l.lstrip().startswith("#")]
                assert not [l for l in lines if "RESTIC_PASSWORD" in l or l.startswith("Environment")], name


def test_the_rest_server_runs_private_append_only_and_authenticated():
    text = open(HOST_SCRIPTS + "/rig-rest-server.service", encoding="utf-8").read()
    exec_line = [l for l in text.splitlines() if l.startswith("ExecStart=")][0]
    for flag in ("--private-repos", "--append-only", "--htpasswd-file"):
        assert flag in exec_line
    assert "--no-auth" not in exec_line


def test_secret_class_files_come_back_0600_whatever_mode_they_had(rb, tmp_path):
    f = tmp_path / "etc" / "token"
    f.parent.mkdir()
    f.write_text("t")
    f.chmod(0o647)
    rb.apply_modes(str(tmp_path), ["/etc/token"])
    assert stat.S_IMODE(f.stat().st_mode) == 0o600


def test_credentials_are_a_random_256_bit_value_and_the_login_file_line_is_a_hash(rb):
    a, b = rb.new_secret(), rb.new_secret()
    assert a != b and len(a) >= 50
    line = rb.htpasswd_line("gateway", "pw")
    assert line.startswith("gateway:{SHA}") and "pw" not in line


def test_the_owner_command_is_interactive_and_carries_no_passphrase(rb, tmp_path):
    cfg = store(tmp_path)
    text = rb.owner_key_command(rb.load_config())
    assert "key add --user owner" in text and "--password-file" in text and "--new-password-file" not in text
    assert "demo" in text


def test_the_critical_notice_names_its_source_and_kind_and_goes_through_the_prefix(rb):
    seen = []
    rb.notify({"notify_via": ["pct", "exec", "104", "--"], "rig_notify": "/usr/local/bin/rig-notify"}, "backup of x failed", "backup:h:x",
              run=lambda argv: seen.append(argv) or types.SimpleNamespace(returncode=0))
    argv = seen[0]
    assert argv[:2] == ["timeout", "60"] and argv[2:6] == ["pct", "exec", "104", "--"]
    assert argv[argv.index("--severity") + 1] == "critical" and argv[argv.index("--kind") + 1] == "backup:h:x"
    assert argv[argv.index("--source") + 1] == "rig-backup" and argv[-1] == "backup of x failed"


# --------------------------------------------------------------------------- the off-site mirror (dependency-free)

def test_the_offsite_mirror_copies_new_files_removes_vanished_ones_and_skips_locks(rb, tmp_path):
    src, dst = tmp_path / "repo", tmp_path / "copy"
    files = {"config": "c", "keys/k1": "k", "data/00/a": "aa", "data/00/b": "bb", "index/i1": "i", "snapshots/s1": "s", "locks/l1": "lock"}
    for rel, text in files.items():
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_text(text)
    assert rb.mirror_repo(str(src), str(dst)) == (6, 0)
    assert not (dst / "locks").exists()
    assert rb.mirror_repo(str(src), str(dst)) == (0, 0), "a second run copies nothing"
    (src / "data" / "00" / "b").unlink()                   # pruned on the repository host
    (src / "snapshots" / "s2").write_text("s2")
    assert rb.mirror_repo(str(src), str(dst)) == (1, 1)
    assert not (dst / "data" / "00" / "b").exists() and (dst / "snapshots" / "s2").read_text() == "s2"


# --------------------------------------------------------------------------- the mirror never deletes the copy of a store that is gone

def make_repo(root, snapshots=("s1",), data=("a", "b")):
    """A directory shaped like a restic repository: enough for the mirror, which only moves ciphertext files."""
    (root / "keys").mkdir(parents=True, exist_ok=True)
    (root / "config").write_text("c")
    (root / "keys" / "k").write_text("k")
    for name in data:
        (root / "data" / "00").mkdir(parents=True, exist_ok=True)
        (root / "data" / "00" / name).write_text(name * 10)
    (root / "index").mkdir(exist_ok=True)
    (root / "index" / "i1").write_text("i")
    (root / "snapshots").mkdir(exist_ok=True)
    for name in snapshots:
        (root / "snapshots" / name).write_text(name)
    return root


def test_a_missing_store_is_refused_and_the_copy_is_left_whole(rb, tmp_path):
    copy = make_repo(tmp_path / "copy", snapshots=("s1", "s2", "s3"))
    before = sorted(str(p) for p in copy.rglob("*"))
    with pytest.raises(rb.Refusal, match="not a repository"):
        rb.mirror_repo(str(tmp_path / "gone"), str(copy))
    (tmp_path / "recreated").mkdir()                              # an empty directory where the store used to be
    with pytest.raises(rb.Refusal, match="not a repository"):
        rb.mirror_repo(str(tmp_path / "recreated"), str(copy))
    assert sorted(str(p) for p in copy.rglob("*")) == before


def test_a_store_with_no_snapshots_or_under_half_the_copys_is_refused(rb, tmp_path):
    copy = make_repo(tmp_path / "copy", snapshots=("s1", "s2", "s3", "s4"))
    before = sorted(str(p) for p in copy.rglob("*"))
    empty = make_repo(tmp_path / "empty", snapshots=())
    with pytest.raises(rb.Refusal, match="no snapshots"):
        rb.mirror_repo(str(empty), str(copy))
    shrunk = make_repo(tmp_path / "shrunk", snapshots=("s1",))
    with pytest.raises(rb.Refusal, match="under half"):
        rb.mirror_repo(str(shrunk), str(copy))
    assert sorted(str(p) for p in copy.rglob("*")) == before
    ok = make_repo(tmp_path / "ok", snapshots=("s1", "s2"))       # exactly half is a normal prune
    rb.mirror_repo(str(ok), str(copy))
    assert sorted(os.listdir(str(copy / "snapshots"))) == ["s1", "s2"]


def test_a_failed_copy_leaves_no_part_file_for_the_sync_client_to_upload(rb, tmp_path, monkeypatch):
    src = make_repo(tmp_path / "repo")

    def broken(s, d):
        open(d, "w").write("half")
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(rb.shutil, "copyfile", broken)
    with pytest.raises(OSError):
        rb.mirror_repo(str(src), str(tmp_path / "copy"))
    assert not [p for p in (tmp_path / "copy").rglob("*") if p.name.endswith(".part")]


def offsite_config(tmp_path, **kw):
    cfg = store(tmp_path)
    cfg.update(offsite_path=str(tmp_path / "cloud" / ".rig-backup-offsite"), **kw)
    write_config(tmp_path, **cfg)
    (tmp_path / "cloud").mkdir(exist_ok=True)
    return cfg


def status_file(tmp_path, at=None, **over):
    rec = {"at": int(at or time.time()), "ok": True, "problems": [], "repos": {"demo": {"snapshots": 1, "not_in_cloud": 0}}, "free_bytes": 10 ** 12}
    rec.update(over)
    path = tmp_path / "cloud" / ".rig-backup-offsite" / ".sync-status.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rec))
    return str(path)


def test_the_offsite_command_refuses_a_missing_store_with_a_critical_notice_and_keeps_the_copy(rb, tmp_path):
    offsite_config(tmp_path)
    copy = make_repo(tmp_path / "cloud" / ".rig-backup-offsite" / "demo", snapshots=("s1", "s2"))     # the earlier copy; store/demo is empty
    assert rb.main(["offsite"]) == 1
    assert any("off-site copy of demo failed" in n and "--severity critical" in n for n in notices(tmp_path))
    assert sorted(os.listdir(str(copy / "snapshots"))) == ["s1", "s2"]


def test_the_offsite_command_mirrors_a_good_store(rb, tmp_path):
    offsite_config(tmp_path)
    make_repo(tmp_path / "store" / "demo", snapshots=("s1", "s2"))
    assert rb.main(["offsite"]) == 0 and not notices(tmp_path)
    assert sorted(os.listdir(str(tmp_path / "cloud" / ".rig-backup-offsite" / "demo" / "snapshots"))) == ["s1", "s2"]


def test_a_copy_over_its_budget_is_skipped_with_a_critical_notice_never_grown(rb, tmp_path):
    offsite_config(tmp_path, offsite_budget_bytes=10)
    make_repo(tmp_path / "store" / "demo")
    assert rb.main(["offsite"]) == 1
    assert any("SKIPPED" in n and "budget" in n and "--severity critical" in n for n in notices(tmp_path))
    assert not (tmp_path / "cloud" / ".rig-backup-offsite" / "demo").exists()


def test_too_little_cloud_space_skips_the_copy_and_says_so_instead_of_stalling(rb, tmp_path):
    cfg = offsite_config(tmp_path)
    make_repo(tmp_path / "store" / "demo")
    size = rb.tree_bytes(str(tmp_path / "store" / "demo"))
    cfg["offsite_status_file"] = status_file(tmp_path, free_bytes=2 * size - 1)
    write_config(tmp_path, **cfg)
    assert rb.main(["offsite"]) == 1
    assert any("SKIPPED" in n and "twice the copy" in n and "--severity critical" in n for n in notices(tmp_path))
    assert not (tmp_path / "cloud" / ".rig-backup-offsite" / "demo").exists()
    cfg["offsite_status_file"] = status_file(tmp_path, free_bytes=2 * size)
    write_config(tmp_path, **cfg)
    assert rb.main(["offsite"]) == 0 and (tmp_path / "cloud" / ".rig-backup-offsite" / "demo" / "config").exists()


def test_an_upload_record_that_is_stale_or_unreadable_means_the_free_space_is_unknown_so_the_copy_is_skipped(rb, tmp_path):
    cfg = offsite_config(tmp_path)
    make_repo(tmp_path / "store" / "demo")
    cfg["offsite_status_file"] = status_file(tmp_path, at=time.time() - 5 * 3600)
    write_config(tmp_path, **cfg)
    assert rb.main(["offsite"]) == 1 and any("unknown" in n for n in notices(tmp_path))
    cfg["offsite_status_file"] = status_file(tmp_path, free_bytes=None)
    write_config(tmp_path, **cfg)
    assert rb.main(["offsite"]) == 1 and any("could not read the cloud free space" in n for n in notices(tmp_path))


def test_a_missing_upload_record_names_the_path_so_a_stale_config_is_not_mistaken_for_a_stopped_watch(rb, tmp_path):
    cfg = offsite_config(tmp_path)
    make_repo(tmp_path / "store" / "demo")
    cfg["offsite_status_file"] = str(tmp_path / "cloud" / "renamed-mount" / ".sync-status.json")
    write_config(tmp_path, **cfg)
    assert rb.main(["offsite"]) == 1
    assert any("no upload record at" in n and "renamed-mount" in n for n in notices(tmp_path))


def test_the_offsite_findings_say_what_keeps_the_copy_from_being_proven_in_the_cloud(rb, tmp_path):
    cfg = offsite_config(tmp_path)
    make_repo(tmp_path / "store" / "demo")
    loaded = rb.load_config()
    assert rb.offsite_findings({}, ["demo"]) == ["no off-site copy is configured"]
    assert any("no offsite_status_file" in f for f in rb.offsite_findings(loaded, ["demo"]))
    rb.mirror_repo(str(tmp_path / "store" / "demo"), str(tmp_path / "cloud" / ".rig-backup-offsite" / "demo"))
    cfg["offsite_status_file"] = str(tmp_path / "cloud" / ".rig-backup-offsite" / ".sync-status.json")
    write_config(tmp_path, **cfg)
    loaded = rb.load_config()
    assert any("no upload record" in f for f in rb.offsite_findings(loaded, ["demo"]))
    status_file(tmp_path)
    assert rb.offsite_findings(loaded, ["demo"]) == []
    status_file(tmp_path, at=time.time() - 9 * 3600)
    assert any("9 h old" in f for f in rb.offsite_findings(loaded, ["demo"]))
    status_file(tmp_path, ok=False, problems=["the sync is Disabled"])
    assert rb.offsite_findings(loaded, ["demo"]) == ["the sync is Disabled"]
    status_file(tmp_path)
    assert any("other: not in the upload record" in f for f in rb.offsite_findings(loaded, ["demo", "other"]))
    assert any("other: no copy" in f for f in rb.offsite_findings(loaded, ["demo", "other"]))
    cfg["offsite_budget_bytes"] = rb.tree_bytes(str(tmp_path / "cloud" / ".rig-backup-offsite")) + 1
    write_config(tmp_path, **cfg)
    assert any("budget" in f for f in rb.offsite_findings(rb.load_config(), ["demo"]))


# --------------------------------------------------------------------------- the sync host: what MEGAcmd says, read as the upload proof

SYNC_TABLE = """ -------------------------------------------------------------------------------
| Sync issues detected: your syncs have encountered conflicts that may require  |
|                              your intervention.                               |
 -------------------------------------------------------------------------------
LOCALPATH|REMOTEPATH|RUN_STATE|STATUS|ERROR
/opt/data/cloud/mega/Domains/components|/Domains/components|Running|Synced|NO
/opt/data/cloud/mega/Domains/kontrl|/Domains/kontrl|Disabled|Processing|Mismatch on sync root FSID.
/opt/data/cloud/mega/Domains/.rig-backup-offsite|/rig-backup-offsite|Running|Synced|NO
"""
DF = """Cloud drive:              18.19 GB in  258314 file(s) and   30124 folder(s)
---------------------------------------------------------------------------
USED STORAGE:          24675866598                    45.96% of 53687091200
---------------------------------------------------------------------------
Total size taken up by file versions:   1453452142
"""
LOCAL = "/opt/data/cloud/mega/Domains/.rig-backup-offsite"


def test_the_sync_table_and_the_account_usage_are_read_as_megacmd_prints_them(rb):
    row = rb.parse_sync_table(SYNC_TABLE, LOCAL)
    assert row == {"local": LOCAL, "remote": "/rig-backup-offsite", "run_state": "Running", "status": "Synced", "error": "NO"}
    assert rb.parse_sync_table(SYNC_TABLE, "/opt/data/cloud/mega/Domains/kontrl")["run_state"] == "Disabled"
    assert rb.parse_sync_table(SYNC_TABLE, "/opt/data/cloud/mega/Domains/nothing") is None
    assert rb.parse_df(DF) == (24675866598, 53687091200)
    assert rb.parse_df("not a usage table") == (None, None)


def fake_mega(table=SYNC_TABLE, df=DF, remote=None, df_rc=0):
    """MEGAcmd as a function: `remote` maps a cloud folder to the names it lists."""
    def run(argv, stdout=None, stderr=None):
        tool = argv[2]
        if tool == "mega-sync":
            out, rc = table, 0
        elif tool == "mega-df":
            out, rc = df, df_rc
        else:
            names = (remote or {}).get(argv[3])
            out, rc = ("\n".join(names) + "\n", 0) if names is not None else ("", 1)
        return types.SimpleNamespace(returncode=rc, stdout=out.encode(), stderr=b"")
    return run


def sync_host(tmp_path, snapshots, age_hours=10):
    local = tmp_path / "offsite"
    for name in snapshots:
        make_repo(local / "demo", snapshots=(name,))
        old = time.time() - age_hours * 3600
        os.utime(str(local / "demo" / "snapshots" / name), (old, old))
    (local / ".megaignore").write_text("-fnG:*.part\n")
    return {"offsite_sync_local": str(local), "offsite_sync_remote": "/rig-backup-offsite"}, local


def sync_table_for(local):
    return SYNC_TABLE.replace(LOCAL, str(local))


def test_the_watch_says_ok_when_the_sync_is_healthy_and_every_old_snapshot_is_in_the_cloud(rb, tmp_path):
    cfg, local = sync_host(tmp_path, ["s1"])
    got = rb.watch_status(cfg, fake_mega(sync_table_for(local), remote={"/rig-backup-offsite/demo/snapshots": ["s1"]}))
    assert got["ok"] is True and got["problems"] == []
    assert got["free_bytes"] == 53687091200 - 24675866598 and got["repos"] == {"demo": {"snapshots": 1, "not_in_cloud": 0}}
    assert got["sync"]["status"] == "Synced"


def test_a_snapshot_still_young_is_given_time_to_upload_an_old_one_is_a_failure(rb, tmp_path):
    cfg, local = sync_host(tmp_path, ["s1"], age_hours=1)
    mega = fake_mega(sync_table_for(local), remote={"/rig-backup-offsite/demo/snapshots": []})
    assert rb.watch_status(cfg, mega)["ok"] is True, "mirrored an hour ago: within the 4 h grace"
    cfg, local = sync_host(tmp_path, ["s1"], age_hours=10)
    got = rb.watch_status(cfg, fake_mega(sync_table_for(local), remote={"/rig-backup-offsite/demo/snapshots": []}))
    assert got["ok"] is False and any("1 snapshot(s) older than 4 h are not in the cloud" in p for p in got["problems"])


def test_a_disabled_sync_a_sync_error_a_missing_pair_and_an_unreadable_cloud_folder_are_each_a_problem(rb, tmp_path):
    cfg, local = sync_host(tmp_path, ["s1"])
    listing = {"/rig-backup-offsite/demo/snapshots": ["s1"]}
    table = sync_table_for(local)
    got = rb.watch_status(cfg, fake_mega(table.replace("/rig-backup-offsite|Running|Synced|NO", "/rig-backup-offsite|Disabled|Synced|NO"), remote=listing))
    assert any("the sync is Disabled" in p for p in got["problems"])
    got = rb.watch_status(cfg, fake_mega(table.replace("/rig-backup-offsite|Running|Synced|NO", "/rig-backup-offsite|Running|Synced|Sync Issues (2)"), remote=listing))
    assert any("the sync reports: Sync Issues (2)" in p for p in got["problems"])
    got = rb.watch_status(cfg, fake_mega(SYNC_TABLE.replace(LOCAL, "/somewhere/else"), remote=listing))
    assert any("is not a sync" in p for p in got["problems"])
    got = rb.watch_status(cfg, fake_mega(sync_table_for(local), remote={}))
    assert any("cannot be listed" in p for p in got["problems"])
    got = rb.watch_status(cfg, fake_mega(sync_table_for(local), remote=listing, df_rc=1))
    assert any("free space cannot be read" in p for p in got["problems"]) and got["free_bytes"] is None


def test_a_sync_that_stays_in_syncing_longer_than_the_grace_is_a_problem(rb, tmp_path):
    cfg, local = sync_host(tmp_path, ["s1"])
    table = sync_table_for(local).replace("/rig-backup-offsite|Running|Synced|NO", "/rig-backup-offsite|Running|Syncing|NO")
    mega = fake_mega(table, remote={"/rig-backup-offsite/demo/snapshots": ["s1"]})
    now = 1_800_000_000.0
    first = rb.watch_status(cfg, mega, now=now)
    assert first["ok"] is True and first["not_synced_since"] == now
    (local / rb.STATUS_NAME).write_text(json.dumps(first))
    later = rb.watch_status(cfg, mega, now=now + 5 * 3600)
    assert later["not_synced_since"] == now and any("has not been Synced for 5 h" in p for p in later["problems"])


def test_the_watch_writes_the_record_for_the_store_host_and_notifies_once_per_problem(rb, tmp_path, monkeypatch):
    local = tmp_path / "offsite"
    local.mkdir()
    write_config(tmp_path, offsite_sync_local=str(local), offsite_sync_remote="/rig-backup-offsite")
    state = {"problems": ["the sync is Disabled"]}

    def with_prior(cfg, **kw):                       # what the real one does with the previous record: carries who was told, and when
        base = {"at": int(time.time()), "ok": not state["problems"], "problems": list(state["problems"]), "repos": {}, "free_bytes": 5}
        path = local / rb.STATUS_NAME
        old = json.loads(path.read_text()) if path.exists() else {}
        base.update(notified_at=old.get("notified_at"), notified=old.get("notified"))
        return base
    monkeypatch.setattr(rb, "watch_status", with_prior)
    assert rb.main(["offsite-watch"]) == 1
    assert len([n for n in notices(tmp_path) if "backup-offsite-sync" in n]) == 1
    assert stat.S_IMODE((local / rb.STATUS_NAME).stat().st_mode) == 0o644, "no secret in it; the store host reads it over the shared folder"
    assert rb.main(["offsite-watch"]) == 1
    assert len([n for n in notices(tmp_path) if "backup-offsite-sync" in n]) == 1, "the same problem is not announced again within hours"
    state["problems"] = ["the sync is Disabled", "the cloud free space cannot be read"]
    assert rb.main(["offsite-watch"]) == 1
    assert len([n for n in notices(tmp_path) if "backup-offsite-sync" in n]) == 2, "a different problem is"
    state["problems"] = []
    assert rb.main(["offsite-watch"]) == 0
    assert json.loads((local / rb.STATUS_NAME).read_text())["ok"] is True


# --------------------------------------------------------------------------- the store volume, the guard, the dumps, the credentials

def test_the_store_commands_refuse_when_the_store_volume_is_not_mounted_and_create_nothing(rb, tmp_path):
    cfg = store(tmp_path)
    cfg.update(store_mount=str(tmp_path / "store"), store_path=str(tmp_path / "missing-volume" / "restic"))
    write_config(tmp_path, **cfg)
    for argv in (["forget"], ["offsite"], ["check"], ["enroll", "--host", "gateway", "--via", "true"]):
        assert rb.main(argv) == 2, argv
    assert not (tmp_path / "missing-volume").exists()
    assert any("is not a mount point" in n and "--severity critical" in n for n in notices(tmp_path))


def test_a_store_path_that_does_not_exist_is_refused_even_without_a_declared_volume(rb, tmp_path):
    cfg = store(tmp_path)
    cfg["store_path"] = str(tmp_path / "nothing-here")
    write_config(tmp_path, **cfg)
    assert rb.main(["forget"]) == 2 and not (tmp_path / "nothing-here").exists()


def test_a_volatile_components_snapshots_are_not_size_tested_but_the_others_still_are(rb, tmp_path):
    store(tmp_path)
    calls = []
    swing = [recent(1, 5000, 100), recent(2, 5000, 100), recent(3, 500, 8)]
    for s in swing:
        s["tags"] = ["rooms", "volatile"]
    fake_restic(rb, swing, calls)
    assert rb.main(["forget"]) == 0 and ["forget", "--group-by", "host,tags", "--keep-daily", "2", "--prune"] in calls
    for s in swing:
        s["tags"] = ["rooms"]
    calls.clear()
    assert rb.main(["forget"]) == 1 and not [c for c in calls if c[:1] == ["forget"]]


def test_a_manifest_marks_a_component_volatile_and_the_backup_tags_its_snapshots(rb):
    assert rb.parse_manifest('schema = 1\ncomponent = "x"\nvolatile = true\n')["volatile"] is True
    assert rb.parse_manifest('schema = 1\ncomponent = "x"\n')["volatile"] is False


def test_a_missing_sqlite_file_is_a_refusal_for_its_component_not_a_crash(rb, tmp_path):
    with pytest.raises(rb.Refusal, match="sqlite backup of .*gone.db failed"):
        rb.stage_dump({"kind": "sqlite", "name": "gone", "path": str(tmp_path / "gone.db")}, str(tmp_path))
    unreadable = tmp_path / "bad.db"
    unreadable.write_text("this is not a database, just some text that is long enough to be read as a page " * 20)
    with pytest.raises(rb.Refusal, match="failed"):
        rb.stage_dump({"kind": "sqlite", "name": "bad", "path": str(unreadable)}, str(tmp_path))


def test_receive_credentials_refuses_a_key_directory_under_a_configured_synced_root_before_writing_anything(rb, tmp_path, monkeypatch):
    import io
    root = tmp_path / "cloud"
    (root / "state").mkdir(parents=True)
    write_config(tmp_path, password_file=str(root / "state" / "key"), synced_roots=[str(root)])
    bundle = json.dumps({"host": "h", "repository": "rest:http://x/h/", "repo_password": "SECRET-REPO", "rest_user": "h", "rest_password": "SECRET-REST"})
    monkeypatch.setattr("sys.stdin", io.StringIO(bundle))
    assert rb.main(["receive-credentials"]) == 2
    assert sorted(os.listdir(str(root / "state"))) == [], "the key was not written where a sync client uploads it"
    assert any("--severity critical" in n and "synced" in n for n in notices(tmp_path))
    assert "SECRET" not in "".join(notices(tmp_path))


def test_the_roots_the_rig_settings_file_names_count_as_synced_roots_too(rb, monkeypatch):
    monkeypatch.setattr(rb, "rig_conf_value", lambda name, conf=None: {"PROJECTS_ROOT": "/srv/a:/srv/b", "SYNCED_ROOTS": "/srv/c"}.get(name, ""))
    assert rb.rig_conf_roots() == ["/srv/a", "/srv/b", "/srv/c"]


def test_a_channel_that_always_exits_zero_but_reports_the_command_status_as_json_is_honoured(rb):
    ns = lambda rc, out: types.SimpleNamespace(returncode=rc, stdout=out.encode(), stderr=b"")
    assert rb.via_exit(ns(0, ""))[0] == 0
    assert rb.via_exit(ns(0, "rig-backup: credentials for h installed\n"))[0] == 0
    assert rb.via_exit(ns(0, '{"exitcode": 0, "exited": 1}'))[0] == 0
    code, err = rb.via_exit(ns(0, '{"exitcode": 2, "exited": 1, "err-data": "no such file\\n"}'))
    assert code == 2 and "no such file" in err
    assert rb.via_exit(ns(3, ""))[0] == 3


# --------------------------------------------------------------------------- a vanished declared path (app host, 2026-10-22)
# /opt/stacks/dnsmasq was removed on purpose on 2026-10-18; the manifest still declared it, the run counted it an error, and the whole
# component (the git mirrors, the only copy of the branch history, included) went unbacked for four nights while one notice repeated.

def vanished_rig(tmp_path):
    """A component with two paths, one of which existed on an earlier run and is gone now."""
    a, b = tmp_path / "data" / "kept", tmp_path / "data" / "removed-stack"
    a.mkdir(parents=True)
    (a / "f").write_text("x")
    write_config(tmp_path)
    (tmp_path / "m" / "c.toml").write_text('schema = 1\ncomponent = "c"\n[[path]]\npath = "%s"\n[[path]]\npath = "%s"\n' % (a, b))
    (tmp_path / "state").mkdir(exist_ok=True)
    (tmp_path / "state" / "seen.json").write_text(json.dumps({"c": [str(a), str(b)]}))
    return a, b


def test_a_path_that_vanished_is_not_an_error_the_rest_of_the_component_is_still_planned(rb, tmp_path):
    a, b = vanished_rig(tmp_path)
    seen = json.load(open(str(tmp_path / "state" / "seen.json")))
    entry = rb.build_plan(rb.load_manifests(str(tmp_path / "m")), seen=seen)[0]
    assert entry["errors"] == [] and entry["vanished"] == [str(b)] and entry["files"] == [str(a / "f")]
    first = rb.build_plan(rb.load_manifests(str(tmp_path / "m")), seen={})[0]
    assert first["vanished"] == [] and "first run" in first["warnings"][0], "a path never seen is only a warning"


def test_the_run_backs_up_what_is_left_ends_critical_and_names_the_manifest_to_edit(rb, tmp_path, monkeypatch):
    a, b = vanished_rig(tmp_path)
    done = []
    monkeypatch.setattr(rb, "backup_component", lambda cfg, entry, run=None: done.append(list(entry["files"])) or
                        {"component": entry["component"], "files": len(entry["files"]), "snapshot": "abcdef012345", "bytes": 1, "added": 1,
                         "seconds": 0, "partial": False})
    assert rb.main(["run"]) == 1, "a stale definition still ends the run non-zero"
    assert done == [[str(a / "f")]], "the component's other path was backed up"
    text = [n for n in notices(tmp_path) if "backup-incomplete:demo:c" in n]
    assert text and "--severity critical" in text[0]
    assert str(b) in text[0] and "does not exist" in text[0] and "delete its [[path]] block" in text[0] and str(tmp_path / "m" / "c.toml") in text[0]
    assert not [n for n in notices(tmp_path) if "backup:demo:c" in n], "it is not a failed backup"
    last = json.load(open(str(tmp_path / "state" / "last-run.json")))
    assert last["ok"] == ["c"] and last["incomplete"] == ["c"] and not last["failed"]
    assert str(b) in json.load(open(str(tmp_path / "state" / "seen.json")))["c"], "tomorrow's run says it again until the manifest is corrected"
    (tmp_path / "m" / "c.toml").write_text('schema = 1\ncomponent = "c"\n[[path]]\npath = "%s"\n' % a)
    done.clear()
    assert rb.main(["run"]) == 0 and done, "once the block is deleted the notice ends"
    assert str(b) not in json.load(open(str(tmp_path / "state" / "seen.json")))["c"]


# --------------------------------------------------------------------------- the open-secret notice says whose file it is
# 2026-10-22: "1 secret file(s) readable by any local user: /etc/litellm/opencode-session 644" - no component, no remedy.

def test_the_loose_secret_notice_names_the_component_that_declares_each_file_and_the_remedy(rb, tmp_path, monkeypatch):
    a, b = vanished_rig(tmp_path)
    token = a / "opencode-session"
    token.write_text("s")
    token.chmod(0o644)
    (tmp_path / "m" / "c.toml").write_text('schema = 1\ncomponent = "c"\n[[path]]\npath = "%s"\nclass = "secret"\n' % a)
    monkeypatch.setattr(rb, "backup_component", lambda cfg, entry, run=None: {"component": "c", "files": 1, "snapshot": "abcdef012345", "bytes": 1,
                                                                              "added": 1, "seconds": 0, "partial": False})
    assert rb.main(["run"]) == 0
    text = [n for n in notices(tmp_path) if "secret-modes:demo" in n]
    assert len(text) == 1 and "c: %s 644" % token in text[0] and "chmod 600" in text[0] and "1 secret file(s)" in text[0]
    assert rb.loose_listing([("c", "/p/x", 0o644)] * 9) == ", ".join(["c: /p/x 644"] * 8) + " ..."
    token.chmod(0o600)
    (tmp_path / "notices.log").unlink()
    assert rb.main(["run"]) == 0 and not [n for n in notices(tmp_path) if "secret-modes" in n], "narrowed: the notice ends"


# --------------------------------------------------------------------------- a changed definition restarts the prune guard's baseline
# 2026-10-22: the panel's snapshot fell 28.7 -> 11.1 MB because the 300-file ring /var/lib/rig/sk-raw (test logs) turned over, and the guard refused
# every prune of the repository against the largest snapshot it still held. Taking that ring out of the manifest is a definition change; a
# definition change must not need the operator's `accept`.

def defsnap(i, nbytes, definition, nfiles=10, tags=("c",)):
    return snap(i, nbytes, nfiles, tags=tuple(tags) + ((definition,) if definition else ()))


def test_the_first_snapshot_under_a_new_definition_is_judged_against_that_definition_not_against_the_old_one(rb):
    snaps = [defsnap(1, 28000, "def-aaaaaaaa"), defsnap(2, 27000, "def-aaaaaaaa"), defsnap(3, 9000, "def-bbbbbbbb")]
    assert rb.guard_group(snaps) == (True, "")
    assert rb.guard_group([defsnap(1, 28000, ""), defsnap(2, 27000, ""), defsnap(3, 9000, "")])[0] is False, "with no definition tags it is the old rule"


def test_within_one_definition_a_shrink_still_refuses_whatever_older_definitions_hold(rb):
    snaps = [defsnap(1, 28000, "def-aaaaaaaa"), defsnap(2, 9000, "def-bbbbbbbb"), defsnap(3, 9100, "def-bbbbbbbb"), defsnap(4, 2000, "def-bbbbbbbb")]
    ok, why = rb.guard_group(snaps)
    assert ok is False and "21%" in why and "9100" in why


def test_a_new_definition_does_not_excuse_an_empty_snapshot_and_a_snapshot_with_no_tag_is_not_excused(rb):
    assert rb.guard_group([defsnap(1, 28000, "def-aaaaaaaa"), defsnap(2, 0, "def-bbbbbbbb", nfiles=0)])[0] is False
    assert rb.guard_group([defsnap(1, 28000, "def-aaaaaaaa"), defsnap(2, 9000, "")])[0] is False, "an older tool's snapshot after a tagged one"


def test_the_definition_tag_is_not_part_of_the_group_so_a_component_stays_one_group(rb):
    snaps = [defsnap(1, 100, "def-aaaaaaaa"), defsnap(2, 100, "def-bbbbbbbb"), defsnap(3, 100, "")]
    assert list(rb.group_snapshots(snaps)) == [("h", ("c",))]


def test_a_definition_change_that_the_guard_lets_through_is_named_once_and_the_old_snapshots_go_after_two_nights(rb):
    old = [defsnap(1, 28000, "def-aaaaaaaa"), defsnap(2, 27000, "def-aaaaaaaa")]
    first = old + [defsnap(3, 9000, "def-bbbbbbbb")]
    assert "accepted because its definition changed" in rb.definition_change(first) and "def-bbbbbbbb" in rb.definition_change(first)
    assert rb.retired_ids(first) == [], "one night under the new definition proves nothing"
    second = first + [defsnap(4, 9100, "def-bbbbbbbb")]
    assert rb.definition_change(second) == "", "said on the first night only"
    assert rb.retired_ids(second) == [old[0]["id"], old[1]["id"]]
    assert rb.definition_change(old + [defsnap(3, 20000, "def-bbbbbbbb")]) == "", "a change that did not shrink the snapshot needs no notice"


def test_forget_retires_the_superseded_definitions_snapshots_and_says_so_when_it_let_a_shrink_through(rb, tmp_path):
    store(tmp_path)
    calls = []
    snaps = [defsnap(1, 28000, "def-aaaaaaaa"), defsnap(2, 27000, "def-aaaaaaaa"), defsnap(3, 9000, "def-bbbbbbbb")]
    for s, hours_ago in zip(snaps, (30, 20, 10)):
        s["time"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - 3600 * hours_ago))
    fake_restic(rb, snaps, calls)
    assert rb.main(["forget"]) == 0
    assert ["forget", "--group-by", "host,tags", "--keep-daily", "2", "--prune"] in calls
    assert not [c for c in calls if c[:1] == ["forget"] and snaps[0]["id"] in c], "nothing is retired on the first night"
    assert any("backup-definition:demo:c" in n and "definition changed" in n for n in notices(tmp_path))
    snaps.append(defsnap(4, 9100, "def-bbbbbbbb"))
    snaps[3]["time"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - 3600))
    calls.clear()
    assert rb.main(["forget"]) == 0
    assert ["forget", snaps[0]["id"], snaps[1]["id"]] in calls
    assert calls.index(["forget", snaps[0]["id"], snaps[1]["id"]]) < calls.index(["forget", "--group-by", "host,tags", "--keep-daily", "2", "--prune"])


def test_a_refused_group_retires_nothing(rb, tmp_path):
    store(tmp_path)
    calls = []
    snaps = [defsnap(1, 28000, "def-aaaaaaaa"), defsnap(2, 27000, "def-aaaaaaaa"), defsnap(3, 9000, "def-bbbbbbbb"), defsnap(4, 900, "def-bbbbbbbb")]
    for s, hours_ago in zip(snaps, (40, 30, 20, 10)):
        s["time"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - 3600 * hours_ago))
    fake_restic(rb, snaps, calls)
    assert rb.main(["forget"]) == 1
    assert not [c for c in calls if c[:1] == ["forget"]]


def test_the_manifest_definition_hash_follows_what_is_backed_up_not_the_files_or_the_reasons(rb, tmp_path):
    base = 'schema = 1\ncomponent = "c"\n[[path]]\npath = "%s"\n' % tmp_path
    one = rb.definition_tag(rb.parse_manifest(base, "m"))
    assert one.startswith("def-") and len(one) == 12
    assert rb.definition_tag(rb.parse_manifest(base + 'exclude = ["sk-raw"]\n', "m")) != one, "an exclude changes what is kept"
    assert rb.definition_tag(rb.parse_manifest(base + '[[ignore]]\npath = "/x"\nreason = "r"\n', "m")) == one
    (tmp_path / "new-file").write_text("x")
    assert rb.definition_tag(rb.parse_manifest(base, "m")) == one, "a changed tree is not a changed definition"


def test_the_backup_tags_its_snapshot_with_the_definition_it_was_taken_under(rb, tmp_path, monkeypatch):
    a, b = vanished_rig(tmp_path)
    got = []
    monkeypatch.setattr(rb, "restic", lambda cfg, args, env=None, check=True, run=None: got.append(args) or types.SimpleNamespace(stdout=b"", returncode=0))
    cfg = rb.load_config()
    entry = rb.build_plan(rb.load_manifests(str(tmp_path / "m")), seen={})[0]
    rb.backup_component(cfg, entry)
    args = got[0]
    tags = [args[i + 1] for i, x in enumerate(args) if x == "--tag"]
    assert tags == ["c", rb.definition_tag(entry["manifest"])]


def test_an_offsite_copy_skipped_for_more_than_two_days_is_a_critical_notice_and_fails_the_check_until_it_runs_again(rb, tmp_path):
    cfg = offsite_config(tmp_path)
    make_repo(tmp_path / "store" / "demo")
    cfg["offsite_status_file"] = status_file(tmp_path, at=time.time() - 5 * 3600)
    write_config(tmp_path, **cfg)
    loaded = rb.load_config()
    assert rb.main(["offsite"]) == 1
    assert not any("skipped for" in n for n in notices(tmp_path)), "the first day is the ordinary notice"
    assert rb.offsite_skip_problem(loaded) == ""
    path = rb._skip_file(loaded)
    rec = json.load(open(path))
    rec["since"] = time.time() - 3 * 86400
    json.dump(rec, open(path, "w"))
    assert rb.main(["offsite"]) == 1
    assert any("skipped for 3 days" in n for n in notices(tmp_path))
    assert "skipped for 3 days" in rb.offsite_skip_problem(loaded)
    cfg["offsite_status_file"] = status_file(tmp_path, free_bytes=10 ** 12)
    write_config(tmp_path, **cfg)
    assert rb.main(["offsite"]) == 0 and not os.path.exists(path) and rb.offsite_skip_problem(loaded) == ""
