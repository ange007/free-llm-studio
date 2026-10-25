"""Project sources and sync, v2 (design 2026-10-25, steps s9 and s10): the Storages form from rclone's own providers JSON, the storage verbs and
OAuth through the app host, the rclone jobs (pull, push, backup, bisync with its safety flags) as transient units, the schedule and its
notices, conflicts and their card, sources "from a storage", WebDAV, and the 8.6 re-point tool (prepared, never applied here).

The panel half runs in process on a scratch settings store and a fake door; the app host half runs its modules in process with a fake command
runner and a fake rcd session on a scratch tree: nothing touches a host, nothing calls ssh, rclone or systemd.
"""
import json
import os
import re
import time

import pytest

import conftest
import rigcore.common.projectsource as ps
import rigcore.panel.inbox as inbox
import rigcore.panel.projectnew as projectnew
import rigcore.panel.projsync as projsync
import rigcore.panel.storages as storages
from test_project_sync_v1_2026_10_25 import Door, System, hostlib, panel  # noqa: F401 - fixtures and fakes shared with v1

FIXTURE = os.path.join(conftest.REPO_ROOT, "tests", "fixtures", "rclone_providers_2026_10_25.json")
APP = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts")
PASS = "FAKE" + "storagePASSWORD42"


@pytest.fixture(autouse=True)
def _own_store(monkeypatch):
    """The settings module projsync holds is this test's store too (a test that reloads rigcore leaves projsync with an older module object)."""
    store = conftest.registry_store()
    monkeypatch.setattr(projsync._settings, "STORE", store)
    monkeypatch.setattr(projsync._settings, "STORE_RO", store + ".ro")
    projsync._settings._CACHE.update(path=None, stamp=None, data={})


def providers():
    with open(FIXTURE, encoding="utf-8") as fh:
        return json.load(fh)["providers"]


def field_names(fields):
    return [f["name"] for f in fields]


# ---------------------------------------------------------------------------------------------------- the form is rclone's

def test_the_form_follows_rclones_option_flags_and_names_no_provider():
    listed = providers()
    assert [t["name"] for t in storages.type_list(listed)] == [p["Name"] for p in listed if not p.get("Hide")]
    sftp = storages.form_spec(listed, "sftp")
    by = {f["name"]: f for f in sftp}
    assert by["host"]["required"] and by["pass"]["password"] and by["pass"]["secret"] and by["pass"]["default"] == ""
    first_advanced = next(i for i, f in enumerate(sftp) if f["advanced"])
    assert all(f["advanced"] for f in sftp[first_advanced:]) and sftp[0]["required"]          # required first, the advanced folded last
    hidden = dict(listed[0]["Options"][0], Name="secret_knob", Hide=storages.HIDE_CONFIGURATOR)
    assert "secret_knob" not in field_names(storages.form_spec([dict(listed[0], Options=[hidden])], listed[0]["Name"]))
    # a type with rclone's `provider` option: its choice filters the other options and their examples (comma list, `!` negation)
    s3 = next(p for p in listed if any(o.get("Name") == storages.PROVIDER_OPTION for o in p["Options"]))
    assert storages.has_provider_choice(listed, s3["Name"])
    filtered = [o for o in s3["Options"] if o.get("Provider")]
    chosen = filtered[0]["Provider"].lstrip("!").split(",")[0]
    other = storages.form_spec(listed, s3["Name"], "NoSuchMaker")
    mine = storages.form_spec(listed, s3["Name"], chosen)
    assert field_names(mine) != field_names(other)
    for f in mine:
        source = next(o for o in s3["Options"] if o["Name"] == f["name"])
        assert storages._filter_takes(source.get("Provider"), chosen)
    assert storages._filter_takes("!a,b", "c") and not storages._filter_takes("!a,b", "a") and storages._filter_takes("", "x")
    # no provider and no type is named in the code that draws or runs the storages (owner rule: universal logic only)
    names = {p["Name"] for p in listed} | {e.get("Value") for o in s3["Options"] if o.get("Name") == "provider" for e in o.get("Examples") or []}
    for path in (storages.__file__, os.path.join(APP, "projstore.py"), os.path.join(APP, "projjobs.py")):
        text = open(path, encoding="utf-8").read()
        quoted = set(re.findall(r"[\"']([A-Za-z0-9]+)[\"']", text))
        assert not (quoted & names), (path, quoted & names)


def test_a_question_is_drawn_by_the_same_renderer_and_a_token_question_names_its_command():
    view = storages.question_view({"ok": True, "done": False, "state": "*oauth-authorize,teamdrive,oauth,",
                                   "option": {"Name": "config_token", "Help": 'Execute the following:\n\n\trclone authorize "kind"\n\nThen paste the result.',
                                              "Sensitive": True}})
    assert view["question"]["name"] == "config_token" and view["question"]["secret"] and view["authorize"] == 'rclone authorize "kind"'
    assert storages.question_view({"ok": True, "done": True})["done"] and "question" not in storages.question_view({"ok": True, "done": True})


def test_the_storage_doors_that_carry_a_secret_take_the_tls_listener_only_and_send_it_on_stdin(panel, monkeypatch):
    door = Door({"storage": ({"ok": True, "done": False, "state": "s1", "option": {"Name": "config_is_local", "Help": "?", "Type": "bool"}}, "")})
    monkeypatch.setattr(projsync, "host_call", door)
    body, status = projsync.sync_post({"action": "storage-create", "name": "box", "type": "sftp", "parameters": {"pass": PASS}}, secure=False)
    assert status == 409 and body["code"] == "tls" and door.calls == []
    body, status = projsync.sync_post({"action": "storage-create", "name": "box", "type": "sftp", "parameters": {"pass": PASS}}, secure=True)
    assert status == 200 and body["question"]["name"] == "config_is_local" and PASS not in json.dumps(body)
    words, payload = door.calls[-1]
    assert words == ["storage", "create"] and payload["parameters"]["pass"] == PASS and PASS not in " ".join(words)
    projsync.sync_post({"action": "storage-delete", "name": "box"})
    assert door.calls[-1][0] == ["storage", "delete", "box"]
    assert projsync.sync_post({"action": "storage-nope"})[0]["code"] == "bad_action"


# ---------------------------------------------------------------------------------------------------- an rclone unit, from the panel

def _status(storages_held, jobs=None):
    return {"status": ({"ok": True, "units": {}, "storages": storages_held, "jobs": jobs or {}}, ""),
            "sync": ({"ok": True, "timer": True, "problems": []}, "")}


def test_an_rclone_unit_is_one_rule_with_the_verb_never_the_kit_never_mega_bisync_only_on_a_capable_storage_and_one_canary(panel, monkeypatch):
    door = Door(_status({"plain": {"bisync_ok": False}, "drive": {"bisync_ok": True}}))
    monkeypatch.setattr(projsync, "host_call", door)
    unit = {"action": "rclone-set", "remote": "drive", "path": "work/shop", "mode": "pull", "every": "1h"}
    assert projsync.sync_post(dict(unit, unit="free-llm-studio"))[0]["code"] == "no_project"             # the rig's own repository: never listed
    assert projsync.sync_post(dict(unit, unit="kontrl"))[0]["code"] == "on_mega"                  # a MEGAcmd unit stays on MEGAcmd
    assert projsync.sync_post(dict(unit, unit="libs/@foundation"))[0]["code"] == "on_mega"        # inside a MEGAcmd container too
    assert projsync.sync_post(dict(unit, unit="shop", every="hourly"))[0]["code"] == "bad_rclone"
    assert projsync.sync_post(dict(unit, unit="shop", mode="bisync", remote="plain"))[0]["code"] == "no_bisync"
    body, status = projsync.sync_post(dict(unit, unit="shop", mode="bisync", secrets_sync=[".env", "rm -rf"]))
    assert status == 200 and door.calls[-1][0] == ["sync", "apply"]
    held = projsync.sync_registry()["units"]["shop"]
    assert held["kind"] == "rclone" and held["mode"] == "bisync" and held["secrets_sync"] == [".env"] and held["path"] == "work/shop"
    assert ps.rclone_problems("other", {"kind": "rclone", "remote": "drive", "path": "x", "mode": "bisync"}, "kit",
                              {"shop": held})[0].startswith("bisync runs on shop")
    page = projsync.sync_page()
    row = next(u for u in page["units"] if u["key"] == "shop")
    assert row["mode"] == "bisync" and row["remote"] == "drive" and page["bisync_canary"] == 1 and ".env" in page["secret_shapes"]
    assert projsync.sync_post({"action": "job-dry", "unit": "shop"}) and door.calls[-1][0] == ["job", "start", "shop", "dry"]
    projsync.sync_post({"action": "conflict-keep-far", "unit": "shop"})
    assert door.calls[-1][0] == ["conflict", "shop", "keep-far"]
    assert projsync.sync_post({"action": "job-run", "unit": "kontrl"})[0]["code"] == "bad_unit"


def test_a_conflict_is_one_owner_card_per_unit_and_the_inbox_asks_the_app_host_only_when_a_unit_bisyncs(panel, monkeypatch):
    door = Door(_status({"drive": {"bisync_ok": True}}, {"shop": {"conflicts": ["a.txt.conflict1", "b/c.conflict2.md"], "finished": time.time()}}))
    monkeypatch.setattr(projsync, "host_call", door)
    assert projsync.sync_inbox_cards() == [] and door.calls == []
    projsync.sync_post({"action": "rclone-set", "unit": "shop", "remote": "drive", "path": "shop", "mode": "bisync"})
    projsync._CACHE.clear()
    cards = projsync.sync_inbox_cards()
    assert len(cards) == 1 and cards[0]["kind"] == "sync_conflict" and cards[0]["group"] == "decide"
    assert [a["key"] for a in cards[0]["actions"]] == ["keep_server", "keep_far", "keep_both"]
    assert cards[0]["reason"]["vars"]["count"] == 2 and cards[0]["href"] == "/sync#unit-shop"
    answer = inbox.inbox_answer({}, extra=cards)
    assert answer["count"] == 1 and answer["cards"][0]["id"] == "sync:shop"


def test_a_project_from_a_storage_is_previewed_against_the_disk_then_made_with_a_pull_unit(panel, monkeypatch):
    calls = []

    class Host:
        @staticmethod
        def host_call(words, payload=None, **_kw):
            calls.append((list(words), payload))
            if payload and payload["spec"].startswith("big:"):
                return {"ok": False, "bytes": 10 ** 13, "problems": ["big:x holds a lot"]}, ""
            return {"ok": True, "bytes": 5 * 2 ** 20, "count": 12, "free": 2 ** 34, "reserve": 10 * 2 ** 30, "problems": []}, ""

        @staticmethod
        def record_storage_project(name, remote, path):
            calls.append(("record", name, remote, path))
            return {"ok": True, "problems": []}, ""

    data = {"name": "from-drive", "remote": "drive", "path": "work/app"}
    assert projectnew.new_project(dict(data, action="copy-preview", path="../etc"), host=Host)[0]["code"] == "no_storage"
    assert projectnew.new_project(dict(data, action="copy-preview", remote="big"), host=Host)[0]["code"] == "too_big"
    body, status = projectnew.new_project(dict(data, action="copy-preview"), host=Host)
    assert status == 200 and body["plan"]["spec"] == "drive:work/app" and calls[-1] == (["preflight"], {"spec": "drive:work/app"})
    assert projectnew.new_project(dict(data, action="copy", confirm="stale"), host=Host)[0]["code"] == "stale"
    body, status = projectnew.new_project(dict(data, action="copy", confirm=body["plan"]["digest"]), host=Host)
    assert status == 200 and calls[-1] == ("record", "from-drive", "drive", "work/app") and os.path.isdir(os.path.join(panel[0], "from-drive"))


def test_record_storage_project_writes_a_manual_pull_unit_and_starts_the_first_pull(panel, monkeypatch):
    door = Door()
    monkeypatch.setattr(projsync, "host_call", door)
    got, _code = projsync.record_storage_project("fresh", "drive", "work/fresh")
    assert got["ok"] and [c[0][:2] for c in door.calls[:2]] == [["sync", "apply"], ["job", "start"]] and door.calls[1][0] == ["job", "start", "fresh", "run"]
    unit = projsync.sync_registry()["units"]["fresh"]
    assert (unit["kind"], unit["mode"], unit["every"], unit["remote"], unit["path"]) == ("rclone", "pull", "manual", "drive", "work/fresh")


# ---------------------------------------------------------------------------------------------------- the registry's shared rules

def test_an_rclone_units_filter_keeps_secrets_and_git_out_and_lets_bisyncs_control_files_through(tmp_path):
    (tmp_path / "app").mkdir()
    unit = {"kind": "rclone", "inherit": False, "ignore_add": ["node_modules/"], "secrets_sync": ["*.pem"]}
    lines = ps.render_rclone(ps.effective("app", unit, str(tmp_path))).splitlines()
    assert "- .env" in lines and "- *.key" in lines and "- *.pem" not in lines and "- .git/**" in lines
    assert not [l for l in lines if "RCLONE_TEST" in l or "conflict" in l]                       # bisync's access check and conflicts travel
    megaunit = dict(unit, kind="megacmd")
    assert "- .env" not in ps.render_rclone(ps.effective("app", megaunit, str(tmp_path))).splitlines()


def test_the_lease_is_taken_once_broken_only_when_expired_and_dropped_only_by_its_run(tmp_path):
    root = str(tmp_path)
    assert ps.lease_take(root, "libs/x", "rig-projsync", "run1", 10, now=1000) == ""
    held = ps.lease_take(root, "libs/x", "merge", "w1", 10, now=1100)
    assert held.startswith("rig-projsync run1 until")
    ps.lease_drop(root, "libs/x", "w1")
    assert ps.lease_read(root, "libs/x")["run"] == "run1"                                       # not the holder: nothing dropped
    assert ps.lease_take(root, "libs/x", "merge", "w1", 10, now=1000 + 11 * 60) == ""            # expired: broken once
    ps.lease_drop(root, "libs/x", "w1")
    assert ps.lease_read(root, "libs/x") == {} and os.path.isdir(os.path.join(root, ps.LEASES))


# ---------------------------------------------------------------------------------------------------- the app host: storages

class Rc:
    """A stand-in for one rcd session: answers by method, records each request."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, method, params=None):
        self.calls.append((method, params))
        got = self.answers.get(method, {})
        return got(params) if callable(got) else got

    def session(self):
        rc = self

        class Session:
            def __enter__(self):
                return rc

            def __exit__(self, *_a):
                return False
        return Session


def test_a_storage_is_made_through_rclones_state_machine_obscured_and_recorded_without_a_value(hostlib):
    store = hostlib["projstore"]
    rc = Rc({"config/listremotes": {"remotes": ["old"]},
             "config/create": {"State": "s1", "Option": {"Name": "pass", "IsPassword": True, "DefaultStr": PASS, "Value": PASS, "Help": "?"}},
             "config/update": {"State": "", "Error": ""}, "config/get": {"type": "kind", "pass": PASS}})
    answer = store.storage("create", "", {"name": "box", "type": "kind", "parameters": {"host": "h", "pass": PASS, "bad key": "x"}}, session=rc.session())
    assert answer["state"] == "s1" and PASS not in json.dumps(answer) and answer["option"]["Name"] == "pass"
    method, params = rc.calls[-1]
    assert method == "config/create" and params["opt"] == {"nonInteractive": True, "obscure": True} and "bad key" not in params["parameters"]
    assert store.storage("create", "", {"name": "old", "type": "kind"}, session=rc.session())["ok"] is False
    done = store.storage("answer", "", {"name": "box", "state": "s1", "result": "x"}, session=rc.session())
    assert done["done"] and rc.calls[-1][1]["opt"]["continue"] is True and rc.calls[-1][1]["opt"]["state"] == "s1"
    listed = store.storage("list", "", {}, session=rc.session())["storages"]
    assert listed == [{"name": "old", "type": "kind"}] and PASS not in json.dumps(listed)
    assert PASS not in json.dumps(store.records())
    assert store.storage("delete", "box", {}, used_by=["shop"], session=rc.session())["ok"] is False
    assert store.storage("delete", "../x", {}, session=rc.session())["ok"] is False
    with pytest.raises(store.RcError):
        store.rc_post("/nowhere", "config/dump", {})                                            # off the method list: never asked


@pytest.mark.parametrize("far, ok", [({"Precision": 1000000, "Hashes": []}, True), ({"Precision": 10 ** 18, "Hashes": ["md5"]}, True),
                                     ({"Precision": 10 ** 18, "Hashes": ["quickxor"]}, False), ({"Hashes": None}, False)])
def test_bisync_is_offered_from_the_storages_fsinfo_only(hostlib, far, ok):
    assert hostlib["projstore"].bisync_capable(far, {"Hashes": ["md5", "sha1"], "Precision": 1})[2] is ok


def test_oauth_runs_the_command_its_question_names_and_the_token_goes_into_rclone_unseen(hostlib, tmp_path, monkeypatch):
    store = hostlib["projstore"]
    monkeypatch.setattr(store, "RUN", str(tmp_path / "run"))
    assert store.authorize_args('then:\n\trclone authorize "kind" "eyJhIjoxfQ=="\n') == ["kind", "eyJhIjoxfQ=="]
    assert store.authorize_args('rclone authorize "kind; rm -rf /"') is None and store.authorize_args("nothing") is None
    ran = []

    def runner(argv, **_kw):
        ran.append(argv)
        if argv[0] == "systemd-run":
            with open(store._oauth_files()[1], "w") as fh:
                fh.write("NOTICE: Please go to the following link: http://127.0.0.1:53682/auth?state=abc123\n")
        return 0, "", ""

    got = store.oauth_start({"help": 'rclone authorize "kind"'}, runner=runner, get=lambda path: (302, "https://sign.in/x?state=abc123"), wait=1)
    assert got == {"ok": True, "url": "https://sign.in/x?state=abc123", "problems": []}
    unit = next(a for a in ran if a[0] == "systemd-run")
    assert "--property=RuntimeMaxSec=600" in unit and unit[unit.index("authorize") + 1] == "kind" and "--auth-no-open-browser" in unit
    rc = Rc({"config/update": {"State": "", "Error": ""}})

    def relayed(path):
        with open(store._oauth_files()[0], "w") as fh:
            fh.write("Paste the following into your remote machine --->\n" + '{"access_token":"' + PASS + '"}' + "\n<---End paste\n")
        return 200, ""

    assert store.oauth_relay(rc, {"name": "box", "state": "s", "url": "https://evil.example/?code=1"}, runner=runner, get=relayed)["ok"] is False
    done = store.oauth_relay(rc, {"name": "box", "state": "s", "url": "http://127.0.0.1:53682/?state=abc123&code=4/xyz"}, runner=runner, get=relayed, wait=1)
    assert done["done"] and PASS in rc.calls[-1][1]["opt"]["result"] and PASS not in json.dumps(done)
    assert not os.path.exists(store._oauth_files()[0])                                          # the token's file is gone at once


# ---------------------------------------------------------------------------------------------------- the app host: jobs

UNITS = {"shop": {"kind": "rclone", "remote": "drive", "path": "work/shop", "mode": "bisync", "every": "15m", "max_delete_pct": 7, "inherit": False,
                  "ignore_add": ["node_modules/"], "ignore_remove": []},
         "pulled": {"kind": "rclone", "remote": "drive", "path": "pulled", "mode": "pull", "every": "daily 03:30", "inherit": False,
                    "ignore_add": [], "ignore_remove": []},
         "kept": {"kind": "rclone", "remote": "drive", "path": "a/kept", "mode": "backup", "every": "manual", "inherit": False,
                  "ignore_add": [], "ignore_remove": []}}


@pytest.fixture
def jobs(hostlib, tmp_path, monkeypatch):
    mod, store = hostlib["projjobs"], hostlib["projstore"]
    root = tmp_path / "projects"
    for key in UNITS:
        (root / key).mkdir(parents=True)
    copy = tmp_path / "copy.json"
    copy.write_text(json.dumps({"sync_units": UNITS, "sync_projects": {}, "sync_ignore": [], "listed": list(UNITS), "zone": "UTC"}))
    monkeypatch.setattr(hostlib["projectsource"], "COPY", str(copy))
    monkeypatch.setenv("APP_HOST_PROJECTS_ROOT", str(root))
    monkeypatch.delenv("RIG_SYNC_DATA", raising=False)
    monkeypatch.setattr(hostlib["projectsource"], "STORE", str(tmp_path / "no-store.json"))
    monkeypatch.setattr(mod, "WORK", str(tmp_path / "work"))
    monkeypatch.setattr(mod, "NOTIFY", str(tmp_path / "rig-notify"))
    monkeypatch.setattr(store, "CONF_DIR", str(tmp_path / "rclone"))
    monkeypatch.setattr(store, "CACHE", str(tmp_path / "rclone-cache"))
    (tmp_path / "rig-notify").write_text("")
    hostlib["projlib"].write_state(store.STATE, {"drive": {"bisync_ok": True, "modtime": True}})
    return mod, root


def test_every_run_names_its_config_cache_and_workdir_and_bisync_carries_its_safety_flags(jobs):
    mod, root = jobs
    storage = {"modtime": True}
    bisync = mod.plan("shop", UNITS["shop"], "run", str(root), storage, "2026-10-25", "/l.jsonl")[0]
    for flag in ("--config", "--cache-dir", "--workdir", "--check-access", "--resilient", "--recover", "--filters-file", "--max-lock"):
        assert flag in bisync, flag
    value = lambda argv, flag: argv[argv.index(flag) + 1]                                       # noqa: E731
    assert value(bisync, "--max-delete") == "7" and value(bisync, "--conflict-resolve") == "path1" and value(bisync, "--conflict-loser") == "num"
    assert value(bisync, "--compare") == "size,modtime" and value(bisync, "--password-command") == "systemd-creds cat rclone-config"
    assert value(bisync, "--backup-dir1") == "%s/.rig-sync-backup/shop/2026-10-25" % root                    # beside the unit, never in it
    assert value(bisync, "--backup-dir2") == "drive:work/.rig-sync-backup/shop/2026-10-25"
    assert mod.plan("shop", UNITS["shop"], "run", str(root), {"shared_hashes": ["md5"]}, "d", "/l")[0][bisync.index("--compare") + 1] == "size,checksum"
    resync = mod.plan("shop", UNITS["shop"], "resync", str(root), storage, "d", "/l")
    assert resync[0][1:3] == ["touch", "drive:work/shop/RCLONE_TEST"] and "--resync" in resync[1] and value(resync[1], "--resync-mode") == "newer"
    dry = mod.plan("shop", UNITS["shop"], "resync-dry", str(root), storage, "d", "/l")
    assert len(dry) == 1 and "--dry-run" in dry[0] and "--check-access" not in dry[0]               # no RCLONE_TEST yet: no access check
    pull = mod.plan("pulled", UNITS["pulled"], "run", str(root), {}, "d", "/l")[0]
    assert pull[1:5] == ["copy", "--update", "drive:pulled", "%s/pulled" % root] and "--filter-from" in pull
    backup = mod.plan("kept", UNITS["kept"], "dry", str(root), {}, "d", "/l")[0]
    assert backup[1:4] == ["sync", "%s/kept" % root, "drive:a/kept"] and value(backup, "--backup-dir") == "drive:a/kept/.versions/d" and "--dry-run" in backup
    assert mod.filters_text("kept", UNITS["kept"], str(root)).startswith("- /.versions/**\n")
    assert mod.far_keep({"remote": "r", "path": "top"}) == "r:.rig-sync-backup/top"
    assert mod.far_keep({"remote": "r", "path": "/srv/a/top/"}) == "r:/srv/a/.rig-sync-backup/top"            # a disk's absolute path stays one
    assert ps.far_spec({"remote": "r", "path": "/srv/a/top/"}) == "r:/srv/a/top"


def test_a_job_starts_as_a_sandboxed_transient_unit_with_its_password_handed_in_by_systemd(jobs):
    mod, root = jobs
    system = System()
    answer = mod.start("shop", "run", runner=system)
    argv = next(a for a, _ in system.ran if a[0] == "systemd-run")
    assert answer["ok"] and argv[argv.index("job") + 1:] == ["exec", "shop", "run"]
    props = [a[len("--property="):] for a in argv if a.startswith("--property=")]
    assert "ProtectSystem=strict" in props and "MemoryMax=1G" in props
    assert any(p.startswith("LoadCredentialEncrypted=rclone-config:") for p in props)
    assert any(p.startswith("InaccessiblePaths=") and "/etc/credstore.encrypted" in p and "/root" in p for p in props)
    writable = next(p for p in props if p.startswith("ReadWritePaths="))
    assert "%s/shop" % root in writable and mod.record("shop")["state"] == "queued"
    assert mod.start("kontrl", "run", runner=system)["ok"] is False and mod.start("pulled", "resync", runner=system)["ok"] is False


def _log(path, lines):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        for row in lines:
            fh.write(json.dumps(row) + "\n")


def test_a_run_records_its_stats_opens_new_dirs_finds_conflicts_and_keeps_bisyncs_files_out_of_git(jobs):
    mod, root = jobs
    (root / "shop" / ".git" / "info").mkdir(parents=True)
    (root / "shop" / "new").mkdir(mode=0o755)
    (root / "shop" / "notes.md.conflict1").write_text("far side")

    def runner(argv, timeout=0, **_kw):
        if "bisync" in argv:
            _log(argv[argv.index("--log-file") + 1], [{"level": "notice", "stats": {"bytes": 2048, "transfers": 3, "deletes": 1, "errors": 0}}])
        return 0, "", ""

    held = mod.execute("shop", "run", runner=runner, now=1000.0)
    assert held["state"] == "ok" and held["stats"]["transfers"] == 3 and held["conflicts"] == ["notes.md.conflict1"] and held["last_ok"] == 1000
    assert os.stat(root / "shop" / "new").st_mode & 0o007 == 0o007 and held["fails_in_row"] == 0
    assert "RCLONE_TEST" in (root / "shop" / ".git" / "info" / "exclude").read_text()
    assert ps.lease_read(str(root), "shop") == {}                                               # the lease went with the run
    dry = mod.execute("shop", "dry", runner=runner, now=2000.0)
    assert dry["state"] == "ok" and dry["dry_result"]["op"] == "dry" and dry["started"] == 1000 and dry["last_ok"] == 1000


def test_max_delete_aborts_a_resync_is_asked_for_and_a_writers_lease_hands_the_slot_back(jobs):
    mod, root = jobs

    def aborts(argv, timeout=0, **_kw):
        _log(argv[argv.index("--log-file") + 1], [{"level": "error", "msg": "too many deletes - aborting"}])
        return 1, "", ""

    assert mod.execute("shop", "run", runner=aborts, now=1.0)["state"] == "blocked"
    assert mod.verdict(7, "run", {"messages": []}) == "needs_resync" and mod.verdict(2, "run", {"messages": ["must run --resync to recover"]}) == "needs_resync"
    assert mod.verdict(1, "run", {"messages": ["timeout"]}) == "failed"
    assert ps.lease_take(str(root), "pulled", "merge", "w9", 10) == ""
    ran = []
    held = mod.execute("pulled", "run", runner=lambda argv, **_kw: ran.append(argv) or (0, "", ""), now=time.time(), sleep=lambda _s: None)
    assert held["state"] == "idle" and held["waited"].startswith("merge w9") and ran == []


def test_the_schedule_and_what_the_owner_is_told(jobs):
    mod, _root = jobs
    now = 1_761_400_000.0                                                                       # 2025-10-25 13:46 UTC
    assert mod.due(UNITS["shop"], {}, now) and not mod.due(UNITS["shop"], {"started": now - 600}, now)
    assert mod.due(UNITS["shop"], {"started": now - 900}, now) and not mod.due(UNITS["shop"], {"state": "blocked"}, now)
    assert mod.due(UNITS["pulled"], {"started": now - 86400}, now, "UTC") and not mod.due(UNITS["pulled"], {"started": now - 3600}, now, "UTC")
    assert not mod.due(UNITS["kept"], {}, now)
    assert mod.incident({"state": "failed", "fails_in_row": 2, "last_ok": now - 60}, now) == ""
    assert mod.incident({"state": "failed", "fails_in_row": 3}, now) == "failed3"
    assert mod.incident({"state": "failed", "fails_in_row": 1, "last_ok": now - 90000}, now) == "stale"
    assert mod.incident({"state": "ok", "conflicts": ["a.conflict1"]}, now).startswith("conflicts-")
    told = []

    def runner(argv, **_kw):
        if argv[-1].startswith("rig-projsync:") or "rig-notify" in " ".join(argv):
            told.append(argv)
        return (3 if argv[:2] == ["systemctl", "is-active"] else 0), "", ""

    mod.save("shop", {"state": "blocked", "error": "too many deletes", "started": now})
    lines = mod.tick(runner=runner, now=now)
    assert any(l.startswith("told  shop blocked") for l in lines) and len(told) == 1 and "--kind" in told[0]
    assert any(l.startswith("start pulled") for l in lines) and not any(l.startswith("start shop") for l in lines)
    told.clear()
    mod.tick(runner=runner, now=now + 60)
    assert told == []                                                                           # one notice per incident


def test_the_owners_answer_to_a_conflict_keeps_the_loser_in_the_backup_dir(jobs):
    mod, root = jobs
    for choice, expect in (("keep-server", "server"), ("keep-far", "far"), ("keep-both", "server")):
        (root / "shop" / "doc.md").write_text("server")
        (root / "shop" / "doc.md.conflict1").write_text("far")
        answer = mod.resolve("shop", choice, runner=lambda argv, **_kw: (3, "", ""), now=1_761_400_000.0)
        assert answer["ok"] and (root / "shop" / "doc.md").read_text() == expect and not (root / "shop" / "doc.md.conflict1").exists()
        if choice == "keep-both":
            assert [p.name for p in (root / "shop").iterdir() if p.name.startswith("doc.far-") and p.name.endswith(".md")]
    kept = [p for p in (root / ".rig-sync-backup" / "shop").rglob("*") if p.is_file()]
    assert sorted(p.read_text() for p in kept) == ["far", "server"]
    assert mod.resolve("shop", "rm", runner=lambda argv, **_kw: (3, "", ""))["ok"] is False


# ---------------------------------------------------------------------------------------------------- WebDAV

def test_webdav_is_a_stack_with_no_port_a_lan_only_https_route_and_a_hashed_password(hostlib, tmp_path):
    dav = hostlib["projwebdav"]
    text = dav.compose_text("/srv/files")
    assert "ports" not in text and "/srv/files:/data:rslave" in text and "@sha256:" in text and "external: true" in text
    system = System()
    problems = dav.apply(True, "projects", PASS, "/srv/files", "192.0.2.0/24", "192.0.2.47", runner=system)
    assert problems == [] and PASS not in open(dav.HTPASSWD).read() and open(dav.HTPASSWD).read().startswith("projects:$")
    assert oct(os.stat(dav.HTPASSWD).st_mode & 0o777) == "0o600"
    ran = [argv for argv, _ in system.ran]
    assert ["python3", dav.ROUTE, "secure", "files", "8080", "webdav", "192.0.2.0/24"] in ran
    assert not [a for a in ran if PASS in " ".join(a)]
    assert "avahi-publish-address -R files.local 192.0.2.47" in open(os.path.join(dav.UNITS, dav.MDNS_UNIT)).read()
    assert dav.set_password("projects", PASS, runner=system) is False                          # the same password: nothing rewritten
    assert dav.set_password("projects", PASS + "x", runner=system) is True
    dav.apply(False, "projects", "", "/srv/files", "", "", runner=system)
    assert not os.path.exists(dav.HTPASSWD) and ["python3", dav.ROUTE, "remove", "files"] in [a for a, _ in system.ran]


def test_the_route_writer_makes_an_https_only_lan_only_route_and_takes_it_back(tmp_path, monkeypatch):
    pytest.importorskip("yaml")
    path = os.path.join(APP, "sk-traefik-route.py")
    monkeypatch.syspath_prepend(conftest.host_lib(tmp_path))                                    # its rigconf, when the test host has none
    route =conftest._load_module_from_path(path, "sk_traefik_route_v2", {})
    conf = tmp_path / "dynamic.yml"
    conf.write_text("http:\n  routers: {}\n  services: {}\n")
    monkeypatch.setattr(route, "CONF", str(conf))
    assert route.secure("files", "8080", "webdav", "192.0.2.0/24") == 0
    import yaml
    data = yaml.safe_load(conf.read_text())["http"]
    router = data["routers"]["files_lan_tls"]
    assert router["entryPoints"] == ["websecure"] and router["middlewares"] == ["files-lan"] and "tls" in router
    assert data["middlewares"]["files-lan"] == {"ipAllowList": {"sourceRange": ["192.0.2.0/24"]}}
    assert data["services"]["files"]["loadBalancer"]["servers"] == [{"url": "http://files-webdav-1:8080"}]
    monkeypatch.setattr("sys.argv", ["sk-traefik-route.py", "remove", "files"])
    assert route.main() == 0
    data = yaml.safe_load(conf.read_text())["http"]
    assert "files_lan_tls" not in data["routers"] and "files-lan" not in data.get("middlewares", {}) and "files" not in data["services"]


# ---------------------------------------------------------------------------------------------------- what installs it, and 8.6

def test_rig_ship_lays_the_v2_files_and_re_applies_access_for_webdav():
    rs = conftest._load_module_from_path(os.path.join(conftest.REPO_ROOT, "rig", "rig-ship"), "rig_ship_sync_v2", {})
    for name, live in (("projstore.py", "/usr/local/lib/projstore.py"), ("projjobs.py", "/usr/local/lib/projjobs.py"),
                       ("projwebdav.py", "/usr/local/lib/projwebdav.py"), ("rig-projsync.service", "/etc/systemd/system/rig-projsync.service"),
                       ("rig-projsync.timer", "/etc/systemd/system/rig-projsync.timer")):
        res = rs.resolve("devtools-stacks/app-host-scripts/" + name)
        assert res.kind == "files" and [(t.host, t.live) for t in res.targets] == [("105", live)], name
    assert ("105", "rig-projects-access", "/usr/local/bin/rig-projects access apply --if-enabled") in rs.post_runs(
        [("105", "/usr/local/lib/projwebdav.py", False)])
    res = rs.resolve("devtools-stacks/review-panel/pages/storages.html")
    assert [(t.host, t.live) for t in res.targets] == [("109", "/usr/local/share/review-panel/pages/storages.html")]


def _repoint():
    return conftest._load_module_from_path(os.path.join(conftest.REPO_ROOT, "rig", "rig-mega-repoint"), "rig_mega_repoint", {})


def test_the_repoint_takes_the_old_spelling_pairs_smallest_first_and_never_names_a_sync_in_a_listing():
    tool = _repoint()
    rows = [{"id": "a", "local": "/opt/data/cloud/mega/Domains/kontrl", "remote": "/Domains/kontrl", "files": "900", "run": "Running", "status": "Synced"},
            {"id": "b", "local": "/opt/data/cloud/mega/Domains/auctia", "remote": "/Domains/auctia", "files": "12", "run": "Running", "status": "Synced"},
            {"id": "c", "local": "/opt/data/projects/new", "remote": "/Domains/new", "files": "1", "run": "Running", "status": "Synced"}]
    todo = tool.moves(rows, "/opt/data/projects", ["/opt/data/cloud/mega/Domains", "/mnt/mega"])
    assert [(r["remote"], new) for r, new in todo] == [("/Domains/auctia", "/opt/data/projects/auctia"), ("/Domains/kontrl", "/opt/data/projects/kontrl")]
    steps = tool.pair_steps(*todo[0])
    assert [s["pair"] for s in steps] == ["/Domains/auctia"] * 3 and all(s["undo"] for s in steps)
    script = " ".join(s["do"][1][2] for s in steps)
    assert "mega-sync -d" in script and "mega-sync /opt/data/projects/auctia /Domains/auctia" in script
    assert tool.PAIRS[0] == "mega-sync" and all(a.startswith("--") for a in tool.PAIRS[1:])     # the whole list: no sync named in it
    assert not re.search(r"--output-cols\S*\s+\"?\$I", script)                                   # a listing never names a sync


def test_the_repoint_runs_no_mega_command_unless_megacmds_own_server_is_active():
    tool = _repoint()
    lay = tool.layout()
    host = lay.Host("", {"systemctl is-active mega-cmd.service": [3, "inactive"], "systemctl show -p MainPID --value mega-cmd.service": [0, "0"],
                         "pgrep -x mega-cmd-server": [1, ""]})
    guard, rows, todo, stops = tool.facts(host)
    assert guard == "stopped" and rows is None and todo == [] and "no mega-* command runs" in stops[0]
    assert not [argv for argv in host.ran if argv[0].startswith("mega-")]
