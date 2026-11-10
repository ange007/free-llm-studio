"""projects-root-watch: a project directory that is gone, emptied, swapped or moved is told, once per change.

Incident 2026-10-05 03:35 UTC: a room ran `mv <projects>/<app> <projects>/<app>_temp`; Docker made an empty
`<app>` as a bind-mount source and the app restart-looped for ~37 h unnoticed. The watch is sync-agnostic: it
looks at the directories themselves (existence, emptiness, device+inode, `.git`), and an OPTIONAL adapter
reads whatever sync tool the rig has from a configured command. Everything below runs on a scratch tree.
"""
import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys

import conftest
import envfile  # noqa: E402 - the one KEY=value reader (core/lib, put on the path by conftest)

WATCH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "projects-root-watch")
INSTALL = os.path.join(conftest.REPO_ROOT, "rig", "projects-root-watch-install.py")
EXAMPLE = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig.conf.example")


def _mod():
    loader = importlib.machinery.SourceFileLoader("projects_root_watch_under_test", WATCH)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Rig:
    """A scratch projects root with stacks, a state file, and a notice recorder."""

    def __init__(self, tmp_path, extra=None):
        self.mod = _mod()
        self.root = str(tmp_path / "projects")
        self.stacks = str(tmp_path / "stacks")
        self.state = str(tmp_path / "state" / "state.json")
        os.makedirs(self.root)
        os.makedirs(self.stacks)
        self.conf = {"PROJECTS_WATCH_ROOT": self.root, "PROJECTS_WATCH_STACKS": self.stacks}
        self.conf.update(extra or {})
        self.sent = []

    def project(self, name, files=("index.php",), git=False, stack=True):
        path = os.path.join(self.root, name)
        os.makedirs(path)
        for f in files:
            open(os.path.join(path, f), "w").close()
        if git:
            os.makedirs(os.path.join(path, ".git"))
        if stack:
            self.stack(name)
        return path

    def stack(self, name, compose=""):
        os.makedirs(os.path.join(self.stacks, name), exist_ok=True)
        if compose:
            with open(os.path.join(self.stacks, name, "docker-compose.yml"), "w") as handle:
                handle.write(compose)

    def run(self, sync_run=None):
        message, wrong = self.mod.run_once(self.conf, self.state, self.sent.append, sync_run=sync_run)
        return message, wrong


def test_healthy_projects_say_nothing_and_a_stack_without_a_directory_is_ignored(tmp_path):
    rig = Rig(tmp_path)
    rig.project("alpha", git=True)
    rig.stack("traefik")                      # infrastructure: a stack, no project directory
    assert rig.run() == (None, 0)
    assert rig.run() == (None, 0)
    assert rig.sent == []
    assert set(json.load(open(rig.state))["projects"]) == {"alpha"}


def test_the_incident_moved_away_and_an_empty_directory_in_its_place(tmp_path):
    rig = Rig(tmp_path)
    app = rig.project("app", git=True)
    rig.project("other")
    rig.run()
    os.rename(app, app + "_temp")
    os.mkdir(app)                             # what Docker does for a missing bind-mount source
    message, wrong = rig.run()
    assert wrong == 1 and len(rig.sent) == 1
    text = rig.sent[0]
    assert "app: " in text and "is empty" in text and "different directory" in text
    assert "moved to app_temp" in text        # the same inode under another name
    assert "other:" not in text
    # still wrong, nothing changed: silence
    assert rig.run() == (None, 1)
    assert len(rig.sent) == 1
    # put it back: the original directory is in place again, told once
    os.rmdir(app)
    os.rename(app + "_temp", app)
    message, wrong = rig.run()
    assert wrong == 0 and len(rig.sent) == 2 and "in place again" in rig.sent[1]
    assert rig.run() == (None, 0)
    assert len(rig.sent) == 2


def test_missing_emptied_not_a_directory_and_lost_git(tmp_path):
    rig = Rig(tmp_path)
    gone = rig.project("gone")
    emptied = rig.project("emptied")
    asfile = rig.project("asfile")
    gitless = rig.project("gitless", git=True)
    rig.run()
    os.remove(os.path.join(emptied, "index.php"))
    os.remove(os.path.join(asfile, "index.php"))
    os.rmdir(asfile)
    open(asfile, "w").close()
    os.rmdir(os.path.join(gitless, ".git"))
    os.remove(os.path.join(gone, "index.php"))
    os.rmdir(gone)
    message, wrong = rig.run()
    assert wrong == 4
    assert re.search(r"gone: is missing", message)
    assert re.search(r"emptied: is empty", message)
    assert re.search(r"asfile: is not a directory", message)
    assert re.search(r"gitless: lost its \.git", message)
    assert len(rig.sent) == 1


def test_a_sibling_named_like_the_project_is_named_when_nothing_matches_by_inode(tmp_path):
    rig = Rig(tmp_path)
    app = rig.project("app")
    rig.run()
    # a copy, not a move: the old directory is deleted, files live on in app.bak
    os.makedirs(app + ".bak")
    open(os.path.join(app + ".bak", "x"), "w").close()
    os.remove(os.path.join(app, "index.php"))
    os.rmdir(app)
    message, wrong = rig.run()
    assert wrong == 1 and "is missing" in message and "app.bak" in message


def test_a_directory_replaced_by_a_healthy_one_is_told_once_and_becomes_the_baseline(tmp_path):
    rig = Rig(tmp_path)
    app = rig.project("app")
    rig.run()
    os.rename(app, app + "_old")
    os.makedirs(app)
    open(os.path.join(app, "restored.php"), "w").close()
    message, wrong = rig.run()
    assert wrong == 0 and len(rig.sent) == 1
    assert "different directory" in rig.sent[0] and "app_old" in rig.sent[0]
    assert rig.run() == (None, 0)             # the new directory is the baseline now
    assert len(rig.sent) == 1


def test_a_project_removed_from_the_rig_on_purpose_is_no_longer_watched(tmp_path):
    rig = Rig(tmp_path)
    keep = rig.project("keep")
    old = rig.project("old")
    rig.run()
    # the owner removes the stack and the directory
    os.rmdir(os.path.join(rig.stacks, "old"))
    os.remove(os.path.join(old, "index.php"))
    os.rmdir(old)
    assert rig.run() == (None, 0)
    assert rig.sent == []
    assert set(json.load(open(rig.state))["projects"]) == {"keep"}
    # and a project added on purpose is simply picked up, silently
    rig.project("fresh")
    assert rig.run() == (None, 0)
    assert set(json.load(open(rig.state))["projects"]) == {"keep", "fresh"}


def test_projects_come_from_what_a_stack_mounts_and_from_the_config_list(tmp_path):
    rig = Rig(tmp_path, {"PROJECTS_WATCH": "extra,listed", "PROJECTS_WATCH_SKIP": "skipped"})
    rig.stack("web", "services:\n  a:\n    volumes:\n      - ${SRC:-%s/web}:/app\n"
                     "      - %s/libs:/libs\n      - %s/skipped:/s\n      - %s/.worktrees:/w\n" % ((rig.root,) * 4))
    known = rig.mod.known_projects(rig.conf, rig.root, {})
    assert set(known) == {"web", "libs", "extra", "listed"}
    assert known["libs"] == "mounted by stack web"


def test_a_plain_directory_with_no_stacks_is_watched_by_its_directories(tmp_path):
    rig = Rig(tmp_path)
    os.rmdir(rig.stacks)
    one = rig.project("one", stack=False)
    rig.project("two", stack=False)
    rig.run()
    os.remove(os.path.join(one, "index.php"))
    os.rmdir(one)
    message, wrong = rig.run()                # vanished entirely: remembered from the state, told
    assert wrong == 1 and "one: is missing" in message
    # an owner who removed it on purpose says so once
    sys.argv, old = ["projects-root-watch", "--forget", "one"], sys.argv
    rig.mod.STATE = rig.state
    try:
        rig.mod.load_conf = lambda path=None: rig.conf
        rig.mod.main()
    finally:
        sys.argv = old
    assert rig.run() == (None, 0)             # no recovery notice for a decision the owner just made


def test_a_sibling_that_is_itself_a_project_is_not_named_as_where_it_went(tmp_path):
    rig = Rig(tmp_path)
    app = rig.project("app")
    rig.project("app-server")
    rig.run()
    os.remove(os.path.join(app, "index.php"))
    message, wrong = rig.run()
    assert wrong == 1 and "app: is empty" in message and "app-server" not in message


def test_the_whole_root_disappearing_is_told_once_after_it_was_seen(tmp_path):
    rig = Rig(tmp_path)
    app = rig.project("app")
    rig.run()
    os.remove(os.path.join(app, "index.php"))
    os.rmdir(app)
    os.rmdir(rig.root)
    message, wrong = rig.run()
    assert wrong == 1 and "<projects root>" in message
    assert rig.run() == (None, 1)


def test_nothing_said_on_a_machine_that_never_had_the_root(tmp_path):
    rig = Rig(tmp_path)
    os.rmdir(rig.root)
    assert rig.run() == (None, 0)


# --- the optional sync adapter ----------------------------------------------------------------------------

MEGA_GOOD = """LOCALPATH|RUN_STATE|STATUS|ERROR
/data/projects/libs|Running|Synced|NO
/data/projects/web|Running|Syncing|Sync Issues (1)
"""
MEGA_BAD = MEGA_GOOD + "/data/projects/app|Disabled|Processing|Mismatch on sync root FSID.\n"
MEGA_BANNER = (" ---------\n| Sync issues detected: ... |\n ---------\n"
               "\n[2026-10-06_16-56-15 cmd ERR  You have sync issues. Use the \"mega-sync-issues\" command]\n")


def _example_values():
    """The adapter keys exactly as rig.conf.example documents them (their commented lines)."""
    values = {}
    with open(EXAMPLE, encoding="utf-8") as handle:
        for line in handle:
            match = re.match(r"#(SYNC_[A-Z_]+)=(.*)$", line.rstrip("\n"))
            if match:
                values.setdefault(match.group(1), []).append(envfile.parse_value(match.group(2)))
    return values


def _mega_conf(tmp_path, output):
    values = _example_values()
    regex = [v for v in values["SYNC_BROKEN_REGEX"]][0]
    cmd = [v for v in values["SYNC_STATUS_CMD"] if "mega-sync" in v][0]
    assert "mega-sync" in cmd
    fake = tmp_path / "mega-output.txt"
    fake.write_text(output)
    return {"SYNC_STATUS_CMD": "cat %s; exit 1" % fake, "SYNC_BROKEN_REGEX": regex}   # mega-sync exits 1 with issues


def test_the_mega_example_from_the_config_file_reads_a_disabled_sync_and_not_a_conflict_note(tmp_path):
    mod = _mod()
    assert mod.sync_problems(_mega_conf(tmp_path, MEGA_GOOD)) == []
    got = mod.sync_problems(_mega_conf(tmp_path, MEGA_BANNER + MEGA_BAD))
    assert got == ["/data/projects/app|Disabled|Processing|Mismatch on sync root FSID."]
    running_error = MEGA_GOOD + "/x/y|Running|Synced|Storage over quota\n"
    assert len(mod.sync_problems(_mega_conf(tmp_path, running_error))) == 1


def test_the_generic_example_is_an_exit_status(tmp_path):
    mod = _mod()
    assert mod.sync_problems({"SYNC_STATUS_CMD": "exit 0"}) == []
    got = mod.sync_problems({"SYNC_STATUS_CMD": "echo 'rsync job stuck' >&2; exit 3"})
    assert got == ["the sync status command failed (exit 3): rsync job stuck"]
    assert mod.sync_problems({}) == []


def test_a_json_path_is_read_through_lists(tmp_path):
    mod = _mod()
    ok = {"SYNC_STATUS_CMD": "echo '{\"folders\":[{\"error\":\"\"},{\"error\":null}]}'", "SYNC_BROKEN_JSON": "folders.error"}
    bad = {"SYNC_STATUS_CMD": "echo '{\"folders\":[{\"error\":\"\"},{\"error\":\"folder path missing\"}]}'",
           "SYNC_BROKEN_JSON": "folders.error"}
    assert mod.sync_problems(ok) == []
    assert mod.sync_problems(bad) == ['folders.error = "folder path missing"']


def test_an_adapter_with_no_answer_is_no_opinion(tmp_path):
    mod = _mod()
    conf = {"SYNC_STATUS_CMD": "true", "SYNC_BROKEN_REGEX": "broken"}
    assert mod.sync_problems(conf) is None                         # silent output
    assert mod.sync_problems({"SYNC_STATUS_CMD": "echo not-json", "SYNC_BROKEN_JSON": "a"}) is None


def test_the_sync_joins_the_same_notice_once_per_change_and_recovery(tmp_path):
    rig = Rig(tmp_path)
    rig.project("app")
    out = tmp_path / "sync.txt"
    rig.conf.update(_mega_conf(tmp_path, MEGA_GOOD))
    rig.conf["SYNC_STATUS_CMD"] = "cat %s" % out
    out.write_text(MEGA_GOOD)
    assert rig.run() == (None, 0)
    out.write_text(MEGA_BAD)
    message, wrong = rig.run()
    assert wrong == 1 and "sync: /data/projects/app|Disabled" in message
    assert rig.run() == (None, 1)                                  # same: silent
    out.write_text("")                                             # the client is down: no opinion, still silent
    assert rig.run() == (None, 1)
    os.rename(os.path.join(rig.root, "app"), os.path.join(rig.root, "app_temp"))
    os.mkdir(os.path.join(rig.root, "app"))
    message, wrong = rig.run()                                     # a project problem is added to the same notice
    assert wrong == 2 and "sync:" in message and "app: " in message
    assert len(rig.sent) == 2
    os.rmdir(os.path.join(rig.root, "app"))
    os.rename(os.path.join(rig.root, "app_temp"), os.path.join(rig.root, "app"))
    out.write_text(MEGA_GOOD)
    message, wrong = rig.run()
    assert wrong == 0 and "in place again" in message and len(rig.sent) == 3
    assert rig.run() == (None, 0)


def test_no_adapter_configured_means_no_sync_checks(tmp_path):
    rig = Rig(tmp_path)
    rig.project("app")
    called = []
    rig.run(sync_run=lambda *a, **k: called.append(a))
    assert called == []


# --- the installer ----------------------------------------------------------------------------------------

def _install(tmp_path, *args):
    env = dict(os.environ, BIN_DIR=str(tmp_path / "bin"), UNIT_DIR=str(tmp_path / "units"),
               RIG_CONF=str(tmp_path / "rig.conf"), SYSTEMCTL="true")
    return subprocess.run([sys.executable, INSTALL] + list(args), env=env, capture_output=True, text=True)


def test_the_installer_dry_runs_applies_idempotently_and_rolls_back(tmp_path):
    os.makedirs(tmp_path / "bin")
    os.makedirs(tmp_path / "units")
    (tmp_path / "rig.conf").write_text("PROJECTS_ROOT=/p\n")
    dry = _install(tmp_path)
    assert dry.returncode == 0 and "dry run" in dry.stdout
    assert not (tmp_path / "bin" / "projects-root-watch").exists()
    done = _install(tmp_path, "--apply", "--sync-example", "mega")
    assert done.returncode == 0, done.stderr
    assert os.access(tmp_path / "bin" / "projects-root-watch", os.X_OK)
    for unit in ("projects-root-watch.service", "projects-root-watch.timer"):
        assert (tmp_path / "units" / unit).exists()
    conf = (tmp_path / "rig.conf").read_text()
    values = _example_values()
    mega_cmd = [v for v in values["SYNC_STATUS_CMD"] if "mega-sync" in v][0]
    assert conf.startswith("PROJECTS_ROOT=/p\n")
    assert "SYNC_STATUS_CMD='%s'" % mega_cmd in conf
    assert "SYNC_BROKEN_REGEX='%s'" % values["SYNC_BROKEN_REGEX"][0] in conf
    again = _install(tmp_path, "--apply", "--sync-example", "mega")
    assert again.stdout.count("= ") >= 3 and (tmp_path / "rig.conf").read_text() == conf
    back = _install(tmp_path, "--rollback")
    assert back.returncode == 0
    assert not (tmp_path / "bin" / "projects-root-watch").exists()
    assert (tmp_path / "rig.conf").read_text() == "PROJECTS_ROOT=/p\n"


def test_the_shipped_units_run_the_script_the_installer_copies():
    service = open(os.path.join(os.path.dirname(WATCH), "projects-root-watch.service")).read()
    timer = open(os.path.join(os.path.dirname(WATCH), "projects-root-watch.timer")).read()
    assert "ExecStart=/usr/local/bin/projects-root-watch" in service
    assert "OnUnitActiveSec=10min" in timer and "WantedBy=timers.target" in timer
