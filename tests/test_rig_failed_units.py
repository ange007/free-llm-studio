# -*- coding: utf-8 -*-
"""rig-host-2026-10-03-a-failed-unit-on-devtools-tells-nobody: every rig unit tells the owner when it fails, once per incident,
and a unit that failed without telling is found by a sweep.

No host: the tool's systemctl/journalctl/notifier calls are replaced, except two end-to-end runs of the real script against shell
shims on PATH. rig-ship is loaded by path and only its table is read."""
import importlib.machinery
import importlib.util
import os
import stat
import subprocess
import sys

import pytest

import conftest

ROOT = conftest.REPO_ROOT
DS = os.path.join(ROOT, "devtools-stacks")
TOOL = os.path.join(DS, "host-scripts", "rig-failed-units")
SD = "/etc/systemd/system"
NOW = 1_000_000.0


def _load(path, name):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _read(*parts):
    with open(os.path.join(DS, *parts), encoding="utf-8") as fh:
        return fh.read()


@pytest.fixture
def rfu(tmp_path, monkeypatch):
    mod = _load(TOOL, "rig_failed_units_under_test")
    monkeypatch.setattr(mod, "STATE", str(tmp_path / "state" / "state.json"))
    monkeypatch.setattr(mod, "UNIT_DIR", str(tmp_path / "units"))
    monkeypatch.setattr(mod, "NOTIFIERS", ())
    mod.said = []
    mod.rc = 0
    mod.props = {}                      # unit -> {property: value}
    mod.failing = []                    # what `systemctl --failed` lists
    mod.timers = []                     # what `systemctl list-units --type=timer --state=active` lists
    mod.succeeded = set()               # units with a clean end logged since their notice

    def fake_say(argv):
        mod.said.append(argv)
        return mod.rc

    def fake_run(argv, timeout=20):
        if argv[:2] == ["systemctl", "list-units"]:
            return 0, "".join("%s loaded active elapsed Some timer\n" % t for t in mod.timers)
        if argv[:2] == ["systemctl", "--failed"]:
            return 0, "".join("● %s loaded failed failed Some unit\n" % u for u in mod.failing)
        if argv[:2] == ["systemctl", "show"]:
            unit = argv[2]
            wanted = [argv[i + 1] for i, a in enumerate(argv) if a == "-p"]
            return 0, "".join("%s=%s\n" % (p, mod.props.get(unit, {}).get(p, "")) for p in wanted)
        if argv[0] == "journalctl":
            return 0, "boom: api_key=abcdef123456 refused\n"
        return 0, ""

    monkeypatch.setattr(mod, "say", fake_say)
    monkeypatch.setattr(mod, "run", fake_run)
    monkeypatch.setattr(mod, "succeeded_since", lambda unit, since: unit in mod.succeeded)
    return mod


# ---- tell: once per incident ----------------------------------------------------------------------------------------

def test_the_first_failure_is_told_and_remembered(rfu):
    assert rfu.tell("rig-stale-holds.service", now=NOW) == 0
    assert len(rfu.said) == 1
    argv = rfu.said[0]
    assert argv[0] == rfu.NOTIFY_BIN and "unit-failed:rig-stale-holds.service" in argv
    assert "rig-stale-holds.service failed" in argv[-1] or "unit rig-stale-holds.service failed" in argv[-1]
    assert rfu.load()["rig-stale-holds.service"]["told"] == NOW


def test_the_same_incident_is_not_told_twice_and_is_counted(rfu):
    rfu.tell("a.service", now=NOW)
    assert rfu.tell("a.service", now=NOW + 3600) == 0
    assert rfu.tell("a.service", now=NOW + 7200) == 0
    assert len(rfu.said) == 1
    row = rfu.load()["a.service"]
    assert row["held"] == 2 and row["last"] == NOW + 7200 and row["told"] == NOW


def test_a_success_ends_the_incident_so_the_next_failure_is_new(rfu):
    rfu.tell("a.service", now=NOW)
    rfu.succeeded.add("a.service")
    rfu.tell("a.service", now=NOW + 3600)
    assert len(rfu.said) == 2
    assert rfu.load()["a.service"]["n"] == 2


def test_a_day_without_a_success_is_told_again_as_a_reminder(rfu):
    rfu.tell("a.service", now=NOW)
    rfu.tell("a.service", now=NOW + rfu.REMIND - 1)
    assert len(rfu.said) == 1
    rfu.tell("a.service", now=NOW + rfu.REMIND + 1)
    assert len(rfu.said) == 2


def test_two_units_are_two_incidents(rfu):
    rfu.tell("a.service", now=NOW)
    rfu.tell("b.service", now=NOW + 1)
    rfu.tell("a.service", now=NOW + 2)
    assert [s[-1].split()[1] for s in rfu.said] == ["a.service", "b.service"]


def test_a_daemon_is_never_held_back(rfu):
    """An OOM kill of the gateway must be said every time it happens; rig-notify folds identical text itself."""
    rfu.props["litellm.service"] = {"Restart": "always"}
    for step in range(3):
        rfu.tell("litellm.service", now=NOW + step)
    assert len(rfu.said) == 3


def test_a_notice_that_could_not_be_recorded_is_tried_again_and_the_code_is_returned(rfu):
    rfu.rc = 1
    assert rfu.tell("a.service", now=NOW) == 1
    assert "a.service" not in rfu.load()
    rfu.rc = 0
    assert rfu.tell("a.service", now=NOW + 60) == 0
    assert len(rfu.said) == 2 and "a.service" in rfu.load()


def test_a_recorded_notice_with_a_failed_telegram_leg_counts_as_told(rfu):
    rfu.rc = 3
    assert rfu.tell("a.service", now=NOW) == 3
    assert "a.service" in rfu.load()


def test_the_hosts_own_notifier_is_used_when_it_exists(rfu, tmp_path, monkeypatch):
    own = tmp_path / "rig-unit-failed"
    own.write_text("#!/bin/sh\n", encoding="utf-8")
    own.chmod(0o755)
    monkeypatch.setattr(rfu, "NOTIFIERS", ("/nonexistent/first", str(own)))
    rfu.tell("model-health.service", now=NOW)
    assert rfu.said == [[str(own), "model-health.service"]]


def test_the_composed_text_names_unit_host_and_result_and_hides_keys(rfu):
    rfu.props["a.service"] = {"Result": "exit-code", "ExecMainStatus": "1"}
    text = rfu.compose("a.service")
    assert "unit a.service failed on" in text and "Result=exit-code" in text and "status=1" in text
    assert "abcdef123456" not in text and "<redacted>" in text


def test_a_broken_state_file_does_not_stop_the_notice(rfu):
    os.makedirs(os.path.dirname(rfu.STATE), exist_ok=True)
    with open(rfu.STATE, "w", encoding="utf-8") as fh:
        fh.write("{not json")
    assert rfu.tell("a.service", now=NOW) == 0
    assert len(rfu.said) == 1


# ---- sweep: failed now, told nobody ----------------------------------------------------------------------------------

def _failed_for(rfu, unit, seconds, mono=50000.0):
    rfu.props.setdefault(unit, {})["StateChangeTimestampMonotonic"] = str(int((mono - seconds) * 1e6))
    rfu.props[unit]["Result"] = "exit-code"
    rfu.failing.append(unit)


def test_a_failed_unit_nobody_was_told_about_is_reported_once_in_one_notice(rfu):
    _failed_for(rfu, "rig-stale-holds.service", 7200)
    _failed_for(rfu, "sk-mem.service", 900)
    assert rfu.sweep(now=NOW, mono=50000.0) == 0
    assert len(rfu.said) == 1
    text = rfu.said[0][-1]
    assert "2 unit(s)" in text and "rig-stale-holds.service" in text and "sk-mem.service" in text
    assert rfu.said[0][:5] == [rfu.NOTIFY_BIN, "--source", "rig-failed-units", "--kind", "failed-unreported"]
    rfu.sweep(now=NOW + 600, mono=50600.0)
    assert len(rfu.said) == 1                                        # the second pass has nothing new


def test_a_unit_that_failed_a_moment_ago_still_has_its_own_notice_on_the_way(rfu):
    _failed_for(rfu, "a.service", 60)
    rfu.sweep(now=NOW, mono=50000.0)
    assert rfu.said == []


def test_a_unit_that_tell_saw_is_not_reported_by_the_sweep(rfu):
    _failed_for(rfu, "a.service", 1000)
    rfu.tell("a.service", now=NOW - 990)                              # told 10 s after it failed
    rfu.said.clear()
    rfu.sweep(now=NOW, mono=50000.0)
    assert rfu.said == []


def test_a_failure_held_back_as_the_same_incident_is_not_reported_either(rfu):
    rfu.tell("a.service", now=NOW - 5000)
    rfu.tell("a.service", now=NOW - 400)                              # a later failure of the incident, held back
    rfu.said.clear()
    _failed_for(rfu, "a.service", 450)
    rfu.sweep(now=NOW, mono=50000.0)
    assert rfu.said == []


def test_a_failure_newer_than_the_last_notice_that_tell_never_saw_is_reported(rfu):
    rfu.tell("a.service", now=NOW - 5000)
    rfu.said.clear()
    _failed_for(rfu, "a.service", 1000)                               # failed after the notice, and tell never ran for it
    rfu.sweep(now=NOW, mono=50000.0)
    assert len(rfu.said) == 1


def test_a_sweep_that_cannot_say_it_keeps_the_unit_unreported_and_returns_the_code(rfu):
    _failed_for(rfu, "a.service", 3000)
    rfu.rc = 1
    assert rfu.sweep(now=NOW, mono=50000.0) == 1
    assert "a.service" not in rfu.load()
    rfu.rc = 0
    rfu.sweep(now=NOW + 600, mono=50600.0)
    assert len(rfu.said) == 2 and "a.service" in rfu.load()


def test_dry_run_says_and_writes_nothing(rfu, capsys):
    _failed_for(rfu, "a.service", 3000)
    rfu.sweep(dry=True, now=NOW, mono=50000.0)
    assert rfu.said == [] and rfu.load() == {}
    assert "a.service" in capsys.readouterr().out


def test_an_incident_that_ended_is_forgotten_by_the_sweep(rfu):
    rfu.tell("a.service", now=NOW - 3600)
    rfu.succeeded.add("a.service")                                    # ran clean since, and is not failed now
    rfu.sweep(now=NOW, mono=50000.0)
    assert "a.service" not in rfu.load()
    rfu.tell("b.service", now=NOW - 3600)                             # not failed now, no success logged: still in flux
    rfu.sweep(now=NOW, mono=50000.0)
    assert "b.service" in rfu.load()


def test_a_unit_that_stays_failed_keeps_its_row_so_it_is_not_reported_again(rfu):
    _failed_for(rfu, "a.service", 3000)
    rfu.sweep(now=NOW, mono=50000.0)
    for step in range(1, 4):
        rfu.sweep(now=NOW + step * rfu.REMIND, mono=50000.0 + step * rfu.REMIND)
    assert len(rfu.said) == 1


# ---- sweep: a timer that will never run again is a failed unit that told nobody -----------------------------------------
# rig-host-2026-10-25-a-timer-restarted-mid-uptime-never-fires-again: restarted mid-uptime with only OnBootSec= + OnUnitActiveSec=, a timer
# sits at SubState=elapsed with no next elapse for hours and nothing says so.

def _timer(rfu, name, since=7200, mono=50000.0, enabled="enabled", sub="elapsed", realtime="", monotonic="infinity",
           trigger="{ OnBootUSec=5min ; next_elapse=0 } { OnUnitActiveUSec=30min ; next_elapse=0 }"):
    rfu.timers.append(name)
    rfu.props[name] = {"UnitFileState": enabled, "SubState": sub, "NextElapseUSecRealtime": realtime,
                       "NextElapseUSecMonotonic": monotonic, "TimersMonotonic": trigger,
                       "StateChangeTimestampMonotonic": str(int((mono - since) * 1e6))}


def test_an_enabled_active_timer_with_no_next_elapse_is_stalled(rfu):
    _timer(rfu, "rig-hv-pull.timer")
    assert rfu.stalled_timers() == ["rig-hv-pull.timer"]


@pytest.mark.parametrize("change", [
    {"realtime": "Sun 2026-10-25 21:51:23 EET"},                  # a calendar point is ahead
    {"monotonic": "4d 4h 37min 20.373127s"},                      # a monotonic point is ahead
    {"sub": "running"},                                           # its service is running now: the next point is set when it ends
    {"enabled": "disabled"},                                      # nobody wants it to run
    {"enabled": ""},                                              # a transient timer (systemd-run --on-active): a one-shot by design
    {"trigger": "{ OnBootUSec=5min ; next_elapse=0 }"},           # a one-shot that has run is finished, not stalled
], ids=["calendar-ahead", "monotonic-ahead", "running", "disabled", "transient", "one-shot-finished"])
def test_a_timer_that_is_not_stuck_is_not_named(rfu, change):
    _timer(rfu, "a.timer", **change)
    assert rfu.stalled_timers() == []


def test_a_timer_with_a_zero_or_missing_next_elapse_counts_as_having_none(rfu):
    _timer(rfu, "a.timer", monotonic="0")
    _timer(rfu, "b.timer", monotonic="")
    _timer(rfu, "c.timer", monotonic="n/a")
    assert rfu.stalled_timers() == ["a.timer", "b.timer", "c.timer"]


def test_a_stalled_timer_is_reported_in_the_one_notice_with_the_failed_units_and_only_once(rfu):
    _failed_for(rfu, "sk-mem.service", 900)
    _timer(rfu, "rig-hv-pull.timer", since=18000)
    assert rfu.sweep(now=NOW, mono=50000.0) == 0
    assert len(rfu.said) == 1                                         # one notice, not one per kind
    argv = rfu.said[0]
    assert argv[:5] == [rfu.NOTIFY_BIN, "--source", "rig-failed-units", "--kind", "failed-unreported"]
    text = argv[-1]
    assert "2 unit(s)" in text and "failed or stalled" in text and "sk-mem.service" in text
    assert "rig-hv-pull.timer (timer stalled: no next run, for 5.0 h)" in text
    assert "systemctl start <its .service>" in text
    assert rfu.load()["rig-hv-pull.timer"]["by"] == "sweep"
    rfu.sweep(now=NOW + 600, mono=50600.0)
    assert len(rfu.said) == 1                                         # still stalled, already told


def test_a_stalled_timer_alone_is_reported_and_a_failed_unit_alone_keeps_its_old_text(rfu):
    _timer(rfu, "rig-hv-pull.timer")
    rfu.sweep(now=NOW, mono=50000.0)
    assert len(rfu.said) == 1 and "1 unit(s)" in rfu.said[0][-1] and "stalled" in rfu.said[0][-1]
    rfu.said.clear()
    rfu.timers.clear()
    _failed_for(rfu, "x.service", 3000)
    rfu.sweep(now=NOW + 99999, mono=150000.0)
    assert "are failed and sent no notice" in rfu.said[0][-1] and "stalled" not in rfu.said[0][-1]


def test_a_timer_that_stalled_just_now_gets_the_grace_a_failed_unit_gets(rfu):
    _timer(rfu, "a.timer", since=60)
    rfu.sweep(now=NOW, mono=50000.0)
    assert rfu.said == []


def test_a_timer_that_recovers_and_stalls_again_is_reported_again(rfu):
    _timer(rfu, "a.timer", since=7200)
    rfu.sweep(now=NOW, mono=50000.0)
    rfu.timers.clear()                                                # started by hand: it has a next elapse
    rfu.succeeded.add("a.timer")
    rfu.sweep(now=NOW + 600, mono=50600.0)
    assert "a.timer" not in rfu.load()                                # the incident is over, forgotten
    _timer(rfu, "a.timer", since=7200, mono=60000.0)
    rfu.sweep(now=NOW + 10000, mono=60000.0)
    assert len(rfu.said) == 2


def test_the_sweep_counts_stalled_timers_in_its_first_line(rfu, capsys):
    _timer(rfu, "a.timer")
    rfu.sweep(dry=True, now=NOW, mono=50000.0)
    assert "failed now: 0; stalled timers: 1; failed with no notice: 1" in capsys.readouterr().out
    assert rfu.said == [] and rfu.load() == {}


# ---- coverage and wire ------------------------------------------------------------------------------------------------

def _units(rfu, tmp_path, files):
    d = tmp_path / "units"
    d.mkdir(exist_ok=True)
    for name, body in files.items():
        (d / name).write_text(body, encoding="utf-8")
    return d


def test_a_rig_service_is_a_regular_file_that_runs_something_the_rig_installed(rfu, tmp_path):
    d = _units(rfu, tmp_path, {
        "rig-backup-stale-check.service": "[Service]\nExecStart=/usr/local/bin/rig-backup-stale-check\n",
        "sk-mem.service": "[Service]\nExecStart=/bin/sh -c '/usr/local/bin/sk-mem'\n",
        "smartd.service": "[Service]\nExecStart=/usr/sbin/smartd -n\n",
        "rig-notify@.service": "[Service]\nExecStart=/usr/local/bin/rig-failed-units tell %i\n",
        "notes.txt": "ExecStart=/usr/local/bin/x\n",
    })
    os.symlink(str(d / "smartd.service"), str(d / "alias.service"))
    os.symlink("/usr/local/bin/anything", str(d / "linked.service"))
    assert rfu.service_files() == ["rig-backup-stale-check.service", "sk-mem.service"]


def test_coverage_lists_the_units_with_no_hook_and_strict_fails_on_them(rfu, tmp_path, capsys):
    _units(rfu, tmp_path, {"a.service": "[Service]\nExecStart=/usr/local/bin/a\n",
                           "b.service": "[Service]\nExecStart=/usr/local/bin/b\n"})
    rfu.props["a.service"] = {"OnFailure": "rig-notify@a.service"}
    assert rfu.coverage() == 0
    out = capsys.readouterr().out
    assert "no hook: b.service" in out and "no hook: a.service" not in out
    assert rfu.coverage(strict=True) == 1


def test_wire_lays_the_shipped_bytes_on_the_unit_that_has_none_and_is_idempotent(rfu, tmp_path):
    d = _units(rfu, tmp_path, {"a.service": "[Service]\nExecStart=/usr/local/bin/a\n",
                               "b.service": "[Service]\nExecStart=/usr/local/bin/b\n"})
    rfu.props["a.service"] = {"OnFailure": "rig-notify@a.service"}
    rfu.wire(dry=True)
    assert not (d / "b.service.d").exists()
    rfu.wire()
    assert (d / "b.service.d" / "10-rig-onfailure.conf").read_text(encoding="utf-8") == _read(
        "systemd", "rig-dropins", "rig-onfailure.conf")
    assert not (d / "a.service.d").exists()
    # once the manager reports the hook, a second run writes nothing
    rfu.props["b.service"] = {"OnFailure": "rig-notify@b.service"}
    before = os.path.getmtime(str(d / "b.service.d" / "10-rig-onfailure.conf"))
    rfu.wire()
    assert os.path.getmtime(str(d / "b.service.d" / "10-rig-onfailure.conf")) == before


# ---- the units and the files rig-ship lays -----------------------------------------------------------------------------

def test_the_two_notify_templates_are_one_file_and_run_the_incident_gate():
    a, b = _read("systemd", "rig-notify@.service"), _read("litellm", "rig-notify@.service")
    assert a == b
    assert "ExecStart=/usr/local/bin/rig-failed-units tell %i" in a
    assert "TimeoutStartSec=200" in a


def test_the_sweep_unit_runs_the_sweep_every_ten_minutes():
    assert "ExecStart=/usr/local/bin/rig-failed-units sweep" in _read("systemd", "rig-failed-units.service")
    timer = _read("systemd", "rig-failed-units.timer")
    assert "OnUnitActiveSec=10min" in timer and "WantedBy=timers.target" in timer


def test_the_shared_dropin_is_the_one_line_hook_and_the_tool_writes_the_same_bytes():
    text = _read("systemd", "rig-dropins", "rig-onfailure.conf")
    assert text == "[Unit]\nOnFailure=rig-notify@%n.service\n"
    assert _load(TOOL, "rig_failed_units_bytes").DROPIN == text


@pytest.fixture(scope="module")
def ship():
    return _load(os.path.join(ROOT, "rig", "rig-ship"), "rig_ship_failed_units")


def test_rig_ship_lays_the_hook_on_every_service_of_every_host_from_its_own_tables(ship):
    res = ship.resolve(ship.ONFAILURE_SHARED)
    assert res.kind == "files"
    got = {(t.host, t.live) for t in res.targets}
    assert len(got) == len(res.targets)                                   # once per (host, unit)
    expected = set()
    for hosts in ship.TARGET_LISTS.values():
        for host, block in hosts.items():
            for name in block.split():
                if name.endswith(".service") and name not in ship.ONFAILURE_EXEMPT:
                    expected.add((host, "%s/%s.d/10-rig-onfailure.conf" % (SD, name)))
    assert got == expected and len(got) > 80
    for host, unit in (("104", "rig-stale-holds.service"), ("109", "goal-watch-job@.service"),
                       ("105", "rig-backup-offsite-watch.service"), ("serv1", "rig-storage-guard.service"),
                       ("109", "rig-autodispatch.service"), ("serv1", "rig-failed-units.service")):
        assert (host, "%s/%s.d/10-rig-onfailure.conf" % (SD, unit)) in got, (host, unit)
    assert all(t.role == "write" for t in res.targets)


def test_the_notifier_does_not_hook_itself_and_the_core_units_keep_their_own_files(ship):
    live = {t.live for t in ship.resolve(ship.ONFAILURE_SHARED).targets}
    assert not any("rig-notify@.service.d" in p for p in live)
    for unit in ship.ONFAILURE_DROPIN_UNITS:
        assert "%s/%s.service.d/10-rig-onfailure.conf" % (SD, unit) not in live
        own = ship.resolve("devtools-stacks/systemd/rig-dropins/%s.service.d/10-rig-onfailure.conf" % unit)
        assert own.kind == "files" and len(own.targets) == 1


def test_the_tool_its_units_and_the_templates_have_targets_on_every_host(ship):
    for host in ("serv1", "109", "104", "105"):
        assert ship.resolve("devtools-stacks/host-scripts/rig-failed-units").kind == "files"
        assert (host, "/usr/local/bin/rig-failed-units") in {(t.host, t.live) for t in
                                                             ship.resolve("devtools-stacks/host-scripts/rig-failed-units").targets}
        for unit in ("rig-failed-units.service", "rig-failed-units.timer"):
            assert (host, SD + "/" + unit) in {(t.host, t.live) for t in ship.resolve("devtools-stacks/systemd/" + unit).targets}
    gate = {(t.host, t.live) for t in ship.resolve("devtools-stacks/systemd/rig-notify@.service").targets}
    assert gate >= {("109", SD + "/rig-notify@.service"), ("serv1", SD + "/rig-notify@.service"), ("105", SD + "/rig-notify@.service")}
    assert {(t.host, t.live) for t in ship.resolve("devtools-stacks/litellm/rig-notify@.service").targets} == {
        ("104", SD + "/rig-notify@.service")}


# ---- the real script, end to end, against shims ------------------------------------------------------------------------

def _shim(path, body):
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _env(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    _shim(bindir / "systemctl", 'case "$*" in *"-p Restart"*) echo Restart=no;; *"-p Result"*) echo Result=exit-code;; esac\n')
    _shim(bindir / "journalctl", 'echo "failed: Bearer abcdef0123456789 rejected"\n')
    _shim(tmp_path / "notify", 'echo "$@" >> "$0.log"\n')
    env = dict(os.environ)
    env.update(PATH=str(bindir) + os.pathsep + env["PATH"], RIG_FAILED_UNITS_STATE=str(tmp_path / "st" / "state.json"),
               RIG_NOTIFY_BIN=str(tmp_path / "notify"), RIG_UNIT_NOTIFIER="/nonexistent/none")
    return env


def test_a_forced_failure_produces_one_notice_and_its_repeat_none(tmp_path):
    env = _env(tmp_path)
    for _ in range(2):
        done = subprocess.run([sys.executable, "-I", TOOL, "tell", "forced-test.service"], env=env, capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
    lines = (tmp_path / "notify.log").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert "--kind unit-failed:forced-test.service" in lines[0] and "unit forced-test.service failed on" in lines[0]
    assert "abcdef0123456789" not in lines[0]


def test_the_sweep_command_runs_and_says_nothing_when_nothing_is_failed(tmp_path):
    env = _env(tmp_path)
    _shim(tmp_path / "bin" / "systemctl", 'exit 0\n')
    done = subprocess.run([sys.executable, "-I", TOOL, "sweep"], env=env, capture_output=True, text=True)
    assert done.returncode == 0 and "failed now: 0" in done.stdout
    assert not (tmp_path / "notify.log").exists()


# ---- the report job that kept itself red --------------------------------------------------------------------------------

def test_rig_mirror_drift_exits_zero_after_reporting_and_one_only_when_strict(tmp_path):
    """It reports through rig-notify; also exiting 1 left the unit failed for as long as the repo lagged."""
    src = _read("host-scripts", "rig-mirror-drift").replace("/usr/local/bin/rig-notify", str(tmp_path / "notify"))
    script = tmp_path / "rig-mirror-drift"
    script.write_text(src, encoding="utf-8")
    (tmp_path / "root" / "free-llm-studio" / ".git").mkdir(parents=True)
    (tmp_path / "root" / "free-llm-studio" / "devtools-stacks" / "litellm").mkdir(parents=True)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _shim(bindir / "git", 'case "$*" in *" diff "*) echo devtools-stacks/litellm/model-plan;; esac\n')
    _shim(bindir / "curl", "exit 0\n")
    _shim(tmp_path / "notify", 'echo "$@" >> "$0.log"\n')
    env = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ["PATH"], PROJECTS_ROOT=str(tmp_path / "root"))
    plain = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)
    assert plain.returncode == 0, plain.stderr
    assert "the repo is behind the rig" in (tmp_path / "notify.log").read_text(encoding="utf-8")
    strict = subprocess.run(["bash", str(script), "--strict"], env=env, capture_output=True, text=True)
    assert strict.returncode == 1
