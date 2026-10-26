"""goal-watch is killed by every studio-bridge restart (docs/TASKS/proposed/rig-bridge-2026-10-11-goal-watch-is-killed-
by-every-oh-telegram-restart.md): 39 of 54 failed passes on 109 were the `docker exec` killed (137) by a restart.

  - goal-watch-quiesce: the one helper every planned restart goes through - stops the timer, WAITS for a running
    pass, runs the command, starts the timer only if it was active;
  - goal-watch-run: the unit's ExecStart - a pass killed by a restart is a skipped pass, any other failure stays one;
  - the installer restarts the container only when something it imports changed.
The two scripts are driven with fake `docker`/`systemctl` executables (Linux only, like the rest of the host scripts).
"""
import os
import stat
import subprocess
import sys

import pytest

import conftest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOST = os.path.join(ROOT, "devtools-stacks", "host-scripts")
linux = pytest.mark.skipif(sys.platform == "win32", reason="fake docker/systemctl are shell scripts")

FAKE_DOCKER = """#!/bin/sh
d="$FAKE_DIR"
case "$1" in
  inspect)
    [ -s "$d/inspect" ] || exit 1
    head -n1 "$d/inspect"
    [ "$(wc -l < "$d/inspect")" -gt 1 ] && sed -i 1d "$d/inspect"
    exit 0 ;;
  exec) exit "$(cat "$d/exec_rc")" ;;
esac
"""
FAKE_SYSTEMCTL = """#!/bin/sh
d="$FAKE_DIR"
echo "$*" >> "$d/log"
case "$1" in
  is-active)
    if [ "$2" = goal-watch.timer ]; then cat "$d/timer"; exit 0; fi
    if [ -s "$d/svc" ]; then head -n1 "$d/svc"; sed -i 1d "$d/svc"; else echo inactive; fi
    exit 0 ;;
  stop)  echo inactive > "$d/timer" ;;
  start) echo active > "$d/timer" ;;
esac
"""


def _setup(tmp_path, inspect_lines, exec_rc="0", timer="active", svc=""):
    b = tmp_path / "bin"
    b.mkdir()
    for name, body in (("docker", FAKE_DOCKER), ("systemctl", FAKE_SYSTEMCTL)):
        (b / name).write_text(body)
        (b / name).chmod((b / name).stat().st_mode | stat.S_IXUSR)
    d = tmp_path / "fake"
    d.mkdir()
    (d / "inspect").write_text(inspect_lines)
    (d / "exec_rc").write_text(exec_rc)
    (d / "timer").write_text(timer + "\n")
    (d / "svc").write_text(svc)
    (d / "log").write_text("")
    return d


def _run(script, args, tmp_path):
    env = dict(os.environ, PATH="%s:%s" % (tmp_path / "bin", os.environ["PATH"]), FAKE_DIR=str(tmp_path / "fake"),
               GOAL_WATCH_START_WAIT="0", GOAL_WATCH_QUIESCE_POLL="0",
               GOAL_WATCH_QUIESCE_STATE=str(tmp_path / "state"))
    return subprocess.run([sys.executable, os.path.join(HOST, script), *args], capture_output=True, text=True, env=env)


@linux
def test_a_pass_killed_by_a_container_restart_is_a_skip(tmp_path):
    _setup(tmp_path, "true t1\ntrue t2\n", exec_rc="137")
    r = _run("goal-watch-run", [], tmp_path)
    assert r.returncode == 0, r.stderr
    assert "skipped" in r.stdout


@linux
def test_a_pass_that_fails_with_the_same_container_still_fails(tmp_path):
    _setup(tmp_path, "true t1\n", exec_rc="3")
    assert _run("goal-watch-run", [], tmp_path).returncode == 3


@linux
def test_a_pass_that_succeeds_is_zero(tmp_path):
    _setup(tmp_path, "true t1\n", exec_rc="0")
    assert _run("goal-watch-run", [], tmp_path).returncode == 0


@linux
def test_a_container_that_stays_down_is_a_real_failure(tmp_path):
    _setup(tmp_path, "false t1\n", exec_rc="0")
    assert _run("goal-watch-run", [], tmp_path).returncode == 1


@linux
def test_a_container_that_stops_during_the_pass_is_a_skip(tmp_path):
    _setup(tmp_path, "true t1\nfalse t1\n", exec_rc="137")
    assert _run("goal-watch-run", [], tmp_path).returncode == 0


@linux
def test_quiesce_stops_the_timer_waits_for_the_pass_runs_then_starts_the_timer(tmp_path):
    d = _setup(tmp_path, "true t1\n", svc="activating\nactivating\ninactive\n")
    marker = tmp_path / "ran"
    code = "import sys; open(%r, 'w').write(open(%r).read()); sys.exit(7)" % (str(marker), str(d / "log"))
    r = _run("goal-watch-quiesce", ["run", "--", sys.executable, "-c", code], tmp_path)
    assert r.returncode == 7                                   # the command's own code
    seen_by_command = marker.read_text().split("\n")
    assert "stop goal-watch.timer" in seen_by_command
    assert seen_by_command.count("is-active goal-watch.service") == 3   # it waited out the running pass
    assert "start goal-watch.timer" not in seen_by_command     # not before the command
    assert (d / "log").read_text().strip().endswith("start goal-watch.timer")


@linux
def test_quiesce_leaves_a_timer_the_operator_stopped_stopped(tmp_path):
    d = _setup(tmp_path, "true t1\n", timer="inactive")
    assert _run("goal-watch-quiesce", ["run", "--", "true"], tmp_path).returncode == 0
    log = (d / "log").read_text()
    assert "stop goal-watch.timer" not in log and "start goal-watch.timer" not in log


def test_the_unit_runs_through_the_wrapper():
    with open(os.path.join(ROOT, "devtools-stacks", "systemd", "goal-watch.service"), encoding="utf-8") as fh:
        assert "ExecStart=/usr/local/bin/goal-watch-run" in fh.read()


def test_the_installer_restarts_the_container_only_for_what_it_imports():
    mod = conftest.load_rigcore_install()
    old = {"files": {"__init__.py": "a", "canvas.py": "b", "panel/x.py": "c"}}
    same = {"files": dict(old["files"])}
    panel_only = {"files": dict(old["files"], **{"panel/x.py": "z"})}
    core = {"files": dict(old["files"], **{"canvas.py": "z"})}
    removed = {"files": {k: v for k, v in old["files"].items() if k != "canvas.py"}}
    assert mod.needs_container_restart(False, same, old) is False
    assert mod.needs_container_restart(False, panel_only, old) is False
    assert mod.needs_container_restart(False, core, old) is True
    assert mod.needs_container_restart(False, removed, old) is True
    assert mod.needs_container_restart(True, same, old) is True
    assert mod.needs_container_restart(False, same, None) is True
