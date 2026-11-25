"""docs/design/2026-10-26-third-party-updates-litellm-openhands.md, steps t1-t3, in rig-update: the pins as the one writer of
`rig-update litellm|canvas` (--off-pin journaled as drift), the full lock and its reader, the schema switch in the gateway's .env,
--baseline-only (t2) and --migrate-only (t3). The gateway agent runs here with its host calls stubbed; the host side runs against
fake guests, and every --dry-run is held to read-only agent commands and an untouched history.tsv."""
import hashlib
import json
import os
import re
import shutil
import sys
import types

import pytest

import conftest

ROOT = conftest.REPO_ROOT
RIG_UPDATE = ROOT + "/devtools-stacks/host-scripts/rig-update"
LOCK = ROOT + "/core/litellm/litellm.lock"
MANIFEST = ROOT + "/release.toml"
CORE_MANIFEST = ROOT + "/core/release.toml"
READ_ONLY = {"probe", "ledger_check", "inflight", "pending_plan", "drift", "rooms", "status", "freeze"}
PENDING = ["20260814000000_add_proxy_worker_heartbeat", "20260819000000_shadow_eval_max_budget"]


@pytest.fixture(scope="module")
def ru():
    return conftest._load_module_from_path(RIG_UPDATE, "rig_update_third_party", {})


def _pins_dir(tmp_path, studio=None, core=None, lock=True):
    d = tmp_path / "pins"
    d.mkdir(exist_ok=True)
    shutil.copy(MANIFEST, d / "studio.toml") if studio is None else (d / "studio.toml").write_text(studio)
    shutil.copy(CORE_MANIFEST, d / "core.toml") if core is None else (d / "core.toml").write_text(core)
    if lock:
        shutil.copy(LOCK, d / "litellm.lock")
    return str(d)


def _lock_freeze():
    """The freeze an environment built from the committed lock prints (name==version, one per line)."""
    text = re.sub(r"\\\s*\n", " ", open(LOCK, encoding="utf-8").read())
    return "".join(l.split()[0] + "\n" for l in text.splitlines() if l.strip() and not l.startswith("#"))


# ------------------------------------------------------------------------------------------------ the pins and the lock
def test_the_studio_manifest_pins_what_runs_today_and_names_a_lock_that_reads_back(ru, tmp_path):
    pins = ru.load_pins(_pins_dir(tmp_path))
    lit, canvas = pins["litellm"], pins["agent_canvas"]
    assert ru.pin_version(lit) == "1.100.4" and lit["python"] == "3.12" and lit["drift_allow"] == []
    assert lit["_lock_path"].endswith("/litellm.lock") and lit["lock"] == "litellm/litellm.lock" and lit["_source"].endswith("/core.toml")
    assert re.match(r"^sha256:[0-9a-f]{64}$", canvas["digest"]) and canvas["version"] == "1.46.0"
    assert canvas["image"] == "ghcr.io/openhands/agent-canvas" and len(canvas["revision"]) == 40
    lock = ru.parse_lock(open(LOCK, encoding="utf-8").read())
    assert len(lock) == 134 and all(v["hashes"] for v in lock.values())
    assert lock["litellm"]["version"] == "1.100.4" and lock["prisma"]["version"] == "0.15.0"
    assert ru.lock_vs_freeze(lock, _lock_freeze()) == []
    assert "agrees" in ru.lock_line(lit, _lock_freeze())


def test_the_manifest_still_cuts_and_its_version_line_is_the_top_level_one():
    sys.path.insert(0, ROOT + "/rig")
    try:
        import releaselib
    finally:
        sys.path.pop(0)
    text = open(MANIFEST, encoding="utf-8").read()
    data = releaselib.load_manifest(text)
    assert data["third_party"]["agent_canvas"]["version"] == "1.46.0"
    bumped = releaselib.load_manifest(releaselib.with_version(text, "0.1.0"))
    assert bumped["version"] == "0.1.0" and bumped["third_party"]["agent_canvas"]["version"] == "1.46.0"


def test_a_pin_in_both_manifests_is_refused_one_writer(ru, tmp_path):
    core = '[third_party.litellm]\nspec = "litellm[proxy]==1.100.4"\n'
    with pytest.raises(ru.Refuse, match="one writer"):
        ru.load_pins(_pins_dir(tmp_path, studio=open(MANIFEST, encoding="utf-8").read() + core))
    assert ru.load_pins(str(tmp_path / "nothing-here")) == {}


def test_the_target_is_the_pin_and_anything_else_needs_off_pin_and_a_why(ru):
    assert ru.choose_target("1.100.4", None, False, "") == ("1.100.4", False)
    assert ru.choose_target("1.100.4", "1.100.4", True, "") == ("1.100.4", False)
    with pytest.raises(ru.Refuse, match="is not the pin"):
        ru.choose_target("1.100.4", "1.106.4", False, "")
    with pytest.raises(ru.Refuse, match="needs --why"):
        ru.choose_target("1.100.4", "1.106.4", True, "  ")
    assert ru.choose_target("1.100.4", "1.106.4", True, "a security fix") == ("1.106.4", True)
    with pytest.raises(ru.Refuse, match="no litellm pin is installed"):
        ru.choose_target("", None, False, "")
    assert ru.choose_target("", "1.100.4", True, "before the first ship") == ("1.100.4", True)


def test_a_lock_is_built_from_the_freeze_and_its_reader_names_every_difference(ru):
    hashes = {("a-b", "1.0"): ["1" * 64, "0" * 64], ("C_d", "2.0"): ["2" * 64]}
    text = ru.build_lock("a-b==1.0\nC_d==2.0\n", lambda n, v: hashes[(n, v)], ["generated for a test"])
    assert text.startswith("# generated for a test\n") and "--hash=sha256:" + "0" * 64 in text
    lock = ru.parse_lock(text)
    assert lock["a-b"]["hashes"] == ["0" * 64, "1" * 64] and lock["c-d"]["version"] == "2.0"
    assert ru.lock_vs_freeze(lock, "A_B==1.0\nc.d==2.0\n") == []
    diffs = ru.lock_vs_freeze(lock, "a-b==1.1\nextra==3\n")
    assert diffs == ["a-b: environment 1.1, lock 1.0", "C_d==2.0 is in the lock, not in the environment",
                     "extra==3 is in the environment, not in the lock"]
    with pytest.raises(ru.Refuse, match="no file"):
        ru.build_lock("x==1\n", lambda n, v: [], [])
    with pytest.raises(ru.Refuse, match="not name==version"):
        ru.build_lock("-e git+https://x/y\n", lambda n, v: ["0" * 64], [])
    with pytest.raises(ru.Refuse, match="not a lock line"):
        ru.parse_lock("x==1\n")


def test_only_files_that_install_on_cpython_312_linux_x86_64_are_hashed(ru):
    fits = ru.wheel_fits
    assert fits("pkg-1.0.tar.gz") and fits("pkg-1.0-py3-none-any.whl") and fits("pkg-1.0-py2.py3-none-any.whl")
    assert fits("pkg-1.0-cp312-cp312-manylinux_2_17_x86_64.manylinux2014_x86_64.whl")
    assert fits("pkg-1.0-cp38-abi3-manylinux_2_28_x86_64.whl")
    assert not fits("pkg-1.0-cp313-cp313-manylinux_2_17_x86_64.whl") and not fits("pkg-1.0-cp312-cp312-win_amd64.whl")
    assert not fits("pkg-1.0-cp312-cp312-manylinux_2_17_aarch64.whl") and not fits("pkg-1.0-cp313-abi3-manylinux_2_28_x86_64.whl")


# ------------------------------------------------------------------------------------------------ the gateway agent
def _agent(ru, tmp_path, **over):
    ns = {"__name__": "rig_update_agent"}
    exec(compile(ru.COMMON + ru.GATEWAY, "rig-update-gateway-agent", "exec"), ns)
    said = {}
    (tmp_path / "backups").mkdir(exist_ok=True)
    ns.update(result=lambda **kw: said.update(kw), BACKUPS=str(tmp_path / "backups"),
              pgenv=lambda url=None, db=None: {"PGDATABASE": db or "litellm", "PGHOST": "127.0.0.1", "PGUSER": "litellm"},
              main_pid=lambda: "4242", readiness=lambda: (200, {}))
    ns.update(over)
    return ns, said


def test_the_schema_switch_writes_one_line_keeps_every_other_and_never_says_a_value(ru, tmp_path, monkeypatch):
    etc = tmp_path / "etc"
    etc.mkdir()
    for name in ("envfile.py", "filestore.py"):
        shutil.copy(ROOT + "/core/lib/" + name, etc / name)
    env = etc / ".env"
    env.write_text('DATABASE_URL="postgresql://litellm:s3cret-pw@127.0.0.1:5432/litellm"\nLITELLM_MASTER_KEY="sk-master-value"\n')
    os.chmod(env, 0o600)
    monkeypatch.setattr(sys, "path", list(sys.path))
    ns, said = _agent(ru, tmp_path, ETC=str(etc), ENV=str(env))
    md5 = hashlib.md5(env.read_bytes()).hexdigest()
    ns["c_schema_switch"]({"apply": False})
    assert said["would_write"] and not said["present"] and said["keys"] == 2 and said["md5"] == md5
    assert hashlib.md5(env.read_bytes()).hexdigest() == md5                                  # read only
    said.clear()
    ns["c_schema_switch"]({"apply": True})
    assert said["ok"] and said["other_keys_unchanged"] and said["keys_after"] == 3 and said["mode"] == "0600"
    text = env.read_text()
    assert text.count("DISABLE_SCHEMA_UPDATE=true") == 1 and "s3cret-pw" in text and "sk-master-value" in text
    assert "s3cret" not in json.dumps(said) and "sk-master" not in json.dumps(said)
    assert (etc / ".env.bak-schema-switch").exists() and oct(os.stat(env).st_mode & 0o777) == "0o600"
    said.clear()
    ns["c_schema_switch"]({"apply": True})
    assert said["already"] and said["assignments"] == 1                                       # idempotent


def test_a_switch_set_to_something_else_is_corrected_in_its_place(ru, tmp_path, monkeypatch):
    etc = tmp_path / "etc"
    etc.mkdir()
    for name in ("envfile.py", "filestore.py"):
        shutil.copy(ROOT + "/core/lib/" + name, etc / name)
    env = etc / ".env"
    env.write_text("A=1\nDISABLE_SCHEMA_UPDATE=false\nB=2\n")
    os.chmod(env, 0o600)
    monkeypatch.setattr(sys, "path", list(sys.path))
    ns, said = _agent(ru, tmp_path, ETC=str(etc), ENV=str(env))
    ns["c_schema_switch"]({"apply": True})
    assert said["ok"] and env.read_text() == "A=1\nDISABLE_SCHEMA_UPDATE=true\nB=2\n"


MIGRATIONS = {
    "20260814000000_add_proxy_worker_heartbeat": 'CREATE TABLE "LiteLLM_ProxyWorkerHeartbeat" ("worker_id" TEXT NOT NULL);\n',
    "20260818000000_add_spend_log_timestamps": 'ALTER TABLE "LiteLLM_SpendLogs" ADD COLUMN "x" TEXT;\n',
    "20260819000000_shadow_eval_max_budget": '-- AlterTable\nALTER TABLE "LiteLLM_ShadowEvalJob" ADD COLUMN     "max_budget" DOUBLE PRECISION;\n',
}
CLIENT = ('model LiteLLM_ProxyWorkerHeartbeat {\n  worker_id String @id\n}\n\nmodel LiteLLM_ShadowEvalJob {\n  id String @id\n'
          '  max_budget Float?\n}\n\nmodel LiteLLM_SpendLogs {\n  x String?\n}\n')


def _ledger_world(ru, tmp_path, applied_after, record_pending, client=CLIENT):
    mig = tmp_path / "migrations"
    for name, sql in MIGRATIONS.items():
        (mig / name).mkdir(parents=True)
        (mig / name / "migration.sql").write_text(sql)
    (tmp_path / "schema.prisma").write_text(client)
    ledgers = [{"exists": True, "applied": ["20260818000000_add_spend_log_timestamps"], "failed": []},
               {"exists": True, "applied": applied_after, "failed": []}]
    ran = []

    def ledger():
        return ledgers[0] if len(ran) == 0 or not any(r[:2] == ["migrate", "deploy"] for r in ran) else ledgers[1]

    def prisma(args, env=None, timeout=900, root=None):
        ran.append(list(args))
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    ns, said = _agent(ru, tmp_path, extras=lambda root=None: (str(tmp_path / "schema.prisma"), str(mig), sorted(MIGRATIONS)),
                      proxy_schema=lambda root=None: str(tmp_path / "schema.prisma"), ledger=ledger, prisma=prisma,
                      psql=lambda sql, db=None: "t" if "to_regclass" in sql else "0",
                      dist=lambda name, root=None: ("1.100.4", ""))
    if record_pending is not None:
        (tmp_path / "backups" / "ledger-baseline-litellm.json").write_text(json.dumps({"pending": record_pending}))
    return ns, said, ran


def test_migrate_only_applies_exactly_what_the_baseline_left_pending_without_a_restart(ru, tmp_path):
    ns, said, ran = _ledger_world(ru, tmp_path, applied_after=sorted(MIGRATIONS), record_pending=PENDING)
    ns["c_pending_plan"]({})
    assert said["pending"] == PENDING and not said["problems"] and ran == []                 # the plan reads only
    assert said["plan"][1]["statements"] == ["add column nullable"] and said["plan"][0]["statements"] == ["create table"]
    said.clear()
    ns["c_migrate_only"]({})
    assert said["ok"] and said["applied"] == PENDING and said["pid_before"] == said["pid_after"] == "4242"
    assert ran == [["migrate", "deploy", "--schema", str(tmp_path / "schema.prisma")]]


def test_migrate_only_refuses_a_pending_set_the_baseline_did_not_prove(ru, tmp_path):
    ns, said, ran = _ledger_world(ru, tmp_path, applied_after=sorted(MIGRATIONS), record_pending=PENDING[:1])
    ns["c_migrate_only"]({})
    assert not said["ok"] and "is not the set the baseline left pending" in said["error"] and ran == []
    ns, said, ran = _ledger_world(ru, tmp_path / "b", applied_after=sorted(MIGRATIONS), record_pending=None)
    ns["c_migrate_only"]({})
    assert not said["ok"] and "no baseline record" in said["error"] and ran == []


def test_migrate_only_refuses_a_migration_the_running_client_does_not_know(ru, tmp_path):
    client = CLIENT.replace("  max_budget Float?\n", "")
    ns, said, ran = _ledger_world(ru, tmp_path, applied_after=sorted(MIGRATIONS), record_pending=PENDING, client=client)
    ns["c_migrate_only"]({})
    assert not said["ok"] and "column LiteLLM_ShadowEvalJob.max_budget" in said["error"] and ran == []


def test_migrate_only_says_so_when_a_migration_does_not_land(ru, tmp_path):
    ns, said, ran = _ledger_world(ru, tmp_path, applied_after=["20260818000000_add_spend_log_timestamps", PENDING[0]],
                                  record_pending=PENDING)
    ns["c_migrate_only"]({})
    assert not said["ok"] and "applied ['20260814000000_add_proxy_worker_heartbeat'] of" in said["error"]


def test_migrate_only_without_a_ledger_points_at_the_baseline(ru, tmp_path):
    ns, said = _agent(ru, tmp_path, extras=lambda root=None: ("/x/schema.prisma", "/x", []),
                      ledger=lambda: {"exists": False, "applied": [], "failed": []})
    ns["c_migrate_only"]({})
    assert not said["ok"] and "run --baseline-only first" in said["error"]


def test_a_second_migrate_only_finds_nothing_pending_and_refuses_nothing(ru, tmp_path):
    ns, said, ran = _ledger_world(ru, tmp_path, applied_after=sorted(MIGRATIONS), record_pending=PENDING)
    ns["ledger"] = lambda: {"exists": True, "applied": sorted(MIGRATIONS), "failed": []}
    ns["c_pending_plan"]({})
    assert said["pending"] == [] and said["problems"] == []
    said.clear()
    ns["c_migrate_only"]({})
    assert said["ok"] and said["skipped"] == "nothing is pending" and ran == []


def test_the_drift_rule_is_migrate_status_plus_the_filtered_diff(ru, tmp_path):
    outs = {"status": (0, "Database schema is up to date!"),
            "diff": (0, '-- CreateIndex\nCREATE INDEX "a_idx" ON "T"("a");\n\n-- AlterTable\nALTER TABLE "T" ADD COLUMN "b" TEXT;\n')}

    def prisma(args, env=None, timeout=900, root=None):
        rc, out = outs[args[1]]
        return types.SimpleNamespace(returncode=rc, stdout=out, stderr="")

    ns, said = _agent(ru, tmp_path, prisma=prisma, extras=lambda root=None: ("/x/schema.prisma", "/x", []),
                      proxy_schema=lambda root=None: "/nonexistent", ledger=lambda: {"exists": True, "applied": [], "failed": []})
    ns["c_drift"]({"allow": [r'^CREATE INDEX "a_idx"']})
    assert not said["clean"] and said["drift"] == ['ALTER TABLE "T" ADD COLUMN "b" TEXT'] and len(said["filtered"]) == 1
    outs["diff"] = (0, "-- This is an empty migration.\n")
    said.clear()
    ns["c_drift"]({})
    assert said["clean"] and said["drift"] == [] and said["status_ok"]


def test_synthetic_rows_are_made_up_from_the_column_types_never_copied(ru, tmp_path):
    ns, _ = _agent(ru, tmp_path)
    cols = [("id", "text", "text", "NO", False), ("n", "integer", "int4", "NO", False), ("note", "text", "text", "YES", False),
            ("at", "timestamp without time zone", "timestamp", "NO", False), ("made", "timestamp", "timestamp", "NO", True),
            ("kind", "USER-DEFINED", "Kind", "NO", False)]
    sql = ns["_synthetic_sql"]("T", cols, 5)
    assert sql.startswith('INSERT INTO "T" ("id", "n", "at", "kind") SELECT ') and "generate_series(1, 5)" in sql
    assert "'synthetic-' || g" in sql and "pg_enum" in sql and '"note"' not in sql and '"made"' not in sql
    assert ns["_synthetic_sql"]("T", [("x", "tsvector", "tsvector", "NO", False)], 1) is None


def test_only_a_scratch_database_can_be_named(ru, tmp_path):
    ns, said = _agent(ru, tmp_path, live_db=lambda: "litellm")
    assert ns["SCRATCH"].match("litellm_rigupdate_scratch") and not ns["SCRATCH"].match("litellm")
    ns["c_scratch_db"]({"action": "drop", "name": "litellm"})
    assert not said["ok"] and "not a scratch database" in said["error"]
    assert ru.SCRATCH_DB.pattern == ns["SCRATCH"].pattern


# ------------------------------------------------------------------------------------------------ the host side
class FakeHost:
    def __init__(self, label, answers):
        self.label, self.ident, self.kind, self.answers, self.calls = label, label.split()[1], "pct", answers, []

    def agent(self, source, command, payload=None, timeout=600, stream=True):
        self.calls.append((command, dict(payload or {})))
        got = self.answers.get(command, {"ok": True})
        return dict(got(payload or {}) if callable(got) else got)

    def run(self, argv, stdin=None, timeout=600, stream=False):
        self.calls.append(("run", {"argv": list(argv)}))
        return 0, "", ""


def _probe(**over):
    base = {"ok": True, "version": "1.100.4", "extras": "0.4.89", "python": "3.12", "migrations": 157,
            "requirements": [{"name": "litellm", "extras": ["proxy"], "specifier": "==1.100.4"}, {"name": "prisma"}],
            "ledger": {"exists": False, "tables": 80}, "pending": [], "failed_migrations": [], "patched": [], "db_local": True,
            "has_llm_verify": False, "schema_switch": "", "freeze": _lock_freeze(), "free_mb": 15000, "db_mb": 955,
            "db_name": "litellm", "running_version": "1.100.4"}
    base.update(over)
    return base


@pytest.fixture
def world(ru, tmp_path, monkeypatch):
    gw = FakeHost("CT 104 gateway", {
        "probe": lambda p: _probe(), "ledger_check": {"ok": True, "exists": False, "same": False, "summary": "two tables"},
        "inflight": {"ok": True, "in_flight": 0},
        "schema_switch": lambda p: {"ok": True, "would_write": True, "keys": 25, "mode": "0600", "md5": "a" * 32, "present": False,
                                    "is_true": False, "assignments": 0} if not p.get("apply") else
        {"ok": True, "written": True, "md5_before": "a" * 32, "md5_after": "b" * 32, "keys_before": 25, "keys_after": 26,
         "mode": "0600", "other_keys_unchanged": True, "backup": "/etc/litellm/.env.bak-schema-switch"},
        "pending_plan": {"ok": True, "ledger": True, "applied": 152, "pending": PENDING, "problems": [], "db": "litellm",
                         "extras": "0.4.89", "version": "1.100.4", "pid": "4242", "ready": 200,
                         "plan": [{"name": n, "statements": ["create table"], "rows": {}} for n in PENDING]},
        "drift": {"ok": True, "clean": True, "status_ok": True, "status": "up to date", "drift": [], "filtered": []},
        "dump": {"ok": True, "dir": "/var/backups/rig-update/dump-litellm-x", "dump_mb": 120, "db_mb": 955, "table_data": 80,
                 "seconds": 40},
        "baseline": {"ok": True, "baselined": 152, "total": 157, "pending": PENDING, "seconds": 1100, "record": "/r.json"},
        "migrate_only": {"ok": True, "applied": PENDING, "seconds": 3, "pid_before": "4242", "pid_after": "4242",
                         "ready_before": 200, "ready_after": 200},
        "stage": {"ok": False, "error": "stopped here by the test"},
    })
    dv = FakeHost("CT 109 devtools", {"rooms": {"ok": True, "running": [], "by_status": {}}})
    hosts = {"gateway": gw, "devtools": dv, "local-model": FakeHost("CT 110 x", {}), "apphost": FakeHost("VM 105 x", {})}
    monkeypatch.setattr(ru, "PINS", _pins_dir(tmp_path))
    monkeypatch.setattr(ru, "HISTORY", str(tmp_path / "history.tsv"))
    monkeypatch.setattr(ru, "STATE_DIR", str(tmp_path))
    monkeypatch.setattr(ru, "LOG", str(tmp_path / "rig-update.log"))
    monkeypatch.setattr(ru, "LOCK", str(tmp_path / "rig-update.lock"))
    monkeypatch.setattr(ru, "pypi", lambda package: ({"1.99.0": "2026-09-01T00:00:00Z", "1.100.4": "2026-09-20T00:00:00Z", "1.106.4": "2026-10-25T00:00:00Z"}, "1.106.4"))
    monkeypatch.setattr(ru, "resolve_hosts", lambda args: hosts)
    monkeypatch.setattr(ru.os, "geteuid", lambda: 0)
    notes = []
    monkeypatch.setattr(ru, "notify", lambda hosts, args, text, urgent=True: notes.append(text) or True)
    return types.SimpleNamespace(gw=gw, dv=dv, hosts=hosts, history=tmp_path / "history.tsv", notes=notes)


def _commands(host):
    return [c for c, _ in host.calls]


@pytest.mark.parametrize("argv", [
    ["litellm", "--dry-run"],
    ["litellm", "1.106.4", "--off-pin", "--why", "a proof", "--dry-run"],
    ["litellm", "--schema-switch", "--dry-run"],
    ["litellm", "--baseline-only", "--dry-run"],
    ["litellm", "--migrate-only", "--dry-run"],
    ["litellm", "--baseline-only", "--db", "litellm_rigupdate_scratch", "--dry-run"],
    ["litellm", "--scratch-db", "create", "--dry-run"],
])
def test_every_dry_run_asks_only_read_only_questions_and_journals_nothing(ru, world, argv, capsys):
    rc = ru.main(["--no-notify"] + argv)
    out = capsys.readouterr().out
    assert rc in (0, 3), out
    asked = {c for c, p in world.gw.calls + world.dv.calls if not (c == "schema_switch" and p == {"apply": False})}
    assert asked <= READ_ONLY, world.gw.calls
    assert not world.history.exists() and not os.path.exists(ru.LOCK)
    assert "nothing was changed" in out or "nothing to do" in out


def test_the_pin_dry_run_names_the_pin_the_lock_and_the_switch(ru, world, capsys):
    assert ru.main(["--no-notify", "litellm", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "pin: litellm[proxy]==1.100.4 (python 3.12, with prisma, google-cloud-aiplatform)" in out
    assert "134 packages); the live environment agrees with it" in out
    assert "DISABLE_SCHEMA_UPDATE is NOT set to true" in out and "already at 1.100.4 (the pin) - nothing to do" in out


def test_an_off_pin_dry_run_names_the_drift_and_the_missing_switch_blocks_a_move(ru, world, capsys):
    assert ru.main(["--no-notify", "litellm", "1.106.4", "--off-pin", "--why", "a proof", "--dry-run"]) == 3
    out = capsys.readouterr().out
    assert "OFF PIN: 1.106.4 instead of the pin 1.100.4 - a real run records components.litellm.drift" in out
    assert "a real run would REFUSE: DISABLE_SCHEMA_UPDATE=true is not in /etc/litellm/.env" in out
    assert ru.main(["--no-notify", "litellm", "1.106.4", "--dry-run"]) == 3
    assert "is not the pin (1.100.4)" in capsys.readouterr().out


def test_a_real_off_pin_run_journals_the_drift_before_it_touches_anything(ru, world):
    world.gw.answers["probe"] = lambda p: _probe(schema_switch="true")
    assert ru.main(["--no-notify", "litellm", "1.106.4", "--off-pin", "--why", "a security fix"]) == 1   # the stage stub fails
    rows = world.history.read_text().splitlines()
    assert rows[1].split("\t")[1:] == ["components.litellm.drift", "CT 104 gateway", "1.100.4", "1.106.4", "off-pin: a security fix"]


def test_the_schema_switch_journals_the_md5s_and_restarts_nothing(ru, world):
    assert ru.main(["--no-notify", "litellm", "--schema-switch"]) == 0
    assert [c for c, p in world.gw.calls] == ["schema_switch", "schema_switch"] and world.gw.calls[1][1] == {"apply": True}
    row = world.history.read_text().splitlines()[1].split("\t")
    assert row[1:5] == ["litellm.env", "CT 104 gateway", "DISABLE_SCHEMA_UPDATE absent", "DISABLE_SCHEMA_UPDATE=true"]
    assert row[5].startswith("ok, no restart")


def test_the_baseline_dumps_first_holds_the_reload_lock_around_the_proof_and_journals(ru, world):
    assert ru.main(["--no-notify", "litellm", "--baseline-only"]) == 0
    order = [c for c in _commands(world.gw) if c not in READ_ONLY]
    assert order == ["dump", "hold", "baseline", "release"]
    assert all(not p.get("db") for _c, p in world.gw.calls)
    row = world.history.read_text().splitlines()[1].split("\t")
    assert row[1] == "litellm.ledger" and row[4] == "152/157 applied" and PENDING[0] in row[5]


def test_a_scratch_baseline_never_holds_the_live_proxy_and_is_not_journaled(ru, world):
    assert ru.main(["--no-notify", "litellm", "--baseline-only", "--db", "litellm_rigupdate_scratch"]) == 0
    assert [c for c in _commands(world.gw) if c not in READ_ONLY] == ["dump", "baseline"]
    assert all(p.get("db") == "litellm_rigupdate_scratch" for _c, p in world.gw.calls)
    assert not world.history.exists()
    assert ru.main(["--no-notify", "litellm", "--baseline-only", "--db", "litellm"]) == 3       # never the live one by name


def test_a_refused_baseline_releases_the_hold_and_stops(ru, world):
    world.gw.answers["baseline"] = {"ok": False, "error": "the live schema has objects no migration builds"}
    assert ru.main(["--no-notify", "litellm", "--baseline-only"]) == 3
    assert [c for c in _commands(world.gw) if c not in READ_ONLY] == ["dump", "hold", "baseline", "release"]
    assert "baseline refused" in world.history.read_text()


def test_migrate_only_runs_dump_hold_deploy_drift_release_and_checks_the_pid(ru, world):
    assert ru.main(["--no-notify", "litellm", "--migrate-only"]) == 0
    assert [c for c in _commands(world.gw) if c not in ("probe", "pending_plan")] == \
        ["drift", "dump", "hold", "migrate_only", "drift", "release"]
    row = world.history.read_text().splitlines()[1].split("\t")
    assert row[1] == "litellm.ledger" and row[3] == "2 pending" and row[5].startswith("ok in")


def test_migrate_only_fails_loudly_when_the_proxy_restarted_or_drift_remains(ru, world):
    world.gw.answers["migrate_only"] = dict(world.gw.answers["migrate_only"], pid_after="5151")
    drifts = iter([{"ok": True, "clean": False, "drift": ["x"]}, {"ok": True, "clean": False, "status_ok": True, "drift": ["CREATE TABLE y"],
                                                                    "filtered": [], "status": "ok"}])
    world.gw.answers["drift"] = lambda p: next(drifts)
    assert ru.main(["--no-notify", "litellm", "--migrate-only"]) == 1
    assert "release" in _commands(world.gw)
    assert "MainPID 4242 -> 5151" in world.notes[0] and "drift" in world.notes[0]
    assert "FAILED" in world.history.read_text()


def test_migrate_only_refuses_what_the_plan_found_wrong(ru, world):
    world.gw.answers["pending_plan"] = dict(world.gw.answers["pending_plan"], problems=["no _prisma_migrations ledger in litellm"])
    assert ru.main(["--no-notify", "litellm", "--migrate-only"]) == 3
    assert "dump" not in _commands(world.gw)


def test_the_canvas_installs_its_pin_and_anything_else_is_drift(ru, world, monkeypatch, capsys):
    pin = ru.load_pins()["agent_canvas"]
    other = "sha256:" + "4" * 64
    world.dv.answers["status"] = {"ok": True, "pins": [{"stack": "agent-canvas", "file": "/opt/stacks/agent-canvas/compose.yaml",
                                                       "line": 12, "repo": pin["image"], "digest": pin["digest"]}], "rooms": {}}

    class Reg:
        def __init__(self, image):
            pass

        def info(self, ref):
            return {"digest": pin["digest"] if ref in (pin["digest"], pin["version"]) else other, "version": pin["version"] if ref in (
                pin["digest"], pin["version"]) else "1.33.0", "created": "", "revision": "", "source": ""}

    monkeypatch.setattr(ru, "Registry", Reg)
    assert ru.main(["--no-notify", "canvas", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "pin: %s %s" % (pin["version"], pin["digest"][:19]) in out and "already pinned" in out
    assert ru.main(["--no-notify", "canvas", "1.33.0", "--dry-run"]) == 3
    assert "is not the pin" in capsys.readouterr().out
    assert ru.main(["--no-notify", "canvas", "1.33.0", "--off-pin", "--why", "a proof", "--dry-run"]) == 0
    assert "OFF PIN: sha256:444444444444 (1.33.0) instead of the pin" in capsys.readouterr().out
    assert not world.history.exists()


def test_the_ledger_verbs_take_no_version_and_one_at_a_time(ru, world):
    assert ru.main(["--no-notify", "litellm", "1.100.4", "--baseline-only", "--dry-run"]) == 3
    assert ru.main(["--no-notify", "litellm", "--baseline-only", "--schema-switch", "--dry-run"]) == 3
    assert ru.main(["--no-notify", "litellm", "--db", "litellm_rigupdate_scratch", "--dry-run"]) == 3
    assert world.gw.calls == []


# ------------------------------------------------------------------------------------------------ rig-ship installs the pins
def _rig_ship():
    return conftest._load_module_from_path(ROOT + "/rig/rig-ship", "rig_ship_pins", {})


def test_rig_ship_installs_the_manifests_and_the_lock_into_serv1_pins():
    rs = _rig_ship()
    pins = "/usr/local/lib/rig-update/pins/"
    assert [tuple(t) for t in rs.resolve("release.toml").targets] == [("serv1", pins + "studio.toml", "write")]
    assert [tuple(t) for t in rs.resolve("core/release.toml").targets] == [("serv1", pins + "core.toml", "write")]
    lock = [("serv1", pins + "litellm.lock", "write")]
    assert [tuple(t) for t in rs.resolve("core/litellm/litellm.lock").targets] == lock          # the core's lock is the only one
    assert "/usr/local/lib/rig-update/pins/*" in rs.script_write("0" * 40, [])
    assert rs.build_plan([("M", "release.toml"), ("M", "core/release.toml"), ("M", "core/litellm/litellm.lock")]).refusals == []
