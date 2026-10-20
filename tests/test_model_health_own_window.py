"""model-health judges each route over its own window (rig-model-2026-10-13-model-health-judges-each-route-over-its-own-window).

Measured 2026-10-12: one route had zero answers for ~10 h (~230 timeouts) and was logged "too little to decide on" 26 times, because the
fast window widened only until the *busiest* route had 12 attempts. Tier 1: the real script, `gather` and the stores replaced by fixtures.
"""
import os

import conftest

HEALTH = os.path.join(conftest.REPO_ROOT, "core", "litellm", "model-health")


def _entry(ok=0, broken=0, throttled=0):
    kinds = {}
    if broken:
        kinds["broken"] = broken
    if throttled:
        kinds["throttled"] = throttled
    return {"ok": ok, "kinds": kinds, "ceiling": 0, "answers": ok, "tiny": 0, "completion_sum": 0.0}


def _run(monkeypatch, tmp_path, by_window, day, capsys):
    mod = conftest._load_module_from_path(HEALTH, "model_health_own_window", {})
    written = []
    monkeypatch.setattr(mod, "baskets", lambda: ({}, {}))
    monkeypatch.setattr(mod, "purposes_from_log", lambda *a, **k: ({}, ""))
    monkeypatch.setattr(mod, "load_previous", lambda: {})
    monkeypatch.setattr(mod, "write_atomic", lambda payload: written.append(payload))
    monkeypatch.setattr(mod, "notify_purposes", lambda *_: None)
    monkeypatch.setattr(mod, "plan_still_has_heads", lambda: (True, ""))
    monkeypatch.setattr(mod, "gather", lambda minutes, *_: (
        (day if minutes == mod.SLOW_HOURS * 60 else by_window[minutes]), {"count": 0, "reasons": {}}, ""))
    monkeypatch.setattr("sys.argv", ["model-health"])
    assert mod.main() == 0
    return written[-1]["routes"], capsys.readouterr().out


BUSY = _entry(ok=40, broken=2)


def test_a_slow_failing_route_is_judged_on_its_own_wider_window_not_the_busiest_routes(monkeypatch, tmp_path, capsys):
    """30 min: busy route has 42 attempts (the old rule stopped here), the slow route has 3. In 360 min it has 20 timeouts, no answer."""
    slow = "p|slow"
    by_window = {30: {"p|busy": BUSY, slow: _entry(broken=3)},
                 120: {"p|busy": BUSY, slow: _entry(broken=8)},
                 360: {"p|busy": BUSY, slow: _entry(broken=20)}}
    day = {"p|busy": BUSY, slow: _entry(broken=20)}
    routes, out = _run(monkeypatch, tmp_path, by_window, day, capsys)
    assert routes[slow].get("rest_until"), out
    assert routes[slow]["window_minutes"] == 360
    assert routes["p|busy"]["window_minutes"] == 30 and not routes["p|busy"].get("rest_until")
    assert "too little" not in out


def test_a_route_with_no_answer_all_day_is_decided_on_the_day_when_even_six_hours_is_short(monkeypatch, tmp_path, capsys):
    slow = "p|slower"
    by_window = {30: {slow: _entry(broken=1)}, 120: {slow: _entry(broken=2)}, 360: {slow: _entry(broken=4)}}
    day = {slow: _entry(broken=30)}
    routes, out = _run(monkeypatch, tmp_path, by_window, day, capsys)
    assert routes[slow]["window_minutes"] == 24 * 60
    assert routes[slow].get("rest_until"), out


def test_the_day_does_not_stand_in_for_a_route_that_answers_sometimes_or_has_stopped_failing(monkeypatch, tmp_path, capsys):
    sometimes, stopped = "p|sometimes", "p|stopped"
    by_window = {30: {sometimes: _entry(broken=1), stopped: {}},
                 120: {sometimes: _entry(broken=2), stopped: {}},
                 360: {sometimes: _entry(broken=3), stopped: {}}}
    day = {sometimes: _entry(ok=1, broken=40), stopped: _entry(broken=40)}
    routes, out = _run(monkeypatch, tmp_path, by_window, day, capsys)
    assert not routes[sometimes].get("rest_until") and not routes[stopped].get("rest_until")
    assert routes[sometimes]["window_minutes"] == 360
    assert "p|sometimes: 3 broke of 3 in 360 min - too little to decide on" in out


def test_a_route_with_enough_attempts_in_the_first_window_keeps_it_and_the_old_rule(monkeypatch, tmp_path, capsys):
    mixed = "p|mixed"
    by_window = {30: {mixed: _entry(ok=10, broken=2)}, 120: {mixed: _entry(ok=30, broken=6)},
                 360: {mixed: _entry(ok=90, broken=20)}}
    routes, _ = _run(monkeypatch, tmp_path, by_window, {mixed: _entry(ok=90, broken=20)}, capsys)
    assert routes[mixed]["window_minutes"] == 30 and not routes[mixed].get("rest_until")
