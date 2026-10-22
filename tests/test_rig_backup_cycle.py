"""rig-backup, tier 2: a full backup-then-restore cycle with a REAL restic (and a real rest-server) in temp directories.

Skipped where there is no restic: set RESTIC_BIN (and REST_SERVER_BIN) or put them on PATH. The run that counts is inside a 109 slot:
`rig-test-env 1 --slot backup --load`, then `rig-test-env run --slot backup -- tests/test_rig_backup_cycle.py`, with the pinned binaries staged for the run and removed afterwards. Nothing here reaches a real
repository, a real host, systemd or the network: every path is a pytest temp directory, the live-conversation source is a fixture, and the
repository server listens on 127.0.0.1 on a free port.

What a restore is held to (docs/research/2026-10-05-backup-design-review.md sections 4 and 6):
  - only the LIVE conversations come back, without their bash_events, and a secret file comes back 0600 whatever mode it had;
  - a live sqlite database is a dump that passes integrity_check, and a command dump and the version record are in the snapshot;
  - `verify` restores to scratch, checks the files against the live ones, the dumps, and finds state nobody declared;
  - the prune guard refuses after an empty snapshot is appended, and does not touch the good ones;
  - one host's credentials cannot list another host's snapshots, and an append-only repository cannot be pruned by the guest.
"""
import io
import json
import os
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import time

import pytest

import conftest

TOOL = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/rig-backup"
RESTIC = os.environ.get("RESTIC_BIN") or shutil.which("restic")
REST_SERVER = os.environ.get("REST_SERVER_BIN") or shutil.which("rest-server")

# No restic call here may outlive this: a hung restic (it blocks in D state when the host is short of memory) must fail one
# test, not hold a whole run - and the memory it pins - until somebody kills it.
RESTIC_TIMEOUT = 120

needs_restic = pytest.mark.skipif(not RESTIC, reason="no restic binary (RESTIC_BIN)")
needs_server = pytest.mark.skipif(not (RESTIC and REST_SERVER), reason="no rest-server binary (REST_SERVER_BIN)")

HEX = ["a" * 32, "b" * 32, "c" * 32, "d" * 32]
ROOMS = {"items": [
    {"id": "-".join([HEX[0][:8], HEX[0][8:12], HEX[0][12:16], HEX[0][16:20], HEX[0][20:]]), "execution_status": "running"},
    {"id": "-".join([HEX[1][:8], HEX[1][8:12], HEX[1][12:16], HEX[1][16:20], HEX[1][20:]]), "execution_status": "paused"},
    {"id": "-".join([HEX[2][:8], HEX[2][8:12], HEX[2][12:16], HEX[2][16:20], HEX[2][20:]]), "execution_status": "finished"},
    {"id": "-".join([HEX[3][:8], HEX[3][8:12], HEX[3][12:16], HEX[3][16:20], HEX[3][20:]]), "execution_status": "error"},
]}


@pytest.fixture
def rb(tmp_path):
    mod = conftest._load_module_from_path(TOOL, "rig_backup", {"RIG_BACKUP_CONFIG": str(tmp_path / "config.toml")})
    mod._fetch_json = lambda url: ROOMS                     # the canvas API of the live rig is never called
    real_restic = mod.restic                                # the tool's own restic calls get the same bound as the test's
    mod.restic = lambda cfg, args, env=None, check=True, run=None: real_restic(
        cfg, args, env, check, run or (lambda argv, **kw: subprocess.run(argv, timeout=RESTIC_TIMEOUT, **kw)))
    return mod


def put(path, text="x", mode=None, age_days=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if mode is not None:
        path.chmod(mode)
    if age_days:
        t = time.time() - age_days * 86400
        os.utime(str(path), (t, t))
    return path


def restic(repo, *args, password="repo-key", env_extra=None):
    env = dict(os.environ, RESTIC_REPOSITORY=repo, RESTIC_PASSWORD=password, RESTIC_CACHE_DIR=os.path.join(os.path.dirname(repo), "cache")
               if not repo.startswith("rest:") else "/tmp/rig-backup-test-restic-cache")
    env.update(env_extra or {})
    return subprocess.run([RESTIC] + list(args), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
                          timeout=RESTIC_TIMEOUT)


class Rig:
    """A little rig in a temp directory: state, secrets, live and finished conversations, a WAL sqlite database."""

    def __init__(self, tmp_path, rb, repository=None, extra_cfg=""):
        self.t, self.rb = tmp_path, rb
        self.state = tmp_path / "svc" / "state"
        self.conv = tmp_path / "svc" / "conversations"
        self.bash = tmp_path / "svc" / "bash_events"
        put(self.state / "settings.json", '{"a": 1}', age_days=3)
        put(self.state / "notes.json.bak-old", "{}", age_days=3)
        put(self.state / "sub" / "learned.json", '{"limits": [1, 2]}', age_days=3)
        put(self.state / "tokens" / "opencode-session", "tok-0123", mode=0o647, age_days=3)
        for h in HEX:
            put(self.conv / h / "meta.json", '{"id": "%s"}' % h, age_days=3)
            put(self.conv / h / "events" / "e1.json", "{}", age_days=3)
            put(self.bash / h / "log.txt", "x" * 10000, age_days=3)
        self.db = tmp_path / "svc" / "automations.db"
        self.db.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(str(self.db))
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute("create table jobs(x)")
        self.con.executemany("insert into jobs values (?)", [(i,) for i in range(20)])
        self.con.commit()
        (tmp_path / "m").mkdir()
        self.undecl = tmp_path / "undeclared-root"
        self.undecl.mkdir()
        self.manifest = tmp_path / "m" / "app.toml"
        self.manifest.write_text('''schema = 1
component = "app"
versions = [["echo", "release 1.2.3"]]
[[path]]
path = "%(state)s"
exclude = ["*.bak*", "tokens"]
[[path]]
path = "%(state)s/tokens"
class = "secret"
[[path]]
path = "%(conv)s"
exclude = ["bash_events"]
[path.live]
url = "http://canvas.invalid/api/conversations/search"
status = "execution_status"
statuses = ["running", "idle", "paused"]
id_format = "hex"
[[dump]]
name = "jobs"
kind = "sqlite"
path = "%(db)s"
[[dump]]
name = "hello"
kind = "command"
argv = ["echo", "hello"]
[[ignore]]
path = "%(bash)s"
reason = "event logs"
[restore]
verify_check = [["true"]]
''' % {"state": self.state, "conv": self.conv, "db": self.db, "bash": self.bash})
        self.repo = repository or str(tmp_path / "store" / "demo")
        self.key = tmp_path / "keys" / "key"
        put(self.key, "repo-key\n", mode=0o600)
        stub = put(tmp_path / "notify-stub", '#!/bin/sh\necho "$@" >> "%s"\n' % (tmp_path / "notices.log"), mode=0o755)
        self.write_config(extra_cfg)
        if not self.repo.startswith("rest:"):
            os.makedirs(os.path.dirname(self.repo), exist_ok=True)
            got = restic(self.repo, "init")
            assert got.returncode == 0, got.stderr

    def write_config(self, extra=""):
        t = self.t
        (t / "config.toml").write_text('''host = "demo"
repository = "%s"
password_file = "%s"
state_dir = "%s"
staging = "%s"
manifests = "%s"
restic = "%s"
rig_notify = "%s"
undeclared_roots = ["%s"]
store_path = "%s"
repos_dir = "%s"
rest_url = "http://127.0.0.1:1"
htpasswd_file = "%s"
%s''' % (self.repo, self.key, t / "state", t / "state" / "staging", t / "m", RESTIC, t / "notify-stub", self.undecl, t / "store",
         t / "repos", t / "htpasswd", extra))

    def snapshots(self):
        got = restic(self.repo, "snapshots", "--json")
        assert got.returncode == 0, got.stderr
        return json.loads(got.stdout)

    def notices(self):
        p = self.t / "notices.log"
        return p.read_text().splitlines() if p.exists() else []


def named(snap):
    """A snapshot's tags without the `def-<hash>` definition tag every snapshot carries (the guard's baseline marker)."""
    return [t for t in snap["tags"] if not t.startswith("def-")]


def restored(rig, tmp_path, rb):
    target = tmp_path / "restored"
    shutil.rmtree(str(target), ignore_errors=True)
    assert rb.main(["restore", "app", "--target", str(target)]) == 0
    return target


# --------------------------------------------------------------------------- the cycle

@needs_restic
def test_a_backup_then_a_restore_brings_back_the_live_rooms_only_and_modes_and_dumps(rb, tmp_path):
    rig = Rig(tmp_path, rb)
    assert rb.main(["run"]) == 0
    snaps = rig.snapshots()
    assert len(snaps) == 1 and named(snaps[0]) == ["app"] and snaps[0]["hostname"] == "demo"
    assert len(snaps[0]["tags"]) == 2 and snaps[0]["tags"][1].startswith("def-"), "the snapshot says which definition it was taken under"
    # the only thing the run may say is that the fixture's 0647 token is open to every local user (it is on purpose: the restore below must
    # still bring it back 0600); a backup, a prune or a verify says nothing
    assert len(rig.notices()) == 1 and "secret-modes:demo" in rig.notices()[0]

    target = restored(rig, tmp_path, rb)
    base = str(target)
    assert open(base + str(rig.state / "settings.json")).read() == '{"a": 1}'
    assert open(base + str(rig.state / "sub" / "learned.json")).read() == '{"limits": [1, 2]}'
    assert not os.path.exists(base + str(rig.state / "notes.json.bak-old")), "a *.bak* file is not state"
    # only the live conversations (running, paused), no finished or errored one, and never a bash_events log
    assert sorted(os.listdir(base + str(rig.conv))) == [HEX[0], HEX[1]]
    assert os.path.exists(base + str(rig.conv / HEX[0] / "events" / "e1.json"))
    assert not os.path.exists(base + str(rig.bash))
    # the secret came back 0600 though it was 0647
    tok = base + str(rig.state / "tokens" / "opencode-session")
    assert open(tok).read() == "tok-0123" and stat.S_IMODE(os.stat(tok).st_mode) == 0o600
    # dumps and the version record travel with the snapshot
    staged = base + str(tmp_path / "state" / "staging" / "app")
    copy = sqlite3.connect(staged + "/jobs.sqlite")
    assert copy.execute("select count(*) from jobs").fetchone()[0] == 20
    assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert open(staged + "/hello.txt").read() == "hello\n"
    assert "release 1.2.3" in open(staged + "/versions.txt").read()
    assert stat.S_IMODE(os.stat(staged).st_mode) == 0o700
    assert not os.path.exists(str(tmp_path / "state" / "staging" / "app")), "staging is removed after the run"


@needs_restic
def test_a_second_run_adds_a_snapshot_and_a_changed_file_is_what_comes_back(rb, tmp_path):
    rig = Rig(tmp_path, rb)
    assert rb.main(["run"]) == 0
    put(rig.state / "settings.json", '{"a": 2}')
    assert rb.main(["run"]) == 0
    assert len(rig.snapshots()) == 2
    target = restored(rig, tmp_path, rb)
    assert open(str(target) + str(rig.state / "settings.json")).read() == '{"a": 2}'
    last = json.load(open(str(tmp_path / "state" / "last-run.json")))
    assert last["ok"] == ["app"] and not last["failed"]


@needs_restic
def test_a_dead_live_source_fails_the_component_and_keeps_yesterdays_snapshot(rb, tmp_path):
    rig = Rig(tmp_path, rb)
    assert rb.main(["run"]) == 0
    def down(url):
        raise OSError("canvas is down")
    rb._fetch_json = down
    assert rb.main(["run"]) == 1
    assert len(rig.snapshots()) == 1
    assert any("backup of app on demo failed" in n and "--severity critical" in n for n in rig.notices())


@needs_restic
def test_a_vanished_state_directory_is_noticed_after_the_first_run(rb, tmp_path):
    rig = Rig(tmp_path, rb)
    assert rb.main(["run"]) == 0
    shutil.rmtree(str(rig.state / "sub"))
    assert rb.main(["run"]) == 0, "a removed sub-directory is a change, not a vanished root"
    before = len(rig.snapshots())
    shutil.rmtree(str(rig.state))
    assert rb.main(["run"]) == 1
    assert any("does not exist" in n and "delete its [[path]] block" in n for n in rig.notices())
    assert len(rig.snapshots()) == before + 1, "the paths still there (the live conversations, the dumps) are backed up, not abandoned"


@needs_restic
def test_verify_restores_to_scratch_checks_everything_and_cleans_up(rb, tmp_path):
    rig = Rig(tmp_path, rb)
    assert rb.main(["run"]) == 0
    assert rb.main(["verify"]) == 0
    report = json.load(open(str(tmp_path / "state" / "last-verify.json")))
    assert report["ok"] is True and report["components"]["app"]["problems"] == [] and report["components"]["app"]["files"] > 5
    assert not os.path.exists(str(tmp_path / "state" / "verify" / report["date"])), "the scratch restore is deleted (secrets included)"


@needs_restic
def test_verify_fails_on_state_nobody_declared_and_names_it(rb, tmp_path):
    rig = Rig(tmp_path, rb)
    assert rb.main(["run"]) == 0
    put(rig.undecl / "new-component" / "state.json", "{}")
    assert rb.main(["verify"]) == 1
    assert any("state nobody declared" in n and "new-component" in n and "--severity critical" in n and "backup-verify:demo" in n
               for n in rig.notices())
    rig.manifest.write_text(rig.manifest.read_text() + '[[ignore]]\npath = "%s"\nreason = "scratch"\n' % (rig.undecl / "new-component"))
    assert rb.main(["verify"]) == 0


@needs_restic
def test_verify_fails_when_a_restored_file_no_longer_matches_the_live_one(rb, tmp_path):
    rig = Rig(tmp_path, rb)
    assert rb.main(["run"]) == 0
    p = rig.state / "sub" / "learned.json"
    p.write_text('{"limits": [9]}')
    t = time.time() - 5 * 86400
    os.utime(str(p), (t, t))                      # the live file looks untouched for days, yet differs from the snapshot
    assert rb.main(["verify"]) == 1
    assert any("differs from the live file" in n for n in rig.notices())


def test_verify_loads_every_postgres_dump_into_a_scratch_database(rb, tmp_path, monkeypatch):
    """The scratch database is created, loaded, row-counted against the live one and dropped: the commands are the tool's own."""
    dump = tmp_path / "db.sql"
    dump.write_text("select 1;\n")
    seen = []

    class Done:
        def __init__(self, out=b"", rc=0, err=b""):
            self.stdout, self.returncode, self.stderr = out, rc, err

    def fake(argv, stdin=None, stdout=None, stderr=None, **kw):
        seen.append(argv)
        tail = argv[argv.index("--") + 1:]
        if tail[0] == "psql" and "-Atc" in tail:
            sql = tail[-1]
            if sql.startswith("select quote_ident"):
                return Done(b"jobs\nbigtable\n")
            return Done(b"100\n")                               # the scratch and the live table agree
        return Done()
    monkeypatch.setattr(rb.subprocess, "run", fake)
    problems = rb._verify_pg({"name": "db", "kind": "postgres", "database": "app", "via": "local", "exclude_table_data": ["BigTable"]},
                             str(dump))
    assert problems == []
    heads = [" ".join(a[a.index("--") + 1:][:2]) for a in seen]
    assert heads[0].startswith("dropdb") and heads[1].startswith("createdb") and heads[-1].startswith("dropdb")
    assert any("rig_verify_" in " ".join(a) for a in seen)
    counted = [a[-1] for a in seen if a[-1].startswith("select count")]
    assert not [c for c in counted if "bigtable" in c.lower()], "a table dumped without data is not row-counted"


@needs_restic
def test_a_guard_refusal_after_an_empty_snapshot_leaves_the_good_ones_alone(rb, tmp_path):
    rig = Rig(tmp_path, rb)
    assert rb.main(["run"]) == 0
    put(rig.state / "settings.json", '{"a": 3}')
    assert rb.main(["run"]) == 0
    put(rig.state / "settings.json", '{"a": 4}')
    assert rb.main(["run"]) == 0
    (tmp_path / "repos").mkdir()
    shutil.copy(str(rig.key), str(tmp_path / "repos" / "demo.key"))
    assert len(rig.snapshots()) == 3
    assert rb.main(["forget"]) == 0, "three good snapshots of one day: restic keeps the newest and the oldest of the day, two in all"
    assert len(rig.snapshots()) == 2
    empty = tmp_path / "empty"
    empty.mkdir()
    assert restic(rig.repo, "backup", str(empty), "--host", "demo", "--tag", "app").returncode == 0     # what a compromised guest appends
    assert len(rig.snapshots()) == 3
    assert rb.main(["forget"]) == 1
    assert len(rig.snapshots()) == 3, "nothing was forgotten"
    assert any("REFUSED" in n and "--severity critical" in n for n in rig.notices())
    assert rb.main(["accept", "--repo", "demo"]) == 0
    assert rb.main(["forget"]) == 0, "accepted: the operator says the drop is real"


@needs_restic
def test_enroll_makes_the_repository_and_delivers_the_credentials_over_the_via_channel(rb, tmp_path, monkeypatch):
    rig = Rig(tmp_path, rb, repository=str(tmp_path / "store" / "hypervisor"))
    monkeypatch.setattr(rb, "_reload_rest_server", lambda: None)
    capture = tmp_path / "captured.json"
    guest = put(tmp_path / "fake-guest", '#!/bin/sh\ncat > "%s"\n' % capture, mode=0o755)
    assert rb.main(["enroll", "--host", "gateway", "--via", str(guest)]) == 0
    key = tmp_path / "repos" / "gateway.key"
    assert stat.S_IMODE(os.stat(str(key)).st_mode) == 0o600
    assert os.path.exists(str(tmp_path / "store" / "gateway" / "config")), "the repository exists"
    htpasswd = (tmp_path / "htpasswd").read_text()
    bundle = json.loads(capture.read_text())
    assert htpasswd.startswith("gateway:{SHA}") and bundle["rest_password"] not in htpasswd, "the login file holds a hash"
    assert restic(str(tmp_path / "store" / "gateway"), "snapshots", password=key.read_text().strip()).returncode == 0
    # the guest side: receive-credentials writes 0600 files and a config the tool can run on
    gtmp = tmp_path / "guest"
    gtmp.mkdir()
    (gtmp / "config.toml").write_text('password_file = "%s"\n' % (gtmp / "etc" / "key"))
    guest_rb = conftest._load_module_from_path(TOOL, "rig_backup", {"RIG_BACKUP_CONFIG": str(gtmp / "config.toml")})
    monkeypatch.setattr(sys, "stdin", io.StringIO(capture.read_text()))
    assert guest_rb.main(["receive-credentials"]) == 0
    for name in ("key", "rest-auth"):
        assert stat.S_IMODE(os.stat(str(gtmp / "etc" / name)).st_mode) == 0o600
    cfg = open(str(gtmp / "config.toml")).read()
    assert 'host = "gateway"' in cfg and 'repository = "rest:http://127.0.0.1:1/gateway/"' in cfg and "rest_auth_file" in cfg
    assert open(str(gtmp / "etc" / "key")).read().strip() == key.read_text().strip()


# --------------------------------------------------------------------------- rest-server: private, append-only, authenticated

def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture
def server(tmp_path, rb):
    port = free_port()
    root = tmp_path / "srv"
    root.mkdir()
    (tmp_path / "ht").write_text(rb.htpasswd_line("alpha", "alpha-pw") + "\n" + rb.htpasswd_line("beta", "beta-pw") + "\n")
    proc = subprocess.Popen([REST_SERVER, "--path", str(root), "--listen", "127.0.0.1:%d" % port, "--private-repos", "--append-only",
                             "--htpasswd-file", str(tmp_path / "ht")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    yield port, root
    proc.terminate()
    proc.wait(timeout=10)


def rest(port, user, password, name):
    return "rest:http://127.0.0.1:%d/%s/" % (port, name), {"RESTIC_REST_USERNAME": user, "RESTIC_REST_PASSWORD": password}


@needs_server
def test_one_hosts_credentials_cannot_list_another_hosts_snapshots_and_a_guest_cannot_prune(rb, tmp_path, server):
    port, root = server
    for name in ("alpha", "beta"):                       # the repository host makes each repository locally
        assert restic(str(root / name), "init", password="pw-" + name).returncode == 0
    url_a, auth_a = rest(port, "alpha", "alpha-pw", "alpha")
    url_b_as_a, _ = rest(port, "alpha", "alpha-pw", "beta")
    data = tmp_path / "data"
    put(data / "f.txt", "hello")
    assert restic(url_a, "backup", str(data), password="pw-alpha", env_extra=auth_a).returncode == 0
    snaps = json.loads(restic(url_a, "snapshots", "--json", password="pw-alpha", env_extra=auth_a).stdout)
    assert len(snaps) == 1
    # alpha's login reaches nothing under beta, even with beta's repository password
    got = restic(url_b_as_a, "snapshots", password="pw-beta", env_extra=auth_a)
    assert got.returncode != 0
    # no login at all, and a wrong password
    assert restic(url_a, "snapshots", password="pw-alpha").returncode != 0
    assert restic(url_a, "snapshots", password="pw-alpha", env_extra={"RESTIC_REST_USERNAME": "alpha", "RESTIC_REST_PASSWORD": "nope"}).returncode != 0
    # append-only: the guest can add snapshots, never delete one
    got = restic(url_a, "forget", snaps[0]["id"], password="pw-alpha", env_extra=auth_a)
    assert got.returncode != 0 or "unable to remove" in (got.stdout + got.stderr), "restic 0.18 warns and exits 0 when the server forbids the delete"
    assert len(json.loads(restic(str(root / "alpha"), "snapshots", "--json", password="pw-alpha").stdout)) == 1


@needs_server
def test_the_tool_itself_backs_up_and_restores_through_the_private_append_only_server(rb, tmp_path, server):
    port, root = server
    assert restic(str(root / "alpha"), "init", password="repo-key").returncode == 0
    (tmp_path / "rest-auth").write_text("alpha:alpha-pw\n")
    rig = Rig(tmp_path, rb, repository="rest:http://127.0.0.1:%d/alpha/" % port, extra_cfg='rest_auth_file = "%s"\n' % (tmp_path / "rest-auth"))
    assert rb.main(["run"]) == 0
    got = restic(str(root / "alpha"), "snapshots", "--json", password="repo-key")
    assert len(json.loads(got.stdout)) == 1
    target = restored(rig, tmp_path, rb)
    assert sorted(os.listdir(str(target) + str(rig.conv))) == [HEX[0], HEX[1]]


# --------------------------------------------------------------------------- the owner's key slot and the off-site copy

@needs_restic
def test_the_owner_passphrase_is_a_second_key_that_opens_the_repository_without_the_hosts_key(rb, tmp_path):
    """The install adds NO owner key (the owner does, interactively: `restic key add`). Here the same operation is made non-interactive to
    prove what it buys: a repository that the owner's passphrase alone restores, and a monthly check that notices while it is missing."""
    rig = Rig(tmp_path, rb)
    assert rb.main(["run"]) == 0
    (tmp_path / "repos").mkdir()
    shutil.copy(str(rig.key), str(tmp_path / "repos" / "demo.key"))
    assert rb.main(["check"]) == 1 and any("no owner passphrase slot" in n for n in rig.notices())
    (tmp_path / "owner.txt").write_text("the owner's own passphrase\n")
    got = subprocess.run([RESTIC, "-r", rig.repo, "--password-file", str(rig.key), "key", "add", "--user", "owner",
                          "--new-password-file", str(tmp_path / "owner.txt")], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         timeout=RESTIC_TIMEOUT)
    assert got.returncode == 0, got.stderr
    assert rb.main(["check"]) == 0
    out = tmp_path / "owner-restore"
    got = restic(rig.repo, "restore", "latest", "--target", str(out), password="the owner's own passphrase")
    assert got.returncode == 0, got.stderr
    assert sorted(os.listdir(str(out) + str(rig.conv))) == [HEX[0], HEX[1]]


@needs_restic
def test_the_offsite_copy_is_the_whole_ciphertext_repository_and_carries_no_host_key_file(rb, tmp_path):
    rig = Rig(tmp_path, rb)
    assert rb.main(["run"]) == 0
    (tmp_path / "repos").mkdir()
    shutil.copy(str(rig.key), str(tmp_path / "repos" / "demo.key"))
    (tmp_path / "mega").mkdir()
    rig.write_config('offsite_path = "%s"\n' % (tmp_path / "mega" / ".rig-backup-offsite"))
    assert rb.main(["offsite"]) == 0
    copy = tmp_path / "mega" / ".rig-backup-offsite" / "demo"
    assert sorted(os.listdir(str(copy)))[:3] == ["config", "data", "index"] or "config" in os.listdir(str(copy))
    # the copy opens with the same key and holds every snapshot
    got = restic(str(copy), "snapshots", "--json")
    assert got.returncode == 0 and len(json.loads(got.stdout)) == 1
    # what was mirrored is the repository directory only: the key file, the login file and the plain staging text never appear in it
    names, texts = [], b""
    for cur, _dirs, files in os.walk(str(tmp_path / "mega")):
        names += files
        for f in files:
            if os.path.getsize(os.path.join(cur, f)) < 100000:
                texts += open(os.path.join(cur, f), "rb").read()
    assert "demo.key" not in names and "htpasswd" not in names
    assert b"repo-key" not in texts and b"tok-0123" not in texts and b"hello" not in texts, "ciphertext: no plain secret in the copy"
    # and the monthly check reads it too
    shutil.copy(str(rig.key), str(tmp_path / "repos" / "demo.key"))
    rig.write_config('offsite_path = "%s"\n' % (tmp_path / "mega" / ".rig-backup-offsite"))
    assert rb.main(["offsite"]) == 0


@needs_restic
def test_an_unreachable_offsite_folder_is_a_critical_notice_not_a_silent_success(rb, tmp_path):
    rig = Rig(tmp_path, rb)
    (tmp_path / "repos").mkdir()
    shutil.copy(str(rig.key), str(tmp_path / "repos" / "demo.key"))
    rig.write_config('offsite_path = "%s"\n' % (tmp_path / "not-mounted" / ".rig-backup-offsite"))
    assert rb.main(["offsite"]) == 1
    assert any("off-site copy" in n and "--severity critical" in n for n in rig.notices())


# --------------------------------------------------------------------------- pre-install fixes (docs/research/2026-10-05-state-backup-preinstall-review.md)

def add_manifest(tmp_path, name, body):
    (tmp_path / "m" / (name + ".toml")).write_text('schema = 1\ncomponent = "%s"\n%s' % (name, body))


@needs_restic
def test_a_missing_sqlite_file_fails_only_its_component_and_the_run_goes_on(rb, tmp_path):
    rig = Rig(tmp_path, rb)
    add_manifest(tmp_path, "aaa", '[[dump]]\nname = "gone"\nkind = "sqlite"\npath = "%s"\n' % (tmp_path / "nowhere.db"))   # sorts before `app`
    assert rb.main(["run"]) == 1
    assert [named(s) for s in rig.snapshots()] == [["app"]], "the later component ran"
    last = json.load(open(str(tmp_path / "state" / "last-run.json")))
    assert last["failed"] == ["aaa"] and last["ok"] == ["app"], "the run record exists"
    assert any("backup of aaa on demo failed" in n and "gone" in n and "--severity critical" in n for n in rig.notices())


@needs_restic
def test_any_surprise_in_one_component_is_recorded_as_its_failure_not_a_traceback(rb, tmp_path, monkeypatch):
    rig = Rig(tmp_path, rb)
    add_manifest(tmp_path, "aaa", '[[path]]\npath = "%s"\n' % rig.state)
    real = rb.backup_component

    def flaky(cfg, entry, run=subprocess.run):
        if entry["component"] == "aaa":
            raise KeyError("surprise")
        return real(cfg, entry, run)
    monkeypatch.setattr(rb, "backup_component", flaky)
    assert rb.main(["run"]) == 1
    assert [named(s) for s in rig.snapshots()] == [["app"]]
    assert any("KeyError" in n and "aaa" in n for n in rig.notices())


@needs_restic
def test_a_volatile_component_gets_the_volatile_tag_and_restores_by_its_name(rb, tmp_path):
    rig = Rig(tmp_path, rb)
    add_manifest(tmp_path, "rooms", 'volatile = true\n[[path]]\npath = "%s"\n' % rig.state)
    assert rb.main(["run"]) == 0
    tags = sorted(sorted(named(s)) for s in rig.snapshots())
    assert tags == [["app"], ["rooms", "volatile"]]
    target = tmp_path / "rooms-restored"
    assert rb.main(["restore", "rooms", "--target", str(target)]) == 0
    assert open(str(target) + str(rig.state / "settings.json")).read() == '{"a": 1}'


def mirrored_rig(tmp_path, rb, **extra):
    rig = Rig(tmp_path, rb)
    assert rb.main(["run"]) == 0
    (tmp_path / "repos").mkdir()
    shutil.copy(str(rig.key), str(tmp_path / "repos" / "demo.key"))
    (tmp_path / "mega").mkdir()
    off = tmp_path / "mega" / ".rig-backup-offsite"
    rig.off = off
    rig.status = off / ".sync-status.json"
    rig.write_config('offsite_path = "%s"\noffsite_status_file = "%s"\n%s' % (off, rig.status, extra.get("cfg", "")))
    return rig


def write_status(rig, at=None, **over):
    rec = {"at": int(at or time.time()), "ok": True, "problems": [], "repos": {"demo": {"snapshots": 1, "not_in_cloud": 0}}, "free_bytes": 10 ** 12}
    rec.update(over)
    rig.off.mkdir(parents=True, exist_ok=True)
    rig.status.write_text(json.dumps(rec))


@needs_restic
def test_the_mirror_never_deletes_the_copy_when_the_store_is_lost_or_emptied(rb, tmp_path):
    rig = mirrored_rig(tmp_path, rb)
    write_status(rig)
    assert rb.main(["offsite"]) == 0
    copy = rig.off / "demo"
    assert len(json.loads(restic(str(copy), "snapshots", "--json").stdout)) == 1
    shutil.rmtree(str(tmp_path / "store" / "demo"))                      # the volume is lost and recreated empty
    (tmp_path / "store" / "demo").mkdir()
    assert rb.main(["offsite"]) == 1
    assert any("off-site copy of demo failed" in n and "--severity critical" in n for n in rig.notices())
    assert len(json.loads(restic(str(copy), "snapshots", "--json").stdout)) == 1, "the copy still opens and holds its snapshot"
    shutil.rmtree(str(tmp_path / "store" / "demo"))                      # a repository whose snapshots are gone, config left
    shutil.copytree(str(copy), str(tmp_path / "store" / "demo"))
    shutil.rmtree(str(tmp_path / "store" / "demo" / "snapshots"))
    (tmp_path / "store" / "demo" / "snapshots").mkdir()
    assert rb.main(["offsite"]) == 1
    assert len(json.loads(restic(str(copy), "snapshots", "--json").stdout)) == 1


@needs_restic
def test_check_writes_the_record_the_final_step_reads_and_proves_owner_slots_and_the_upload(rb, tmp_path):
    rig = mirrored_rig(tmp_path, rb)
    write_status(rig)
    assert rb.main(["offsite"]) == 0
    record = lambda: json.load(open(str(tmp_path / "state" / "last-check.json")))
    assert rb.main(["check"]) == 1
    got = record()
    assert got["owner_slots_ok"] is False and got["offsite_ok"] is True and got["ok"] is False
    (tmp_path / "owner.txt").write_text("the owner's own passphrase\n")
    assert subprocess.run([RESTIC, "-r", rig.repo, "--password-file", str(rig.key), "key", "add", "--user", "owner", "--new-password-file",
                           str(tmp_path / "owner.txt")], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=RESTIC_TIMEOUT).returncode == 0
    assert rb.main(["offsite"]) == 0                                  # the new key file reaches the copy too
    assert rb.main(["check"]) == 0
    got = record()
    assert got == dict(got, ok=True, owner_slots_ok=True, offsite_ok=True, problems=[]) and got["host"] == "demo"
    write_status(rig, at=time.time() - 9 * 3600)                      # the watch on the sync host went quiet
    assert rb.main(["check"]) == 1
    got = record()
    assert got["offsite_ok"] is False and got["owner_slots_ok"] is True and any("upload record" in p for p in got["problems"])
    assert any("backup repository check" in n and "upload record" in n and "--severity critical" in n for n in rig.notices())
    write_status(rig, ok=False, problems=["the sync is Disabled"])
    assert rb.main(["check"]) == 1 and "the sync is Disabled" in " ".join(record()["problems"])


@needs_restic
def test_a_rig_with_no_offsite_copy_configured_is_told_so_in_the_record_without_failing_the_check(rb, tmp_path):
    rig = Rig(tmp_path, rb)
    assert rb.main(["run"]) == 0
    (tmp_path / "repos").mkdir()
    shutil.copy(str(rig.key), str(tmp_path / "repos" / "demo.key"))
    (tmp_path / "owner.txt").write_text("pw\n")
    subprocess.run([RESTIC, "-r", rig.repo, "--password-file", str(rig.key), "key", "add", "--user", "owner", "--new-password-file",
                    str(tmp_path / "owner.txt")], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=RESTIC_TIMEOUT)
    assert rb.main(["check"]) == 0
    got = json.load(open(str(tmp_path / "state" / "last-check.json")))
    assert got["owner_slots_ok"] is True and got["offsite_ok"] is False and "no off-site copy is configured" in got["problems"]


@needs_restic
def test_the_offsite_copy_is_skipped_with_a_critical_notice_when_the_cloud_is_short_of_space(rb, tmp_path):
    rig = mirrored_rig(tmp_path, rb)
    write_status(rig, free_bytes=1000)
    assert rb.main(["offsite"]) == 1
    assert any("SKIPPED" in n and "twice the copy" in n and "--severity critical" in n for n in rig.notices())
    assert not (rig.off / "demo").exists(), "nothing was added to a nearly full account"
    write_status(rig, free_bytes=10 ** 12)
    assert rb.main(["offsite"]) == 0 and (rig.off / "demo" / "config").exists()


@needs_restic
def test_enroll_reads_the_exit_status_a_guest_agent_exec_reports_as_json(rb, tmp_path, monkeypatch):
    rig = Rig(tmp_path, rb, repository=str(tmp_path / "store" / "hypervisor"))
    monkeypatch.setattr(rb, "_reload_rest_server", lambda: None)
    failing = put(tmp_path / "agent-fail", '#!/bin/sh\ncat > /dev/null\necho \'{"exitcode": 3, "exited": 1, "err-data": "no such file"}\'\n', mode=0o755)
    assert rb.main(["enroll", "--host", "apphost", "--via", str(failing)]) == 1
    working = put(tmp_path / "agent-ok", '#!/bin/sh\ncat > /dev/null\necho \'{"exitcode": 0, "exited": 1}\'\n', mode=0o755)
    assert rb.main(["enroll", "--host", "apphost", "--via", str(working)]) == 0





@needs_server
def test_the_rest_server_stops_taking_data_at_its_max_size(rb, tmp_path):
    """The unit's --max-size, against the real binary, over plain HTTP (restic would retry an out-of-space answer for minutes). rest-server
    0.14.0 keeps ONE quota for the whole store, not one per repository: the cap protects the pool all the guests share."""
    import base64
    import hashlib
    import urllib.error
    import urllib.request
    port = free_port()
    root = tmp_path / "srv"
    root.mkdir()
    (tmp_path / "ht").write_text(rb.htpasswd_line("alpha", "alpha-pw") + "\n")
    proc = subprocess.Popen([REST_SERVER, "--path", str(root), "--listen", "127.0.0.1:%d" % port, "--private-repos", "--append-only",
                             "--htpasswd-file", str(tmp_path / "ht"), "--max-size", "200000"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    auth = "Basic " + base64.b64encode(b"alpha:alpha-pw").decode()

    def post(path, body=b""):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), data=body, method="POST", headers={"Authorization": auth})
        try:
            return urllib.request.urlopen(req, timeout=10).status
        except urllib.error.HTTPError as exc:
            return exc.code
    try:
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        assert post("/alpha/?create=true") == 200
        small, big = os.urandom(20000), os.urandom(300000)
        assert post("/alpha/data/" + hashlib.sha256(small).hexdigest(), small) == 200
        assert post("/alpha/data/" + hashlib.sha256(big).hexdigest(), big) == 507, "over the cap: Insufficient Storage"
    finally:
        proc.terminate()
        proc.wait(timeout=10)


@needs_restic
def test_verify_is_ok_for_single_file_paths_an_include_list_a_secret_file_and_an_empty_directory(rb, tmp_path):
    """The first live verify (2026-10-05) failed every host with 'nothing of <file> in the snapshot': the snapshots held the files, verify
    walked a file as if it were a directory. A [[path]] that is one file, a file picked by an include list, a secret file and an empty
    directory must all pass, and the tool's own config directories and a package skeleton are not 'state nobody declared'."""
    rig = Rig(tmp_path, rb)
    single = put(tmp_path / "etc" / "fstab", "UUID=1 / ext4 defaults 0 1\n", age_days=3)
    inc = put(tmp_path / "bin" / "wanted", "#!/bin/sh\n", mode=0o755, age_days=3)
    put(tmp_path / "bin" / "other", "x", age_days=3)
    secret = put(tmp_path / "etc" / "litellm" / ".env", "KEY=abc\n", mode=0o644, age_days=3)      # world-readable on purpose
    (tmp_path / "empty-dir").mkdir()
    add_manifest(tmp_path, "singles", '''[[path]]
path = "%s"
[[path]]
path = "%s"
include = ["wanted"]
[[path]]
path = "%s"
class = "secret"
[[path]]
path = "%s"
''' % (single, tmp_path / "bin", secret, tmp_path / "empty-dir"))
    for name in ("rig-backup", "rig-backup.d", "lighttpd"):
        put(rig.undecl / name / "f", "recent")
    assert rb.main(["run"]) == 0
    listing = restic(rig.repo, "ls", "latest", "--tag", "singles").stdout
    assert str(single) in listing and str(inc) in listing and str(secret) in listing and str(tmp_path / "bin" / "other") not in listing
    assert rb.main(["verify"]) == 0
    report = json.load(open(str(tmp_path / "state" / "last-verify.json")))
    assert report["ok"] is True and report["components"]["singles"]["problems"] == [] and report["undeclared"] == []
    out = tmp_path / "restored-singles"
    assert rb.main(["restore", "singles", "--target", str(out)]) == 0
    assert stat.S_IMODE(os.stat(str(out) + str(secret)).st_mode) == 0o600, "a single secret file comes back 0600"
    assert os.path.isfile(str(out) + str(single))
