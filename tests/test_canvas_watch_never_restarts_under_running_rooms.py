"""rig-host-2026-09-30-canvas-watch-restarts-the-canvas-under-running-rooms.

Measured 2026-09-29 16:28:52 on 109: canvas-watch logged "123 хвилин тиші - це зависання" and restarted
agent-canvas while the conversation list answered in 0.00 s and rooms were running; every running room
was paused by it. The rule now: a restart needs proof the API is DOWN (N failed checks over M minutes,
kept across runs) - never a quiet event store while rooms run - and after a restart the resume pass of
canvas-lane-follow is started.
"""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import tempfile
import time

import conftest

PATH = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/canvas-watch"


def _load(tmp_path):
    return conftest._load_module_from_path(PATH, "canvas_watch", {"CANVAS_WATCH_STATE": str(tmp_path / "s.json")})


def test_rooms_running_and_a_healthy_api_never_restart_however_long_the_silence(tmp_path):
    mod = _load(tmp_path)
    action, reason = mod.decide(12.0, 123.0, True, ["5ef39913"], 0, 0.0)
    assert action == "wait"
    assert "5ef39913" in reason


def test_no_rooms_running_and_a_long_hang_still_restarts(tmp_path):
    mod = _load(tmp_path)
    assert mod.decide(12.0, 123.0, True, [], 0, 0.0)[0] == "restart"


def test_unknown_running_rooms_is_not_idle(tmp_path):
    mod = _load(tmp_path)
    assert mod.decide(30.0, 500.0, True, None, 0, 0.0)[0] == "wait"


def test_one_failed_check_is_not_an_outage_three_over_ten_minutes_is(tmp_path):
    mod = _load(tmp_path)
    assert mod.decide(1.0, 5.0, False, None, 1, 0.0)[0] == "wait"
    assert mod.decide(1.0, 5.0, False, None, 3, 5.0)[0] == "wait"           # enough checks, too short a span
    assert mod.decide(1.0, 5.0, False, None, 3, 30.0)[0] == "restart"
    assert mod.decide(1.0, 5.0, False, None, 2, 30.0)[0] == "wait"


def test_record_health_counts_consecutive_failures_and_a_success_resets(tmp_path):
    mod = _load(tmp_path)
    state = {}
    assert mod.record_health(state, False, now=1000.0) == (1, 0.0)
    fails, span = mod.record_health(state, False, now=1000.0 + 15 * 60)
    assert fails == 2 and round(span) == 15
    assert mod.record_health(state, True, now=5000.0) == (0, 0.0)


def _stub_main(mod, monkeypatch, api_ok, running, fails_before=0):
    calls = []
    monkeypatch.setattr(mod, "uptime_hours", lambda: 12.0)
    monkeypatch.setattr(mod, "newest_activity_minutes", lambda: 123.0)
    monkeypatch.setattr(mod, "list_latency", lambda: 0.0 if api_ok else None)
    monkeypatch.setattr(mod, "running_rooms", lambda: running)
    monkeypatch.setattr(mod, "enospc_lines", lambda *args: 0)       # its own tests are below
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)

    def fake_run(cmd, **kw):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    if fails_before:
        mod.save_state({"fails": fails_before, "first_fail": time.time() - 40 * 60})
    return calls


def test_main_leaves_a_canvas_with_running_rooms_alone(tmp_path, monkeypatch, capsys):
    mod = _load(tmp_path)
    calls = _stub_main(mod, monkeypatch, True, ["5ef39913"])
    assert mod.main() == 0
    assert calls == []
    assert "5ef39913" in capsys.readouterr().out


def test_main_restarts_a_dead_api_logs_rooms_and_starts_the_resume_pass(tmp_path, monkeypatch, capsys):
    mod = _load(tmp_path)
    calls = _stub_main(mod, monkeypatch, False, None, fails_before=2)
    assert mod.main() == 0
    assert ["docker", "restart", "agent-canvas"] in calls
    assert ["systemctl", "start", "--no-block", "canvas-lane-follow.service"] in calls
    assert calls.index(["docker", "restart", "agent-canvas"]) < calls.index(
        ["systemctl", "start", "--no-block", "canvas-lane-follow.service"])
    assert "перезапускаю" in capsys.readouterr().out
    assert mod.load_state().get("fails") == 0


def test_pre_fix_watch_restarted_under_running_rooms(tmp_path, monkeypatch):
    """Runs the pre-fix script (module-level code) with the incident's numbers: list healthy, rooms
    running, 123 minutes of silence -> it ran `docker restart`."""
    source = conftest.git_show("a459fb0:devtools-stacks/host-scripts/canvas-watch")
    store = tmp_path / "conv" / "c1" / "events"
    store.mkdir(parents=True)
    ev = store / "e.json"
    ev.write_text("{}")
    old = time.time() - 123 * 60
    os.utime(ev, (old, old))
    monkeypatch.setenv("CANVAS_STORE", str(tmp_path / "conv"))
    calls = []

    def fake_run(cmd, **kw):
        calls.append(list(cmd))
        out = "2026-09-29T04:28:00.0Z" if cmd[:2] == ["docker", "inspect"] else ""
        return subprocess.CompletedProcess(cmd, 0, out, "")

    class Resp:
        def read(self, n=-1):
            return b"{}"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Resp())
    path = os.path.join(tempfile.mkdtemp(), "canvas_watch_old.py")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(source)
    loader = importlib.machinery.SourceFileLoader("canvas_watch_old", path)
    spec = importlib.util.spec_from_loader("canvas_watch_old", loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules["canvas_watch_old"] = module
    spec.loader.exec_module(module)
    assert ["docker", "restart", "agent-canvas"] in calls


def _logs(mod, monkeypatch, text, notified):
    def fake_run(cmd, **kw):
        notified.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, text if cmd[0] == "docker" else "", "")

    monkeypatch.setattr(mod.subprocess, "run", fake_run)


def test_enospc_in_the_canvas_log_is_a_critical_notice(tmp_path, monkeypatch):
    """2026-10-04: 109's root hit 100% and every room call failed with ENOSPC for hours, unseen."""
    mod = _load(tmp_path)
    ran = []
    _logs(mod, monkeypatch, "ok\nOSError: [Errno 28] ENOSPC\nwrite failed: No space left on device\n", ran)
    mod.warn_enospc()
    notice = next(cmd for cmd in ran if cmd[0] == mod.RIG_NOTIFY)
    assert notice[notice.index("--severity") + 1] == "critical" and "canvas-enospc" in notice
    assert "2 log lines" in notice[-1]


def test_a_clean_or_unreadable_canvas_log_says_nothing(tmp_path, monkeypatch):
    mod = _load(tmp_path)
    ran = []
    _logs(mod, monkeypatch, "all fine\n", ran)
    mod.warn_enospc()
    assert all(cmd[0] == "docker" for cmd in ran)
    monkeypatch.setattr(mod.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError("no docker")))
    assert mod.enospc_lines() == 0
