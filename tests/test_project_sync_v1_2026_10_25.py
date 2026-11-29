"""Project sources and sync, v1 (design 2026-10-25, owner's answers 12): the panel's door to the app host, the sync page's rules, the new-project
sources (upload, from git), the .megaignore last-written rule (M8) and the one-unit rollout, SFTP access and the projects' backup.

The panel half runs in process on a scratch settings store and a fake ssh runner; the app host half runs `rig-projects` as a subprocess on a
fixture tree with a fake `mega-sync`, and its two modules in process with a fake command runner: nothing touches a host, nothing calls ssh.
"""
import importlib
import json
import os
import subprocess
import sys
import tomllib

import pytest

import conftest
import rigcore.common.projectsource as ps
import rigcore.common.settings as settings
import rigcore.panel.projectnew as projectnew
import rigcore.panel.projsync as projsync
from rigcore import _legacy_panel

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "rig-projects")
TOKEN = "ghp_" + "FAKEFAKEFAKEFAKEFAKEFAKEFAKEFAKE"            # made up; built from pieces so no scanner reads it as a leak
KNOWN = ["components/pie-js", "free-llm-studio", "kontrl", "libs/@foundation", "shop"]


# ---------------------------------------------------------------------------------------------------- the panel half

@pytest.fixture
def panel(tmp_path, monkeypatch):
    root = tmp_path / "projects"
    for rel in KNOWN:
        (root / rel).mkdir(parents=True)
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setattr(_legacy_panel, "_BOUND", {"STATE_DIR": str(state), "APP_HOST": "192.0.2.5", "PROJECTS_ROOT": str(root),
                                                  "known_projects": lambda: list(KNOWN), "_CACHE": {}})
    monkeypatch.setattr(ps, "STORE", settings.STORE)
    monkeypatch.setattr(ps, "COPY", str(tmp_path / "no-copy.json"))
    monkeypatch.setattr(projsync, "_CACHE", {})
    return root, state


class Door:
    """A stand-in for `projsync.host_call`: records each call, answers ok (or what `answers` says for a verb)."""

    def __init__(self, answers=None):
        self.calls, self.answers = [], answers or {}

    def __call__(self, words, payload=None, timeout=0, reg=None, lines=None, runner=None):
        self.calls.append((list(words), payload))
        return self.answers.get(words[0], ({"ok": True, "problems": []}, ""))


def test_the_listed_projects_leave_out_the_rig_repository_and_its_rig_owned_units(panel):
    listed = projsync.listed_projects()
    assert "free-llm-studio" not in listed and "kontrl" in listed and "libs/@foundation" in listed and "shop" in listed
    assert not [p for p in listed if p.startswith(".")]
    members = projsync.host_members()
    assert set(members) == {"sync_units", "sync_projects", "sync_ignore", "listed", "zone", "base_pins"} and members["listed"] == listed
    assert members["base_pins"] == {}                              # this store holds no pins: the member travels empty, not absent


def test_the_door_carries_the_members_and_a_secret_on_stdin_never_in_an_argument(panel):
    _root, state = panel
    assert projsync.host_call(["status"]) == (None, "no_key")                      # no key yet: nothing is called
    (state / projsync.KEY_NAME).write_text("key\n")
    seen = {}

    def runner(argv, input=None, **_kw):
        seen.update(argv=argv, input=input)
        return subprocess.CompletedProcess(argv, 0, stdout='noise\n{"ok": true, "problems": []}\n', stderr="")

    got, why = projsync.host_call(["secret-set", "git-github.com-bob"], payload={"secret": TOKEN}, runner=runner)
    assert got == {"ok": True, "problems": []} and why == ""
    assert TOKEN not in " ".join(seen["argv"]) and seen["argv"][-1] == "secret-set git-github.com-bob" and "root@192.0.2.5" in seen["argv"]
    assert "BatchMode=yes" in seen["argv"] and "-i" in seen["argv"]
    body = json.loads(seen["input"])
    assert body["secret"] == TOKEN and "kontrl" in body["sync_units"] and "free-llm-studio" not in body["listed"]


def test_a_unit_change_refuses_a_rig_unit_and_a_bad_line_and_the_env_switch_is_one_line(panel):
    body, status = projsync.sync_post({"action": "unit-save", "unit": "free-llm-studio", "ignore_add": ["x/"]})
    assert status == 409 and body["code"] == "rig_owned"
    body, status = projsync.sync_post({"action": "unit-save", "unit": "kontrl", "ignore_add": "a/**/b\n"})
    assert status == 400 and body["code"] == "bad_lines"
    assert ps.env_carried(projsync.sync_registry()["units"]["kontrl"]) is False                  # today's exclusion, kept (owner Q4)
    body, status = projsync.sync_post({"action": "unit-save", "unit": "kontrl", "env": True})
    assert status == 200 and body["unit"]["env"] is True
    unit = projsync.sync_registry()["units"]["kontrl"]
    assert ".env" not in unit["ignore_add"] and ps.env_carried(unit)
    projsync.sync_post({"action": "unit-save", "unit": "kontrl", "env": False})
    assert projsync.sync_registry()["units"]["kontrl"]["ignore_add"].count(".env") == 1


def test_moving_a_unit_onto_the_global_list_keeps_what_it_excludes(panel, tmp_path):
    root, _state = panel
    unit = projsync.sync_registry()["units"]["kontrl"]
    before = set(ps.effective("kontrl", unit, str(root), with_hard=False))
    moved = ps.on_global(unit, True)
    assert moved["inherit"] is True and set(ps.effective("kontrl", moved, str(root), with_hard=False)) == before
    back = ps.on_global(moved, False)
    assert back["inherit"] is False and set(ps.effective("kontrl", back, str(root), with_hard=False)) == before


def test_the_global_list_refuses_a_re_include_and_reset_gives_the_default_back(panel):
    body, status = projsync.sync_post({"action": "global-save", "lines": "x/\n!x/keep\n"})
    assert status == 400 and body["code"] == "bad_lines"
    assert projsync.sync_post({"action": "global-save", "lines": "node_modules/\n*.log\n"})[1] == 200
    assert ps.global_lines() == ["node_modules/", "*.log"]
    page = projsync.sync_page()
    assert page["ignore"]["custom"] and "node_modules/" in page["ignore"]["lines"] and page["host_error"]
    assert projsync.sync_post({"action": "global-reset"})[1] == 200 and ps.global_lines() == ps.default_lines()


def test_the_sftp_password_is_shown_without_a_panel_password_but_only_over_https(panel, monkeypatch):
    door = Door({"access": ({"ok": True, "password": "pw-from-host", "problems": []}, "")})
    monkeypatch.setattr(projsync, "host_call", door)
    assert projsync.sync_post({"action": "access-show"}, secure=False)[0]["code"] == "tls" and door.calls == []
    body, status = projsync.sync_post({"action": "access-show"}, secure=True)
    assert status == 200 and body["password"] == "pw-from-host" and door.calls == [(["access", "show"], None)]
    assert projsync.sync_post({"action": "backup-set", "storage": "type = s3"}, secure=False)[0]["code"] == "tls"
    projsync.sync_post({"action": "backup-set", "storage": "type = s3\nsecret_access_key = zzz", "path": "rig"}, secure=True)
    words, payload = door.calls[-1]
    assert words == ["backup", "set"] and payload["secret"] == "type = s3\nsecret_access_key = zzz" and payload["path"] == "rig" and payload["zone"]


def test_a_new_pair_is_checked_recorded_then_made_by_the_app_host(panel, monkeypatch):
    door = Door()
    monkeypatch.setattr(projsync, "host_call", door)
    assert projsync.sync_post({"action": "pair-add", "unit": "nope", "far": "/Domains/x"})[0]["code"] == "no_project"
    assert projsync.sync_post({"action": "pair-add", "unit": "libs/@foundation", "far": "/Domains/x"})[0]["code"] == "exists"
    assert projsync.sync_post({"action": "pair-add", "unit": "shop", "far": "Domains/shop"})[0]["code"] == "bad_far"
    body, status = projsync.sync_post({"action": "pair-add", "unit": "shop", "far": "/Develop/Shop App"})
    assert status == 200 and door.calls[-1][0] == ["ensure", "--apply", "shop"]
    unit = projsync.sync_registry()["units"]["shop"]
    assert unit["kind"] == "megacmd" and unit["path"] == "/Develop/Shop App" and unit["inherit"] is True
    assert projsync.sync_post({"action": "pair-pause", "unit": "free-llm-studio"})[0]["code"] == "bad_unit"
    projsync.sync_post({"action": "pair-pause", "unit": "shop"})
    assert door.calls[-1][0] == ["megacmd", "pause", "shop"]


@pytest.mark.parametrize("url, ok", [
    ("https://github.com/owner/repo.git", True), ("git@github.com:owner/repo.git", True), ("ssh://git@host.lan:2222/o/r.git", True),
    ("https://user:pw@github.com/o/r.git", False), ("https://tok@github.com/o/r", False), ("-oProxyCommand=x", False),
    ("https://h.lan/a b", False), ("file:///etc/passwd", False), ("https://h.lan/a/../../b", False), ("ssh://u:pw@h/x", False)])
def test_what_a_clone_may_be_made_from(url, ok):
    assert ps.git_url_ok(url) is ok


def test_a_clone_sends_the_token_once_to_the_store_and_records_only_its_name(panel, monkeypatch):
    calls = []

    class Host:
        @staticmethod
        def host_call(words, payload=None, **_kw):
            calls.append(("call", list(words), payload))
            return {"ok": True, "problems": []}, ""

        @staticmethod
        def record_project(name, source, mirror=""):
            calls.append(("record", name, source, mirror))
            return {"ok": True, "lines": ["did   clone shop"]}, ""

        @staticmethod
        def drop_project(name):
            calls.append(("drop", name))

    data = {"name": "shop-api", "url": "https://github.com/owner/shop.git", "branch": "main", "user": "bob"}
    body, status = projectnew.new_project(dict(data, action="clone-preview", url="https://bob:pw@github.com/x"), host=Host)
    assert status == 400 and body["code"] == "bad_source"
    body, status = projectnew.new_project(dict(data, action="clone-preview"), host=Host)
    assert status == 200 and body["plan"]["mirror"] == "shop-api" and TOKEN not in json.dumps(body)
    digest = body["plan"]["digest"]
    body, status = projectnew.new_project(dict(data, action="clone", confirm=digest, token=TOKEN), secure=False, host=Host)
    assert status == 409 and body["code"] == "tls" and calls == []
    body, status = projectnew.new_project(dict(data, action="clone", confirm=digest, token=TOKEN), secure=True, host=Host)
    assert status == 200 and body["ok"] and TOKEN not in json.dumps(body)
    assert calls[0] == ("call", ["secret-set", "git-github.com-bob"], {"secret": TOKEN})
    assert calls[1] == ("record", "shop-api", {"kind": "git", "url": data["url"], "branch": "main", "cred": "git-github.com-bob"}, "shop-api")
    Host.record_project = staticmethod(lambda name, source, mirror="": ({"ok": False, "problems": ["git clone: denied"]}, ""))
    body, status = projectnew.new_project(dict(data, action="clone", confirm=digest), secure=True, host=Host)
    assert status == 502 and body["code"] == "host" and "denied" in body["error"] and calls[-1] == ("drop", "shop-api")


# ---------------------------------------------------------------------------------------------------- the app host half: rig-projects

FAKE_MEGA_SYNC = """#!/bin/sh
# MEGAcmd's stand-in: the list carries the columns' header; `mega-sync L R` adds a pair (Running, Syncing until the test says Synced)
if [ "$#" -eq 2 ] && [ "${1#-}" = "$1" ]; then echo "id$(wc -l < "$PAIRS" 2>/dev/null || echo 0)|$1|$2|Running|Syncing|NO" >> "$PAIRS"; exit 0; fi
echo "ID|LOCALPATH|REMOTEPATH|RUN_STATE|STATUS|ERROR"; cat "$PAIRS" 2>/dev/null; exit 0
"""


def _app_host(tmp_path, units, projects=None):
    root, data = tmp_path / "projects", tmp_path / "data"
    for d in (root / "app" / "src", root / "web", data):
        d.mkdir(parents=True, exist_ok=True)
    import shutil
    shutil.copy(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "sync", "ignore.default"), str(data / "ignore.default"))
    (data / "units.json").write_text(json.dumps({"schema": 1, "units": units, "projects": projects or {}}))
    fake = tmp_path / "mega-sync"
    fake.write_text(FAKE_MEGA_SYNC)
    fake.chmod(0o755)
    env = dict(os.environ, SLOTENV_LIB=conftest.host_lib(tmp_path), RIG_SYNC_DATA=str(data), APP_HOST_PROJECTS_ROOT=str(root), RIG_MEGA_SYNC=str(fake),
               PAIRS=str(tmp_path / "pairs"), RIG_PROJECTS_STATE=str(tmp_path / "state"), RIG_CREDSTORE=str(tmp_path / "cred"),
               MIRROR_SYNC_CONF=str(tmp_path / "mirror-sync.conf"), MIRROR_SYNC_DROPIN=str(tmp_path / "mirror-sync.d" / "panel.conf"),
               MIRROR_SYNC_MIRRORS=str(tmp_path / "git"), RIG_SYNC_COPY=str(tmp_path / "copy.json"),
               RIG_PROJECTS_AUTHORIZED=str(tmp_path / "ssh" / "authorized_keys"), SHARED_ROOTS=str(root))
    return root, data, env


def _verb(env, *args, stdin="", command=None):
    run_env = dict(env, **({"SSH_ORIGINAL_COMMAND": command} if command is not None else {}))
    done = subprocess.run([sys.executable, SCRIPT] + list(args), env=run_env, input=stdin, capture_output=True, text=True, timeout=120)
    lines = [l for l in done.stdout.splitlines() if l.strip()]
    try:
        return json.loads(done.stdout) if args[0] != "serve" else json.loads(lines[-1])
    except (ValueError, IndexError):
        raise AssertionError("no JSON from %s: %s %s" % (args, done.stdout[-400:], done.stderr[-400:]))


UNIT = {"kind": "megacmd", "path": "/Develop/app", "mode": "bisync", "rig_owned": False, "inherit": False, "ignore_add": ["build/"], "ignore_remove": []}


def test_the_door_refuses_anything_off_its_list_and_carries_no_payload_into_the_copy(tmp_path):
    _root, _data, env = _app_host(tmp_path, {"app": UNIT})
    members = {"sync_units": {"app": UNIT}, "sync_projects": {}, "sync_ignore": ["node_modules/"], "listed": ["app"]}
    held = tmp_path / "copy.json"
    held.write_text(json.dumps({"sync_units": {}, "sync_projects": {}, "sync_ignore": [], "listed": []}), encoding="utf-8")
    before = held.read_bytes()
    for command in ("rm -rf /", "megaignore write ../etc", "secret-set ../../x", "access show; id", "backup run", "ensure --apply a/b/c"):
        answer = _verb(env, "serve", stdin=json.dumps(members), command=command)
        assert answer["ok"] is False and answer.get("refused"), command
    # a refused verb is no call, and the copy is this host's registry projection (projectsource.registry
    # reads it where the panel's store is not here): a forced command that is refused must not carry its
    # payload into it. The copy is written by the verb that runs, never by `serve` ahead of the refusal.
    assert held.read_bytes() == before
    answer = _verb(env, "serve", stdin=json.dumps(dict(members, secret="")), command="secret-set git-github.com-bob")
    assert answer["ok"] is False and "one line" in answer["problems"][0]
    assert held.read_bytes() == before


def test_megaignore_follows_the_last_written_rule_and_one_unit_at_a_time(tmp_path):
    units = {"app": UNIT, "web": dict(UNIT, path="/Develop/web")}
    root, data, env = _app_host(tmp_path, units)
    status = _verb(env, "status")
    assert status["units"]["app"]["megaignore"] == "unknown"                 # no file, no record: never written blind
    assert _verb(env, "megaignore", "write", "app")["ok"] is False
    assert _verb(env, "megaignore", "write", "app", "--force")["ok"] is True
    assert "-dnG:build" in (root / "app" / ".megaignore").read_text()
    assert _verb(env, "status")["units"]["app"]["megaignore"] == "in_step"
    units["app"] = dict(UNIT, ignore_add=["build/", "*.tmp"])                 # the owner adds a line in the panel
    (data / "units.json").write_text(json.dumps({"schema": 1, "units": units, "projects": {}}))
    assert _verb(env, "status")["units"]["app"]["megaignore"] == "write_due"
    assert _verb(env, "megaignore", "write", "app")["ok"] is True and "-:*.tmp" in (root / "app" / ".megaignore").read_text()
    with open(str(root / "app" / ".megaignore"), "a") as fh:                    # someone edits it on the PC: MEGA brings it here
        fh.write("-:*.psd\n")
    assert _verb(env, "status")["units"]["app"]["megaignore"] == "edited"
    answer = _verb(env, "megaignore", "write", "app")
    assert answer["ok"] is False and answer["state"] == "edited" and "-:*.psd" in (root / "app" / ".megaignore").read_text()
    # one unit at a time: app is paired and still Syncing, so web waits
    (tmp_path / "pairs").write_text("id0|%s|/Develop/app|Running|Syncing|NO\n" % (root / "app"))
    answer = _verb(env, "megaignore", "write", "web", "--force")
    assert answer["ok"] is False and "app" in answer["problems"][0] and not (root / "web" / ".megaignore").exists()
    (tmp_path / "pairs").write_text("id0|%s|/Develop/app|Running|Synced|NO\n" % (root / "app"))
    assert _verb(env, "megaignore", "write", "web", "--force")["ok"] is True


def test_a_pair_is_found_under_any_spelling_of_the_root_and_never_made_twice(tmp_path):
    root, _data, env = _app_host(tmp_path, {"app": UNIT})
    (tmp_path / "pairs").write_text("id0|/opt/data/cloud/mega/Domains/app|/Develop/app|Running|Synced|NO\n")
    env["SHARED_ROOTS"] = "%s:/opt/data/cloud/mega/Domains" % root
    out = subprocess.run([sys.executable, SCRIPT, "ensure", "app"], env=env, capture_output=True, text=True, timeout=60).stdout
    assert "ok    pair app <-> /Develop/app" in out and "would" not in out, out


def test_a_clone_is_planned_only_from_a_clean_url_and_never_over_a_folder_and_its_mirror_line_is_written(tmp_path):
    projects = {"bad": {"unit": "", "source": {"kind": "git", "url": "https://u:p@h.lan/x.git"}, "mirror": "bad"},
                "web": {"unit": "", "source": {"kind": "git", "url": "https://h.lan/web.git"}, "mirror": "web"},
                "fresh": {"unit": "", "source": {"kind": "git", "url": "https://h.lan/fresh.git", "branch": "main", "cred": "git-h.lan-bob"},
                          "mirror": "fresh"}}
    root, _data, env = _app_host(tmp_path, {}, projects)
    out = subprocess.run([sys.executable, SCRIPT, "ensure"], env=env, capture_output=True, text=True, timeout=60).stdout
    assert "!!    clone bad" in out and "!!    clone web" in out and "exists and is not a git repository" in out
    assert "!!    clone fresh" in out and "git-h.lan-bob is not in the store" in out
    assert "would mirror lines" in out
    subprocess.run([sys.executable, SCRIPT, "ensure", "--apply", "nothing-else"], env=env, capture_output=True, text=True, timeout=60)
    lines = (tmp_path / "mirror-sync.d" / "panel.conf").read_text()
    assert "fresh" in lines and "web" in lines and "bad" not in lines and lines.startswith("#")
    assert not (root / "fresh").exists()


def test_the_panels_key_gets_one_forced_command_line(tmp_path):
    _root, _data, env = _app_host(tmp_path, {})
    keys = tmp_path / "ssh" / "authorized_keys"
    keys.parent.mkdir()
    keys.write_text("ssh-ed25519 AAAAother operator\n")
    pub = "ssh-ed25519 " + "A" * 68
    for _ in range(2):
        subprocess.run([sys.executable, SCRIPT, "authorize"], env=env, input=pub + " rig-projects-panel\n", capture_output=True, text=True, timeout=30)
    lines = keys.read_text().splitlines()
    assert lines[0] == "ssh-ed25519 AAAAother operator" and len(lines) == 2
    assert lines[1].startswith('command="/usr/local/bin/rig-projects serve",restrict ssh-ed25519 ') and lines[1].endswith(" rig-projects-panel")
    subprocess.run([sys.executable, SCRIPT, "authorize"], env=env, input="ssh-ed25519 " + "B" * 68, capture_output=True, text=True, timeout=30)
    assert len(keys.read_text().splitlines()) == 2 and "B" * 68 in keys.read_text()
    assert subprocess.run([sys.executable, SCRIPT, "authorize"], env=env, input="ssh-rsa AAAA", capture_output=True, text=True, timeout=30).returncode == 2


# ---------------------------------------------------------------------------------------------------- SFTP access and the backup, in process

@pytest.fixture
def hostlib(tmp_path, monkeypatch):
    lib = conftest.host_lib(tmp_path)
    monkeypatch.syspath_prepend(lib)
    names = ("projlib", "projaccess", "projbackup", "projectsource", "projstore", "projjobs", "projwebdav")
    for name in names + ("rigconf", "secretmask"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    mods = {name: importlib.import_module(name) for name in names}
    monkeypatch.setattr(mods["projlib"], "STATE", str(tmp_path / "state"))
    monkeypatch.setattr(mods["projlib"], "CREDSTORE", str(tmp_path / "cred"))
    monkeypatch.setattr(mods["projlib"], "HOST_KEY", str(tmp_path / "credential.secret"))
    for name, value in (("STACK", tmp_path / "stacks" / "files"), ("HTPASSWD", tmp_path / "etc-rig" / "files.htpasswd"), ("UNITS", tmp_path / "units")):
        monkeypatch.setattr(mods["projwebdav"], name, str(value))      # WebDAV is part of access on: its files land in the scratch tree
    return mods


class System:
    """A fake command runner: sealed values kept in files as given, the account and its mounts remembered, every command recorded."""

    def __init__(self):
        self.ran, self.account, self.active = [], False, set()

    def __call__(self, argv, stdin=None, timeout=0, env=None):
        self.ran.append((list(argv), stdin))
        if argv[:2] == ["systemd-creds", "encrypt"]:
            with open(argv[-1], "w") as fh:
                fh.write(stdin)
            return 0, "", ""
        if argv[:2] == ["systemd-creds", "decrypt"]:
            return 0, open(argv[-2]).read(), ""
        if argv[:2] == ["ip", "-o"] and "route" in argv:
            return 0, "default via 192.0.2.1 dev eth0 proto static", ""
        if argv[:2] == ["ip", "-o"]:
            return 0, "2: eth0    inet 192.0.2.47/24 brd 192.0.2.255 scope global eth0", ""
        if argv[0] == "id":
            return (0 if self.account else 1), "", ""
        if argv[0] == "useradd":
            self.account = True
        if argv[0] == "dpkg-query":
            return 0, "install ok installed", ""
        if argv[:2] == ["openssl", "passwd"]:                                 # a host with no bcrypt module: apr1 from stdin
            return 0, "$apr1$fakesalt$" + str(abs(hash(stdin)))[:22], ""
        if argv[:2] == ["systemctl", "is-active"]:
            return (0 if argv[-1] in self.active else 3), "", ""
        if argv[:3] == ["systemctl", "enable", "--now"]:
            self.active.add(argv[-1])
        if argv[:3] == ["systemctl", "disable", "--now"]:
            self.active.discard(argv[-1])
        return 0, "", ""


def test_sftp_access_exposes_only_the_listed_projects_from_the_lan_and_off_takes_it_all_back(hostlib, tmp_path, monkeypatch):
    access = hostlib["projaccess"]
    root = tmp_path / "projects"
    for rel in ("shop", "libs/@foundation", ".worktrees/x"):
        (root / rel).mkdir(parents=True)
    monkeypatch.setenv("APP_HOST_PROJECTS_ROOT", str(root))
    for name, value in (("CHROOT", tmp_path / "srv-files"), ("DROPIN", tmp_path / "sshd" / "50-rig-projects.conf"), ("UNITS", tmp_path / "units")):
        monkeypatch.setattr(access, name, str(value))
    (tmp_path / "units").mkdir()
    system = System()
    done = access.apply(True, ["shop", "libs/@foundation", "../etc", ".worktrees", "gone"], runner=system)
    assert done["ok"] and done["exposed"] == ["libs/@foundation", "shop"], done
    dropin = (tmp_path / "sshd" / "50-rig-projects.conf").read_text()
    assert "Match User projects Address 192.0.2.0/24\n" in dropin and "ChrootDirectory %s" % (tmp_path / "srv-files") in dropin
    assert "ForceCommand internal-sftp" in dropin and "AllowTcpForwarding no" in dropin and dropin.rstrip().endswith("ForceCommand /bin/false")
    assert sorted(access.our_mounts().values()) == ["libs/@foundation", "shop"]
    unit = (tmp_path / "units" / access.mount_name("shop")).read_text()
    assert "What=%s/shop\n" % root in unit and "force-user=projects" in unit and "chmod-ignore" in unit and "create-for-user=root" in unit
    sets = [stdin for argv, stdin in system.ran if argv == ["chpasswd"]]
    password = open(str(tmp_path / "cred" / access.CRED)).read()
    assert sets == ["projects:%s\n" % password] and len(password) == 24
    assert not [argv for argv, _ in system.ran if password in " ".join(argv)]          # never in an argument
    assert ["sshd", "-t"] in [argv for argv, _ in system.ran]
    access.apply(True, ["shop"], runner=system)
    assert list(access.our_mounts().values()) == ["shop"]
    access.apply(False, [], runner=system)
    assert access.our_mounts() == {} and not (tmp_path / "sshd" / "50-rig-projects.conf").exists()
    assert ["usermod", "-L", "projects"] in [argv for argv, _ in system.ran]
    assert access.show(runner=system)["password"] == password                       # kept sealed for the next "on"


def test_a_project_inside_a_listed_one_is_not_mounted_again(hostlib, tmp_path):
    # 2026-11-08: `components` and `components/pie-js` both listed; the stubs for the nested mounts left /srv/files/components
    # non-empty and bindfs refused to mount `components` after a reboot.
    access = hostlib["projaccess"]
    root = tmp_path / "projects"
    for rel in ("components/pie-js", "components/vue-x", "libs/@foundation", "kontrl"):
        (root / rel).mkdir(parents=True)
    got = access.wanted(["components", "components/pie-js", "components/vue-x", "libs/@foundation", "kontrl", "kontrl-mobile"], str(root))
    assert got == ["components", "kontrl", "libs/@foundation"]
    assert access.wanted(["components/pie-js", "components/vue-x"], str(root)) == ["components/pie-js", "components/vue-x"]


def test_a_drop_in_sshd_refuses_is_taken_back(hostlib, tmp_path, monkeypatch):
    access = hostlib["projaccess"]
    monkeypatch.setattr(access, "DROPIN", str(tmp_path / "50.conf"))
    why = access._sshd("Match User x\n", lambda argv, **_kw: (1, "", "bad line") if argv == ["sshd", "-t"] else (0, "", ""))
    assert "taken back" in why and not (tmp_path / "50.conf").exists()


def test_the_backup_storage_is_one_rclone_section_and_a_projects_manifest_leaves_secrets_out(hostlib, tmp_path, monkeypatch):
    backup, source = hostlib["projbackup"], hostlib["projectsource"]
    assert backup.parse_remote("[x]\ntype = s3\nprovider = Other\n")[0] == "[rigbackup]\ntype = s3\nprovider = Other\n"
    assert "no `type" in backup.parse_remote("provider = x\n")[1]
    assert "one remote" in backup.parse_remote("[a]\ntype = s3\n[b]\ntype = s3\n")[1]
    assert "not a `key = value`" in backup.parse_remote("type = s3\nrm -rf /\n")[1]
    root = tmp_path / "projects"
    (root / "libs" / "@foundation").mkdir(parents=True)
    reg = {"units": {"libs": {"kind": "megacmd", "inherit": False, "ignore_add": ["node_modules/", "@foundation/dist/", "other/dist/"]}}, "projects": {}}
    globs = backup.excludes("libs/@foundation", reg, str(root))
    assert "node_modules" in globs and "dist" in globs and "other/dist" not in " ".join(globs) and ".env" in globs and "*.key" in globs
    reg["units"]["libs"]["secrets_backup"] = True
    assert ".env" not in backup.excludes("libs/@foundation", reg, str(root))
    manifest = tomllib.loads(backup.manifest("libs/@foundation", str(root), globs))
    assert manifest["component"] == "p-libs-foundation" and manifest["path"][0]["path"] == str(root / "libs" / "@foundation")
    config = tomllib.loads(backup.run_config("rig/projects", 14))
    assert config["repository"] == "rclone:rigbackup:rig/projects" and config["keep_within"] == "14d" and config["verify_days"] == 0
    assert "OnCalendar=\nOnCalendar=*-*-* 03:30:00 UTC\n" in backup.zone_dropin("UTC")          # the owner's 03:30, in his zone
    assert backup.zone_dropin("../../etc/passwd") is None and backup.zone_dropin("Mars/Olympus") is None and backup.zone_dropin("") is None
    system = System()
    assert backup.set_storage("type = s3", "../x", runner=system)["ok"] is False
    assert backup.run(["shop"], runner=system)["problems"] == ["no storage is set: nothing runs"]
    assert backup.status()["configured"] is False


# ---------------------------------------------------------------------------------------------------- what installs it

def test_rig_ship_lays_the_new_files_reapplies_access_and_pairs_the_key():
    rs = conftest._load_module_from_path(os.path.join(conftest.REPO_ROOT, "rig", "rig-ship"), "rig_ship_sync_v1", {})
    for name, live in (("projlib.py", "/usr/local/lib/projlib.py"), ("projaccess.py", "/usr/local/lib/projaccess.py"),
                       ("projbackup.py", "/usr/local/lib/projbackup.py"), ("rig-projects-backup.timer", "/etc/systemd/system/rig-projects-backup.timer")):
        res = rs.resolve("devtools-stacks/app-host-scripts/" + name)
        assert res.kind == "files" and [(t.host, t.live) for t in res.targets] == [("105", live)], name
    res = rs.resolve("devtools-stacks/rig-backup.d/projects-secrets.toml")
    assert [(t.host, t.live) for t in res.targets] == [("105", "/etc/rig-backup.d/projects-secrets.toml")]
    changed = [("105", "/usr/local/bin/rig-projects", False)]
    assert ("105", "rig-projects-access", "/usr/local/bin/rig-projects access apply --if-enabled") in rs.post_runs(changed)
    assert rs.key_pairs(changed) == [("109", "/var/lib/review-server/rig-projects-key", "105", "/usr/local/bin/rig-projects authorize")]
    assert rs.key_pairs([("105", "/usr/local/lib/projlib.py", False)]) == []
    script = rs.script_key_make("/var/lib/review-server/rig-projects-key")
    assert "[ -f /var/lib/review-server/rig-projects-key ] || ssh-keygen" in script and "PUB " in script and ".pub" in script
