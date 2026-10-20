"""rig-host-2026-10-03-canvas-watch-restarts-an-idle-canvas-every-15-minutes.

Measured on 109: after a restart the uptime was 0.3 h but the silence kept counting from before (137, 153, 169
min ...), so canvas-watch restarted agent-canvas every 15 minutes - 56 restarts since 2026-09-30, and each
bridge "Max retries" burst sits on one. Now silence counts from the later of the last event and the last start,
and an idle restart needs MIN_RESTART_GAP_HOURS since the previous start (one warning notice when it blocks).
"""
import subprocess

import conftest

PATH = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/canvas-watch"


def _load(tmp_path):
    return conftest._load_module_from_path(PATH, "canvas_watch", {"CANVAS_WATCH_STATE": str(tmp_path / "s.json")})


def test_a_fresh_container_is_not_restarted_for_silence_that_predates_it(tmp_path):
    mod = _load(tmp_path)
    # the incident: 0.3 h of uptime, 137 min of silence in the store
    assert mod.decide(0.3, 137.0, True, [], 0, 0.0)[0] == "wait"
    assert mod.decide(1.9, 400.0, True, [], 0, 0.0)[0] == "wait"       # silence counts from the start: 114 min < 120


def test_the_gap_blocks_with_its_own_reason_so_main_can_warn(tmp_path):
    mod = _load(tmp_path)
    action, reason = mod.decide(3.0, 500.0, True, [], 0, 0.0)
    assert action == "wait" and reason.startswith(mod.GAP_TAG)


def test_minimum_gap_blocks_even_a_real_silence_after_a_short_uptime(tmp_path):
    mod = _load(tmp_path)
    assert mod.decide(3.0, 500.0, True, [], 0, 0.0)[0] == "wait"        # silent 3 h, up 3 h < 6 h gap
    assert mod.decide(7.0, 500.0, True, [], 0, 0.0)[0] == "restart"     # up past the gap


def test_a_dead_api_is_not_held_back_by_the_gap(tmp_path):
    mod = _load(tmp_path)
    assert mod.decide(0.3, 5.0, False, None, 3, 30.0)[0] == "restart"


def test_warn_notice_is_sent_once_per_container_start(tmp_path, monkeypatch):
    mod = _load(tmp_path)
    calls = []
    monkeypatch.setattr(mod.subprocess, "run",
                        lambda cmd, **kw: calls.append(list(cmd)) or subprocess.CompletedProcess(cmd, 0, "", ""))
    state = {}
    assert mod.warn_gap_once(state, 0.3, "restart held back: x") is True
    assert mod.warn_gap_once(state, 0.3 + 1 / 60.0, "restart held back: x") is False   # same start, a minute later
    assert len(calls) == 1 and "--severity" in calls[0] and "warning" in calls[0]
    assert mod.warn_gap_once(state, 0.1, "restart held back: x") is True               # a new start
