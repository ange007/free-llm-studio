"""rig-apphost-2026-10-18-no-verb-refreshes-an-applications-vendor-after-a-lock-change.

VM 105, 2026-10-18: a shared library was renamed, an application's composer.json + composer.lock were committed straight into its
canonical tree, `vendor/` stayed from August, and the queue worker restarted 659 times over hours with nobody told. These pin the
three things that now stand between that and the owner:

 - the drift check (`app-vendor-guard drift`): the committed lock against what is installed - composer's installed.json, npm's
   hidden lockfile - on a scratch tree;
 - the repair (`sk-run refresh-deps <app> --restart`, `refresh_app_deps` cut out of the real sk-run-deps.sh and run in bash,
   docker stubbed): `composer install` / `npm ci` and never update, a lock that moved is put back, only the services that mount the
   tree are restarted, never the database or the mail catcher;
 - the restart-loop alarm: a rising restart count is one critical notice with the container and its scrubbed last fatal line, once
   per incident.
Every list of services and every stack is derived from a compose file and a directory, so nothing here names a project the code knows.
"""
import json
import os
import subprocess
import sys

import pytest

import conftest
import skrun_src

REPO = conftest.REPO_ROOT
GUARD = os.path.join(REPO, "devtools-stacks", "app-host-scripts", "app-vendor-guard")
sys.path.insert(0, os.path.join(REPO, "devtools-stacks", "host-scripts"))
sys.path.insert(0, os.path.join(REPO, "devtools-stacks", "rig-core", "rigcore", "common"))


def _guard():
    return conftest._load_module_from_path(GUARD, "app_vendor_guard", {})


def _put(path, text):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "w", encoding="utf-8") as fh:
        fh.write(text if isinstance(text, str) else json.dumps(text))


def _composer_tree(tmp_path, locked, installed, dev=(), installed_dev=()):
    """A tree whose composer.lock names `locked` {name: version} and whose vendor/composer/installed.json holds `installed`."""
    tree = tmp_path / "projects" / "shop"
    pk = lambda d: [{"name": n, "version": v} for n, v in d.items()]    # noqa: E731
    _put(tree / "composer.lock", {"packages": pk(locked), "packages-dev": pk(dict(dev))})
    if installed is not None:
        _put(tree / "vendor" / "composer" / "installed.json", {"packages": pk(dict(installed, **dict(installed_dev)))})
    return str(tree)


# --- drift: composer ----------------------------------------------------------------------------------------

def test_a_vendor_installed_from_the_lock_is_in_step(tmp_path):
    tree = _composer_tree(tmp_path, {"acme/a": "1.0.0", "acme/b": "2.1.0"}, {"acme/a": "1.0.0", "acme/b": "2.1.0"})
    assert _guard().composer_drift(tree) == []


def test_the_incident_a_renamed_library_is_locked_but_not_installed(tmp_path):
    """The lock follows the rename (foundation/backend); vendor/ still holds the old name."""
    tree = _composer_tree(tmp_path, {"foundation/backend": "dev-main", "acme/a": "1.0.0"}, {"old/foundation": "dev-main", "acme/a": "1.0.0"})
    reasons = _guard().composer_drift(tree)
    assert reasons == ["foundation/backend is locked at dev-main but not installed"]
    assert _guard().drift(tree) == {"composer": reasons}


def test_a_version_that_moved_is_drift_and_names_both_versions(tmp_path):
    tree = _composer_tree(tmp_path, {"acme/a": "1.2.0"}, {"acme/a": "1.0.0"})
    assert _guard().composer_drift(tree) == ["acme/a is installed at 1.0.0, locked at 1.2.0"]


def test_another_revision_of_the_same_version_is_drift_but_an_entry_without_one_is_not(tmp_path):
    tree = tmp_path / "projects" / "shop"
    _put(tree / "composer.lock", {"packages": [{"name": "acme/a", "version": "dev-main", "source": {"reference": "aaa"}},
                                               {"name": "acme/b", "version": "dev-main", "source": {"reference": "bbb"}}]})
    _put(tree / "vendor" / "composer" / "installed.json",
         {"packages": [{"name": "acme/a", "version": "dev-main", "source": {"reference": "zzz"}},
                       {"name": "acme/b", "version": "dev-main"}]})
    assert _guard().composer_drift(str(tree)) == ["acme/a is installed from another revision than the lock names"]


def test_a_missing_vendor_is_drift_and_so_is_one_composer_never_filled(tmp_path):
    tree = _composer_tree(tmp_path, {"acme/a": "1.0.0"}, None)
    assert _guard().composer_drift(tree) == ["vendor/ is missing"]
    os.makedirs(os.path.join(tree, "vendor"))
    assert "never run" in _guard().composer_drift(tree)[0]


def test_packages_installed_but_no_longer_locked_and_absent_dev_packages_are_not_drift(tmp_path):
    """An extra package breaks nothing; a production install leaves out the dev packages on purpose."""
    tree = _composer_tree(tmp_path, {"acme/a": "1.0.0"}, {"acme/a": "1.0.0", "acme/gone": "9.9.9"}, dev={"acme/test": "1.0.0"})
    assert _guard().composer_drift(tree) == []
    tree2 = _composer_tree(tmp_path / "two", {"acme/a": "1.0.0"}, {"acme/a": "1.0.0"}, dev={"acme/test": "1.0.0"}, installed_dev={"acme/test": "0.5.0"})
    assert _guard().composer_drift(tree2) == ["acme/test is installed at 0.5.0, locked at 1.0.0"]


def test_a_tree_without_a_composer_lock_has_nothing_to_compare(tmp_path):
    tree = tmp_path / "projects" / "shop"
    _put(tree / "composer.json", {"name": "acme/shop"})
    assert _guard().composer_drift(str(tree)) == []
    _put(tree / "composer.lock", "not json")
    assert _guard().composer_drift(str(tree)) == []


# --- drift: npm ---------------------------------------------------------------------------------------------

def _npm_tree(tmp_path, locked, installed):
    tree = tmp_path / "projects" / "shop"
    _put(tree / "package-lock.json", {"packages": dict({"": {"name": "shop"}}, **locked)})
    if installed is not None:
        _put(tree / "node_modules" / ".package-lock.json", {"packages": installed})
    return str(tree)


def test_node_modules_installed_from_the_lock_is_in_step_and_a_moved_version_is_not(tmp_path):
    locked = {"node_modules/vue": {"version": "3.4.0"}, "node_modules/@scope/x": {"version": "1.0.0"}}
    assert _guard().npm_drift(_npm_tree(tmp_path, locked, locked)) == []
    got = _guard().npm_drift(_npm_tree(tmp_path / "b", locked, {"node_modules/vue": {"version": "3.3.0"}, "node_modules/@scope/x": {"version": "1.0.0"}}))
    assert got == ["vue is installed at 3.3.0, locked at 3.4.0"]


def test_a_locked_package_that_is_not_installed_is_drift_unless_it_is_optional_dev_or_a_link(tmp_path):
    locked = {"node_modules/vue": {"version": "3.4.0"},
              "node_modules/fsevents": {"version": "2.3.3", "optional": True},
              "node_modules/vitest": {"version": "1.0.0", "dev": True},
              "node_modules/@scope/ws": {"resolved": "packages/ws", "link": True},
              "packages/ws": {"version": "1.0.0"}}
    assert _guard().npm_drift(_npm_tree(tmp_path, locked, {})) == ["vue is locked at 3.4.0 but not installed"]


def test_npm_has_nothing_to_compare_without_a_node_modules_of_the_trees_own_or_a_hidden_lockfile(tmp_path):
    locked = {"node_modules/vue": {"version": "3.4.0"}}
    assert _guard().npm_drift(_npm_tree(tmp_path, locked, None)) == []       # packages live elsewhere (a volume): not this tree's


# --- which applications -------------------------------------------------------------------------------------

def test_an_application_is_a_stack_with_a_compose_file_and_a_project_directory(tmp_path):
    root, stacks = tmp_path / "projects", tmp_path / "stacks"
    for name in ("alpha", "beta", "traefik", "nocompose"):
        os.makedirs(stacks / name)
    for name in ("alpha", "beta", "nocompose", "lonely"):
        os.makedirs(root / name)
    for name in ("alpha", "beta", "traefik"):
        _put(stacks / name / "docker-compose.yml", "services: {}\n")
    found = _guard().applications(str(root), str(stacks))
    assert found == {"alpha": str(root / "alpha"), "beta": str(root / "beta")}, "infrastructure has no project directory; a stack with no compose file runs nothing"


# --- which services mount the tree --------------------------------------------------------------------------

def _config(tree, other):
    bind = lambda src, dst: {"type": "bind", "source": src, "target": dst}                  # noqa: E731
    return {"services": {
        "app": {"volumes": [bind(tree, "/app"), {"type": "volume", "source": "browsers", "target": "/b"}, bind(other + "/libs", "/libs")]},
        "queue": {"volumes": [bind(tree, "/app"), bind(other + "/libs", "/libs")]},
        "web": {"volumes": [dict(bind(tree, "/app"), read_only=True), bind("/opt/stacks/x/nginx.conf", "/etc/nginx/conf.d/default.conf")]},
        "ssr": {"volumes": [bind(tree, "/app")]},
        "db": {"volumes": [{"type": "volume", "source": "db_data", "target": "/var/lib/postgresql/data"}]},
        "mailpit": {},
        "assets": {"volumes": [bind(tree + "/public", "/srv"), bind(os.path.dirname(tree), "/everything")]},
    }}


def test_the_services_that_mount_the_tree_are_picked_from_the_compose_config_and_the_rest_are_not(tmp_path):
    tree = str(tmp_path / "projects" / "shop")
    os.makedirs(tree)
    assert _guard().mounting_services(_config(tree, str(tmp_path / "projects")), tree) == ["app", "queue", "ssr", "web"], (
        "not the database (a named volume), not the mail catcher (no volumes), not a service that mounts only a sub-directory or the parent")


def test_a_symlinked_source_is_the_same_tree_and_a_config_without_services_names_nothing(tmp_path):
    tree = tmp_path / "projects" / "shop"
    os.makedirs(tree)
    link = tmp_path / "link"
    os.symlink(str(tree), str(link))
    config = {"services": {"app": {"volumes": [{"type": "bind", "source": str(link), "target": "/app"}]}}}
    assert _guard().mounting_services(config, str(tree)) == ["app"]
    assert _guard().mounting_services({}, str(tree)) == [] and _guard().mounting_services(None, str(tree)) == []


# --- the restart loop ---------------------------------------------------------------------------------------

def _rows(count, cid="c1", name="shop-queue-1", status="restarting"):
    return [(name, cid, count, status)]


def test_a_count_that_does_not_rise_is_never_an_alarm_and_a_slow_rise_is_not_a_loop():
    mod, records = _guard(), {}
    for i, count in enumerate((659, 659, 659, 659)):             # an old, stable count (659 restarts, weeks ago)
        alarms, records = mod.loop_step(records, _rows(count), 1000 + 300 * i, 5, 600)
        assert alarms == []
    for i, count in enumerate((659, 661, 662, 663)):             # 4 in the window: below 5
        alarms, records = mod.loop_step(records, _rows(count), 3000 + 300 * i, 5, 600)
        assert alarms == []


def test_a_rise_of_n_within_the_window_is_one_alarm_and_the_incident_is_told_once():
    mod, records, told = _guard(), {}, []
    for i, count in enumerate((10, 12, 15, 18, 21, 24)):          # a loop: three or so restarts every five minutes
        alarms, records = mod.loop_step(records, _rows(count), 1000 + 300 * i, 5, 600)
        told += alarms
    assert told == [("shop-queue-1", 5)], "the rise first reached 5 on the third sample, and the same incident is not told again"


def test_the_incident_ends_when_the_count_stops_and_a_later_loop_is_a_new_one():
    mod, records, told = _guard(), {}, []
    counts = [10, 13, 17, 17, 17, 17, 17, 21, 26]
    for i, count in enumerate(counts):
        alarms, records = mod.loop_step(records, _rows(count), 1000 + 300 * i, 5, 600)
        told += [(i, a) for a in alarms]
    assert [i for i, _ in told] == [2, 8], "once in the first loop, once in the second, none in between"
    assert records["shop-queue-1"]["alarmed"] is True


def test_a_recreated_container_starts_again_and_a_vanished_one_is_forgotten():
    mod = _guard()
    alarms, records = mod.loop_step({}, _rows(40), 1000, 5, 600)
    alarms, records = mod.loop_step(records, _rows(45), 1300, 5, 600)
    assert alarms == [("shop-queue-1", 5)]
    alarms, records = mod.loop_step(records, _rows(0, cid="c2"), 1600, 5, 600)       # `compose up` made a new container
    assert alarms == [] and records["shop-queue-1"]["id"] == "c2" and records["shop-queue-1"]["alarmed"] is False
    alarms, records = mod.loop_step(records, [], 1900, 5, 600)
    assert records == {}


def test_samples_older_than_the_window_do_not_count():
    mod = _guard()
    alarms, records = mod.loop_step({}, _rows(0), 0, 5, 600)
    alarms, records = mod.loop_step(records, _rows(3), 3600, 5, 600)       # an hour later: 3 restarts in an hour is not a loop
    alarms, records = mod.loop_step(records, _rows(6), 3900, 5, 600)       # 3 more in five minutes: 6 - 0 would be wrong, 6 - 3 = 3 is right
    assert alarms == [] and [s[0] for s in records["shop-queue-1"]["samples"]] == [3600, 3900]


def test_docker_inspect_lines_are_parsed_and_a_malformed_one_is_dropped():
    assert _guard().parse_inspect("/shop-queue-1|abc123|659|restarting\ngarbage\n/shop-db-1|def|0|running\n") == [
        ("shop-queue-1", "abc123", 659, "restarting"), ("shop-db-1", "def", 0, "running")]


def test_the_last_fatal_line_is_found_and_every_secret_in_it_is_scrubbed():
    mod = _guard()
    log = "\n".join(["[2026-10-18 10:00:00] local.INFO: boot",
                     "PHP Fatal error:  Uncaught Error: Failed opening required '/app/vendor/foundation/backend/routes/channels.php' in /app/routes/channels.php:3",
                     "Stack trace:", "#0 {main}"])
    assert mod.last_fatal_line(log).startswith("PHP Fatal error:  Uncaught Error: Failed opening required '/app/vendor/foundation/backend/routes/channels.php'")
    nasty = ("SQLSTATE[08006] connection to server at \"db\" failed: DB_PASSWORD=hunter2hunter2 APP_KEY=base64:" + "A" * 44 + "= "
             "url postgres://shop:s3cr3t@db:5432/shop Authorization: Bearer abc.def.ghi token: sk-live-abcdef123456 "
             "hex " + "0123456789abcdef" * 3 + " error")
    out = mod.last_fatal_line(nasty, limit=1000)
    for secret in ("hunter2", "A" * 20, "s3cr3t", "abc.def.ghi", "sk-live-abcdef123456", "0123456789abcdef" * 2):
        assert secret not in out, (secret, out)
    assert "SQLSTATE[08006]" in out and "<redacted>" in out
    assert len(mod.last_fatal_line("error " + "x " * 400)) <= 300 and mod.last_fatal_line("") == ""
    assert mod.last_fatal_line("one\ntwo") == "two", "no failure word: the last line"


# --- the repair, from the guard's side ----------------------------------------------------------------------

def test_the_guard_asks_sk_run_for_exactly_one_thing():
    assert _guard().repair_command("shop") == "refresh-deps shop --restart --composer"


def test_a_repair_runs_through_sk_runs_forced_command_and_reads_its_exit_marker(tmp_path):
    mod = _guard()
    seen = {}

    def fake(cmd, timeout=60, env=None):
        seen.update(cmd=cmd, request=env["SSH_ORIGINAL_COMMAND"])
        return 0, "composer output\nrestarted: app queue \n---EXIT:0---\n"
    assert mod.run_repair("shop", fake) == (True, "composer output | restarted: app queue")
    assert seen["cmd"] == [mod.SK_RUN] and seen["request"] == "refresh-deps shop --restart --composer"
    assert mod.run_repair("shop", lambda *a, **k: (0, "boom\n---EXIT:1---\n"))[0] is False
    assert mod.run_repair("shop", lambda *a, **k: (0, "no marker"))[0] is False


def test_a_repair_waits_for_a_test_run_a_build_or_an_e2e_run(tmp_path, monkeypatch):
    mod = _guard()
    lock, wt = tmp_path / "heavy.lock", tmp_path / "sk-worktree"
    monkeypatch.setattr(mod, "HEAVY_LOCK", str(lock))
    monkeypatch.setattr(mod, "SK_WORKTREE", str(wt))
    assert mod.host_busy("shop", lambda *a, **k: (1, "")) == "", "neither file exists: nothing to wait for"
    lock.write_text("")
    wt.write_text("")
    calls = []

    def probe(cmd, timeout=60):
        calls.append(cmd)
        return 1, ""
    assert "holds the host" in mod.host_busy("shop", probe) and calls == [["flock", "-n", "-x", str(lock), "true"]]
    assert "e2e run holds shop's containers (tree-1)" in mod.host_busy(
        "shop", lambda cmd, timeout=60: (0, "") if cmd[0] == "flock" else (0, "tree-1\n"))
    assert mod.host_busy("shop", lambda cmd, timeout=60: (0, "") if cmd[0] == "flock" else (1, "")) == ""


def _step(mod, found, record, repair, busy="", now=10_000, signature="s1"):
    return mod.drift_step("shop", found, signature, record, now, busy, repair)


DRIFT = {"composer": ["foundation/backend is locked at dev-main but not installed"]}


def test_drift_is_repaired_once_and_told_once_and_a_tree_in_step_clears_the_record():
    mod, ran = _guard(), []

    def repair(app):
        ran.append(app)
        return True, "restarted: app queue"
    message, record = _step(mod, DRIFT, {}, repair)
    assert ran == ["shop"] and "Refreshed from the locks (install, never update)" in message and "foundation/backend" in message
    assert record["ok"] is True and record["told"] is False
    assert _step(mod, {}, record, repair) == (None, {})                      # the next tick finds it in step: record gone
    assert ran == ["shop"]


def test_a_repair_that_leaves_the_drift_standing_is_told_once_and_not_run_again_until_the_lock_changes():
    mod, ran = _guard(), []
    repair = lambda app: (ran.append(app) or True, "")                     # noqa: E731
    _, record = _step(mod, DRIFT, {}, repair)
    message, record = _step(mod, DRIFT, record, repair, now=10_300)
    assert "still differ" in message and "will not run again until a lock changes" in message
    assert _step(mod, DRIFT, record, repair, now=99_999) == (None, record) and ran == ["shop"]
    message, record = _step(mod, DRIFT, record, repair, now=100_000, signature="s2")      # the lock moved: a new state
    assert ran == ["shop", "shop"] and message


def test_a_failed_repair_is_told_once_retried_after_an_hour_and_never_restarts_anything():
    mod, ran = _guard(), []

    def repair(app):
        ran.append(app)
        return False, "composer.lock was changed by composer and has been put back"
    message, record = _step(mod, DRIFT, {}, repair)
    assert "refresh failed" in message and "Nothing was restarted" in message and "sk-run refresh-deps shop --restart" in message
    assert _step(mod, DRIFT, record, repair, now=10_000 + 600) == (None, record) and len(ran) == 1, "not again within the hour"
    message, record = _step(mod, DRIFT, record, repair, now=10_000 + 3700)
    assert message is None and len(ran) == 2, "retried silently: the same lock failed the same way and said so"


def test_npm_drift_alone_is_told_once_per_lock_and_never_repaired_by_the_guard():
    mod, ran = _guard(), []
    npm = {"npm": ["vue is installed at 3.3.0, locked at 3.4.0"]}
    message, record = _step(mod, npm, {}, lambda a: ran.append(a))
    assert ran == [] and "Not refreshed automatically" in message and "sk-run refresh-deps shop --npm --restart" in message
    assert _step(mod, npm, record, lambda a: ran.append(a), now=99_999) == (None, record) and ran == []
    assert _step(mod, npm, record, lambda a: ran.append(a), signature="s2")[0], "a new lock is a new notice"
    mixed = dict(DRIFT, **npm)
    message, _ = _step(mod, mixed, {}, lambda a: (ran.append(a) or True, "restarted"))
    assert ran == ["shop"] and "foundation/backend" in message and "vue" not in message, "composer is repaired and told; npm is not part of it"


def test_nothing_is_repaired_while_the_host_is_busy_and_the_next_tick_tries_again():
    mod, ran = _guard(), []
    message, record = _step(mod, DRIFT, {}, lambda a: ran.append(a), busy="a test run or a build holds the host")
    assert (message, record, ran) == (None, {}, [])
    assert _step(mod, DRIFT, record, lambda a: (ran.append(a) or True, ""))[0] and ran == ["shop"]


# --- the whole pass, on a scratch host ----------------------------------------------------------------------

class Host:
    """A fake app host: one application whose lock moved, and containers whose restart counts the test sets."""

    def __init__(self, tmp_path, mod):
        self.mod, self.counts, self.calls, self.told = mod, {"shop-queue-1": 0, "shop-db-1": 0}, [], []
        self.root, self.stacks = tmp_path / "projects", tmp_path / "stacks"
        os.makedirs(self.stacks / "shop")
        os.makedirs(self.stacks / "traefik")
        _put(self.stacks / "shop" / "docker-compose.yml", "services: {}\n")
        _put(self.stacks / "traefik" / "docker-compose.yml", "services: {}\n")
        self.tree = _composer_tree(tmp_path, {"foundation/backend": "dev-main"}, {"old/foundation": "dev-main"})
        self.repaired = False

    def run(self, cmd, timeout=60, env=None):
        self.calls.append((cmd, (env or {}).get("SSH_ORIGINAL_COMMAND")))
        if cmd[:3] == ["docker", "ps", "-a"]:
            return 0, "id1\nid2\n"
        if cmd[:2] == ["docker", "inspect"]:
            return 0, "".join("/%s|id-%s|%d|%s\n" % (n, n, c, "restarting" if "queue" in n else "running") for n, c in self.counts.items())
        if cmd[:2] == ["docker", "logs"]:
            return 0, "boot\nPHP Fatal error: Failed opening required 'x' DB_PASSWORD=hunter2hunter2\n"
        if cmd[0] == self.mod.SK_RUN:
            self.repaired = True
            _put(os.path.join(self.tree, "vendor", "composer", "installed.json"), {"packages": [{"name": "foundation/backend", "version": "dev-main"}]})
            return 0, "restarted: app queue\n---EXIT:0---\n"
        return 1, ""

    def notify(self, message, critical, kind):
        self.told.append((critical, kind, message))

    def tick(self, state, now):
        return self.mod.tick(str(self.root), state, now, self.notify, run_cmd=self.run, stacks_dir=str(self.stacks))


def test_one_pass_repairs_the_drift_and_watches_every_container_of_the_application(tmp_path, monkeypatch):
    mod = _guard()
    monkeypatch.setattr(mod, "HEAVY_LOCK", str(tmp_path / "none"))
    monkeypatch.setattr(mod, "SK_WORKTREE", str(tmp_path / "none"))
    host = Host(tmp_path, mod)
    state, wrong = host.tick({}, 1000)
    assert wrong == 1 and host.repaired
    assert [c[1] for c in host.calls if c[1]] == ["refresh-deps shop --restart --composer"]
    assert [(t[0], t[1]) for t in host.told] == [(False, "app-vendor-guard:drift:shop")]
    assert "foundation/backend" in host.told[0][2]
    state, wrong = host.tick(state, 1300)                         # in step now: nothing to repair, nothing to say
    assert wrong == 0 and len(host.told) == 1 and state["drift"] == {}


def test_a_restart_loop_is_one_critical_notice_with_the_container_and_a_scrubbed_last_line(tmp_path, monkeypatch):
    mod = _guard()
    monkeypatch.setattr(mod, "HEAVY_LOCK", str(tmp_path / "none"))
    monkeypatch.setattr(mod, "SK_WORKTREE", str(tmp_path / "none"))
    host = Host(tmp_path, mod)
    _put(os.path.join(host.tree, "vendor", "composer", "installed.json"), {"packages": [{"name": "foundation/backend", "version": "dev-main"}]})   # no drift
    state = {}
    for i, count in enumerate((100, 103, 107, 111, 116, 121)):
        host.counts["shop-queue-1"] = count
        state, _ = host.tick(state, 1000 + 300 * i)
    loops = [t for t in host.told if t[1].startswith("app-vendor-guard:loop:")]
    assert len(loops) == 1, "once per incident, not every tick"
    critical, kind, message = loops[0]
    assert critical is True and kind == "app-vendor-guard:loop:shop-queue-1"
    assert "container shop-queue-1 is restart-looping" in message and "PHP Fatal error: Failed opening required 'x'" in message
    assert "hunter2" not in message and "shop-db-1" not in message, "the database does not loop and is not named"
    assert not any(c[1] for c in host.calls), "no drift, so sk-run was never asked"


# --- the verb: refresh-deps <application> [--restart] -------------------------------------------------------

STUBS = r'''
deny() { echo "DENIED: $1" >&2; exit 2; }
log() { :; }
heavy_guard() { echo "heavy $*" >> "$CALLS"; }
is_application() { [ "${NOT_APP:-}" != yes ]; }
app_source() { echo "$TREE"; }
timeout() { shift; "$@"; }
STACKS="$TP/stacks"
app=shop
APP_VENDOR_GUARD="$TP/guard"
SK_WORKTREE_BIN="$TP/sk-worktree"
docker() {
  echo "$*" >> "$CALLS"
  case "$*" in
    *" composer install"*|*" npm ci"*)
      [ -z "${CHANGE_LOCK:-}" ] || echo changed >> "$TREE/$CHANGE_LOCK"
      return "${INSTALL_RC:-0}" ;;
  esac
  return "${RESTART_RC:-0}"
}
'''

GUARD_STUB = r'''#!/bin/bash
echo "$*" >> "$TP/guard.log"
case "$1" in
  drift) n=$(cat "$TP/n" 2>/dev/null || echo 0); echo $((n+1)) > "$TP/n"
         kind=""; [ "${3:-}" != --kind ] || kind="$4"
         set -- $GUARD_SEQ; shift $n 2>/dev/null; rc="${1:-0}"
         out="$(cat "$TP/drift.txt")"; [ -z "$kind" ] || out="$(printf '%s\n' "$out" | grep "^$kind:")"
         [ -n "$out" ] || rc=0
         [ "$rc" != 1 ] || printf '%s\n' "$out"
         exit "$rc" ;;
  services) cat "$TP/services.txt"; exit "${SERVICES_RC:-0}" ;;
esac
'''


def _verb(tmp_path, flags, seq="1 0", drift="composer: 1 package(s) differ from the lock: x is locked at 1 but not installed\n",
          services="app\nqueue\nweb\n", env=None):
    tree = tmp_path / "projects" / "shop"
    _put(tree / "composer.lock", "LOCK-A\n")
    _put(tree / "package-lock.json", "NPM-LOCK\n")
    _put(tmp_path / "stacks" / "shop" / "docker-compose.yml", "services: {}\n")
    _put(tmp_path / "drift.txt", drift)
    _put(tmp_path / "services.txt", services)
    _put(tmp_path / "guard", GUARD_STUB)
    os.chmod(str(tmp_path / "guard"), 0o755)
    tools = skrun_src.lib("tools")
    deps = skrun_src.lib("deps")
    lock_sha = tools[tools.index("lock_sha() {"):tools.index("# A LIBRARY that by convention does not commit its lock")]
    func = "refresh_app_deps() {" + deps.split("refresh_app_deps() {", 1)[1]
    script = tmp_path / "run.sh"
    script.write_text(STUBS + lock_sha + func + '\nrefresh_app_deps %s\n' % flags)
    full = dict(os.environ, TP=str(tmp_path), TREE=str(tree), CALLS=str(tmp_path / "calls.log"), GUARD_SEQ=seq, **(env or {}))
    got = subprocess.run(["bash", str(script)], env=full, capture_output=True, text=True)
    calls = (tmp_path / "calls.log").read_text().splitlines() if (tmp_path / "calls.log").exists() else []
    return got, calls, tree


bash_only = pytest.mark.skipif(sys.platform.startswith("win"), reason="runs sk-run's functions under bash on Linux")


@bash_only
def test_an_application_in_step_with_its_locks_is_a_no_op(tmp_path):
    got, calls, _ = _verb(tmp_path, "--restart", seq="0")
    assert got.returncode == 0 and "nothing to refresh" in got.stdout and "---EXIT:0---" in got.stdout
    assert calls == [], "no install, no heavy queue, and with --restart no restart either: the flag is 'and restart'"


@bash_only
def test_the_command_shape_composer_install_from_the_lock_in_the_stacks_own_app_service_then_restart_only_the_tree_services(tmp_path):
    got, calls, _ = _verb(tmp_path, "--restart")
    assert got.returncode == 0 and "---EXIT:0---" in got.stdout and "restarted: app queue web" in got.stdout, got.stderr
    stack = "compose -f %s/stacks/shop/docker-compose.yml" % tmp_path
    assert calls == ["heavy -x",
                     "%s run --rm --no-deps -T -e COMPOSER_ALLOW_SUPERUSER=1 -e COMPOSER_NO_INTERACTION=1 app composer install --no-interaction --no-progress" % stack,
                     "%s restart app queue web" % stack]
    assert not any(" update" in c for c in calls), "install from the lock, never update"
    assert not any(" db" in c or "mailpit" in c for c in calls)


@bash_only
def test_without_the_flag_the_packages_are_refreshed_and_nothing_is_restarted(tmp_path):
    got, calls, _ = _verb(tmp_path, "")
    assert "---EXIT:0---" in got.stdout and len(calls) == 2 and "restart" not in " ".join(calls)


@bash_only
def test_npm_drift_is_npm_ci_after_composer_and_each_kind_only_when_it_drifted(tmp_path):
    both = "composer: 1 package(s) differ from the lock: a\nnpm: 2 package(s) differ from the lock: b\n"
    got, calls, _ = _verb(tmp_path, "", drift=both)
    assert [c.split(" app ", 1)[1] for c in calls if " run " in c] == ["composer install --no-interaction --no-progress", "npm ci --no-audit --fund=false"]
    got, calls, _ = _verb(tmp_path / "npm-only", "", drift="npm: 1 package(s) differ from the lock: b\n")
    assert [c.split(" app ", 1)[1] for c in calls if " run " in c] == ["npm ci --no-audit --fund=false"]


@bash_only
def test_a_kind_flag_limits_the_comparison_and_the_install_to_that_kind(tmp_path):
    both = "composer: 1 package(s) differ from the lock: a\nnpm: 2 package(s) differ from the lock: b\n"
    got, calls, _ = _verb(tmp_path, "--restart --composer", drift=both)
    assert [c.split(" app ", 1)[1] for c in calls if " run " in c] == ["composer install --no-interaction --no-progress"]
    assert (tmp_path / "guard.log").read_text().splitlines() == [
        "drift shop --kind composer", "services shop", "drift shop --kind composer"], "the same comparison before and after, and the services"
    got, calls, _ = _verb(tmp_path / "npm-only", "--npm", drift=both)
    assert [c.split(" app ", 1)[1] for c in calls if " run " in c] == ["npm ci --no-audit --fund=false"]
    got, calls, _ = _verb(tmp_path / "x", "--npm", drift="composer: 1 package(s) differ from the lock: a\n")
    assert "nothing to refresh" in got.stdout and calls == [], "a kind that did not drift is a no-op"
    got, calls, _ = _verb(tmp_path / "y", "--npm --composer", drift=both)
    assert got.returncode == 2 and "not both" in got.stderr and calls == []


@bash_only
def test_a_lock_that_the_install_changed_is_put_back_and_the_call_fails_without_a_restart(tmp_path):
    got, calls, tree = _verb(tmp_path, "--restart", env={"CHANGE_LOCK": "composer.lock"})
    assert "---EXIT:3---" in got.stdout and "has been put back" in got.stdout
    assert (tree / "composer.lock").read_text() == "LOCK-A\n"
    assert not any(" restart " in c for c in calls)


@bash_only
def test_a_failed_install_or_a_drift_that_survives_it_restarts_nothing(tmp_path):
    got, calls, _ = _verb(tmp_path, "--restart", env={"INSTALL_RC": "1"})
    assert "---EXIT:1---" in got.stdout and not any(" restart " in c for c in calls)
    got, calls, _ = _verb(tmp_path / "two", "--restart", seq="1 1")
    assert "still differs from its locks" in got.stdout and "---EXIT:1---" in got.stdout and not any(" restart " in c for c in calls)


@bash_only
def test_a_restart_that_fails_is_the_calls_failure(tmp_path):
    got, calls, _ = _verb(tmp_path, "--restart", env={"RESTART_RC": "1"})
    assert "---EXIT:1---" in got.stdout


@bash_only
def test_refusals_an_e2e_run_no_service_a_odd_service_name_and_a_non_application(tmp_path):
    _put(tmp_path / "sk-worktree", "#!/bin/sh\necho tree-1\nexit 0\n")
    os.chmod(str(tmp_path / "sk-worktree"), 0o755)
    got, calls, _ = _verb(tmp_path, "--restart")
    assert got.returncode == 2 and "an e2e run holds shop's containers (tree-1)" in got.stderr and calls == []
    got, calls, _ = _verb(tmp_path / "a", "--restart", services="")
    assert got.returncode == 2 and "nothing to restart" in got.stderr and calls == []
    got, calls, _ = _verb(tmp_path / "b", "--restart", services="app\nweb;rm\n")
    assert got.returncode == 2 and "unexpected character" in got.stderr and calls == []
    got, calls, _ = _verb(tmp_path / "c", "--restart", env={"NOT_APP": "yes"})
    assert got.returncode == 2 and "not an application" in got.stderr
    got, calls, _ = _verb(tmp_path / "d", "--restart", seq="2")
    assert got.returncode == 2 and "cannot compare" in got.stderr


def test_sk_run_dispatches_the_verb_and_takes_nothing_but_its_three_flags():
    sk = skrun_src.script()
    branch = sk.split("  refresh-deps)", 1)[1].split("  logs)", 1)[0]
    assert 'for rd_flag in "$arg" "$arg2"; do' in branch
    assert '""|--restart|--composer|--npm) : ;; *) deny "refresh-deps takes <project> [--restart] [--composer|--npm]" ;; esac' in branch
    assert 'is_component "$app" || refresh_app_deps "$arg" "$arg2"' in branch
    assert 'are for an application' in branch, "a library has no service that mounts its tree"
    assert branch.index("refresh_app_deps") < branch.index("tool_image_built"), "an application never reaches the library path"
    assert '[ "$verb" = "refresh-deps" ] || [ "$verb" = "suite" ] || [ "$verb" = "pack-check" ] || deny "too many arguments"' in sk, \
        "the verb takes a project and two flags"


# --- the unit, the table, the notice ------------------------------------------------------------------------

def test_the_guard_and_its_units_are_in_the_rig_ship_table_for_the_app_host():
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader("rig_ship_for_avg", os.path.join(REPO, "rig", "rig-ship"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    rs = importlib.util.module_from_spec(spec)
    loader.exec_module(rs)

    def target(path):
        res = rs.resolve("devtools-stacks/app-host-scripts/" + path)
        assert res.kind == "files", (path, res)
        return sorted((t.host, t.live, t.role) for t in res.targets)
    assert target("app-vendor-guard") == [("105", "/usr/local/bin/app-vendor-guard", "write")]
    assert target("app-vendor-guard.service") == [("105", "/etc/systemd/system/app-vendor-guard.service", "write")]
    assert target("app-vendor-guard.timer") == [("105", "/etc/systemd/system/app-vendor-guard.timer", "write")]


def test_the_timer_runs_every_five_minutes_and_the_service_tolerates_the_told_exit_status():
    base = os.path.join(REPO, "devtools-stacks", "app-host-scripts")
    timer = open(os.path.join(base, "app-vendor-guard.timer"), encoding="utf-8").read()
    service = open(os.path.join(base, "app-vendor-guard.service"), encoding="utf-8").read()
    assert "OnUnitActiveSec=5min" in timer and "WantedBy=timers.target" in timer
    assert "ExecStart=/usr/local/bin/app-vendor-guard" in service and "SuccessExitStatus=1" in service


def test_the_notice_goes_through_rig_notify_critical_for_a_loop_only(tmp_path, monkeypatch):
    mod = _guard()
    fake = tmp_path / "rig-notify"
    fake.write_text("")
    monkeypatch.setattr(mod, "NOTIFY", str(fake))
    sent = []
    monkeypatch.setattr(mod, "run", lambda cmd, timeout=60, env=None: (sent.append(cmd) or (0, "")))
    assert mod.send("a loop", critical=True, kind="app-vendor-guard:loop:x") and mod.send("drift", kind="app-vendor-guard:drift:x")
    assert sent[0] == [sys.executable, str(fake), "--urgent", "--quiet", "--no-hold", "--source", "app-vendor-guard", "--category", "infra",
                       "--kind", "app-vendor-guard:loop:x", "--severity", "critical", "a loop"]
    assert "--severity" not in sent[1] and sent[1][-1] == "drift"
    monkeypatch.setattr(mod, "NOTIFY", str(tmp_path / "absent"))
    assert mod.send("x") is False


def test_check_and_drift_report_what_differs_and_exit_one_only_on_drift(tmp_path, monkeypatch, capsys):
    mod = _guard()
    stacks = tmp_path / "stacks"
    for name in ("shop", "calm"):
        _put(stacks / name / "docker-compose.yml", "services: {}\n")
    tree = _composer_tree(tmp_path, {"foundation/backend": "dev-main"}, {"old/foundation": "dev-main"})        # projects/shop: drifted
    calm = tmp_path / "projects" / "calm"
    _put(calm / "composer.lock", {"packages": [{"name": "a/a", "version": "1"}]})
    _put(calm / "vendor" / "composer" / "installed.json", {"packages": [{"name": "a/a", "version": "1"}]})
    monkeypatch.setattr(mod, "STACKS_DIR", str(stacks))
    monkeypatch.setenv("APP_HOST_PROJECTS_ROOT", os.path.dirname(tree))
    assert mod.main(["drift", "shop"]) == 1
    assert capsys.readouterr().out.startswith("composer: 1 package(s) differ from the lock: foundation/backend is locked at dev-main but not installed")
    assert mod.main(["drift", "calm"]) == 0 and capsys.readouterr().out == ""
    assert mod.main(["drift", "shop", "--kind", "npm"]) == 0 and capsys.readouterr().out == "", "the kind filters"
    assert mod.main(["drift", "shop", "--kind", "composer"]) == 1 and "composer:" in capsys.readouterr().out
    assert mod.main(["check"]) == 1
    out = capsys.readouterr().out
    assert "shop" in out and "composer:" in out and "calm" in out and "in step with its locks" in out
    assert mod.main(["drift", "nope"]) == 2 and mod.main(["services"]) == 2
