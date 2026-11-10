# -*- coding: utf-8 -*-
"""rig/rig-ship holds a host's library-importing timers while that host's step writes scripts and installs the library release.

2026-11-10 06:41 UTC, ship d12cbf2c: canvas-lane-follow.timer fired after rig-ship wrote the new /usr/local/bin/canvas-lane-follow and before
`rig-core/install` re-pointed the rigcore symlink (`module 'rigcore.common.places' has no attribute 'RESUMABLE_STATES'`). The rule: a host
step that runs a library installer (rigcore on CT 109, modelplan on LXC 104) holds every active timer whose service runs a file naming
that library - read from the host's unit list - from before its first write until its installer is done, behind a dead-man.
"""
import os

from test_rig_ship import BASE_SHA, DS, NEW_SHA, rs
from test_rig_ship_hardening import IDLE, NEW, OLD, ScriptedTr, ShipGit, _bash, events, j, needs_posix, ship

RIGCORE_FILE = DS + "rig-core/rigcore/__init__.py"


def lib_git():
    """A 109 host script and the rigcore release change in one commit: the shape of the 06:41 failure."""
    blobs = {}
    for p in (IDLE, RIGCORE_FILE):
        blobs[(BASE_SHA, p)], blobs[(NEW_SHA, p)] = OLD, NEW
    return ShipGit([("M", IDLE), ("M", RIGCORE_FILE)], blobs)


def _first(tr, host, needle):
    at = [i for i, (h, s) in enumerate(tr.ran) if h == host and needle in s]
    assert at, "no %r on %s" % (needle, host)
    return at[0]


def test_the_hold_comes_before_the_first_write_and_ends_after_the_release_is_installed(monkeypatch, tmp_path):
    rc, tr = ship(monkeypatch, tmp_path, git=lib_git())
    assert rc == 0
    hold, write = _first(tr, "109", "echo HELD"), _first(tr, "109", "w() {")
    install, release = _first(tr, "109", "rig-core/install"), _first(tr, "109", "echo RELEASED")
    assert hold < write < install < release
    assert [e["timers"] for e in events(tmp_path, "timers_hold")] == [["lib-user.timer"]]
    assert [e["ok"] for e in events(tmp_path, "timers_release")] == [True]
    held = tr.ran[hold][1]
    assert "L=rigcore" in held and "rig-autodispatch.timer" in held        # the library is the installer's; dispatch keeps its own stop/start


def test_a_failed_installer_still_starts_the_held_timers(monkeypatch, tmp_path):
    class InstallFails(ScriptedTr):
        def run(self, host, script, stdin=None, timeout=0):
            if "rig-core/install" in script:
                self.ran.append((host, script))
                return 1, "install refused\n"
            return ScriptedTr.run(self, host, script, stdin, timeout)

    rc, tr = ship(monkeypatch, tmp_path, tr=InstallFails(), git=lib_git())
    assert rc == j.WRITE_FAILED
    assert _first(tr, "109", "rig-core/install") < _first(tr, "109", "echo RELEASED")
    assert [e["ok"] for e in events(tmp_path, "timers_release")] == [True]


def test_a_step_without_a_library_installer_holds_nothing(monkeypatch, tmp_path):
    rc, tr = ship(monkeypatch, tmp_path)                                     # review-server alone: plain writes, no release
    assert rc == 0 and not tr.scripts("echo HELD") and not events(tmp_path, "timers_hold")


def test_a_hold_that_cannot_arm_its_dead_man_lets_the_ship_go_on_unheld(monkeypatch, tmp_path):
    rc, tr = ship(monkeypatch, tmp_path, tr=ScriptedTr(hold=1, held="FAILED hold dead-man not armed\n"), git=lib_git())
    assert rc == 0 and not tr.scripts("echo RELEASED")
    assert [e["timers"] for e in events(tmp_path, "timers_hold")] == [None]


def test_parse_held():
    assert j.parse_held("HELD a.timer b.timer\n") == ["a.timer", "b.timer"]
    assert j.parse_held("HELD\n") == []
    assert j.parse_held("FAILED hold dead-man not armed\n") is None


def _fake_systemd(tmp_path):
    """systemctl with three active timers: one runs a script naming rigcore, one does not, and the dispatch timer (skipped)."""
    bindir, log = tmp_path / "bin", tmp_path / "calls.log"
    bindir.mkdir(parents=True)
    uses, plain = tmp_path / "uses-lib", tmp_path / "plain"
    uses.write_text("#!/usr/bin/env python3\nimport rigcore.common.places\n")
    plain.write_text("#!/bin/sh\necho hi\n")
    (bindir / "systemctl").write_text(
        "#!/bin/sh\necho \"systemctl $*\" >> %(log)s\nfor a; do last=$a; done\ncase \"$1\" in\n"
        "  list-units) printf 'a.timer loaded active waiting\\nb.timer loaded active waiting\\nrig-autodispatch.timer loaded active waiting\\n' ;;\n"
        "  show) case \"$last\" in a.timer) echo a.service;; b.timer) echo b.service;; rig-autodispatch.timer) echo rig-autodispatch.service;;\n"
        "        a.service) echo '{ path=/usr/bin/python3 ; argv[]=/usr/bin/python3 %(uses)s ; ignore_errors=no }';;\n"
        "        b.service) echo '{ path=%(plain)s ; argv[]=%(plain)s ; ignore_errors=no }';;\n"
        "        rig-autodispatch.service) echo '{ path=%(uses)s ; argv[]=%(uses)s }';; esac ;;\n"
        "  is-active) echo active ;;\nesac\nexit 0\n" % {"log": log, "uses": uses, "plain": plain})
    (bindir / "systemd-run").write_text("#!/bin/sh\necho \"systemd-run $*\" >> %s\nexit 0\n" % log)
    for name in ("systemctl", "systemd-run"):
        (bindir / name).chmod(0o755)
    return dict(os.environ, PATH="%s:%s" % (bindir, os.environ["PATH"])), log


@needs_posix
def test_the_hold_reads_the_unit_list_and_arms_its_dead_man_before_it_stops_anything(tmp_path):
    env, log = _fake_systemd(tmp_path)
    unit = j.hold_unit(NEW_SHA, "rigcore")
    rc, out = _bash(j.script_timers_hold("rigcore", unit, skip=(rs.AUTODISPATCH_TIMER,)), env)
    assert (rc, out) == (0, "HELD a.timer")
    calls = log.read_text().splitlines()
    arm = [i for i, c in enumerate(calls) if c.startswith("systemd-run")]
    stop = [i for i, c in enumerate(calls) if c.startswith("systemctl stop")]
    assert calls[arm[0]] == "systemd-run --quiet --on-active=30min --unit=%s systemctl start a.timer" % unit
    assert calls[stop[0]] == "systemctl stop a.timer" and arm[0] < stop[0]
    rc, out = _bash(j.script_timers_release(["a.timer"], unit), env)
    assert (rc, out) == (0, "RELEASED")
    assert "systemctl stop %s.timer" % unit in log.read_text().splitlines()

