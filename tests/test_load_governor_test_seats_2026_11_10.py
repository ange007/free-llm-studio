"""The load governor lowers CT 109's test seats under pressure (one a high reading, never under 1) and gives them back on release.

2026-11-10: the governor could hold dispatch and pause rooms, but the pytest runs beside them kept both seats: the count was a constant in
`rig/pt.py`. It is the setting `tests.seats` now, read by pt.py through `loadgov.seat_count`, which the governor's fresh state may lower.
"""
import importlib.util
import os

import conftest  # noqa: F401

import rigcore.common.loadgov as loadgov
import rigcore.common.settings as settings

HIGH, LOW = 20.0, 8.0
NOW = 1789000000.0
HOT = {"hosts": {"serv1": {"cpu": 30.0, "io": 1.0}}}
COOL = {"hosts": {"serv1": {"cpu": 2.0, "io": 1.0}}}
ROOMS = [{"cid": "a", "status": "running", "task": "t-a", "project": "p", "created": 1.0, "rank": 0}]


def _seats(monkeypatch, value=2):
    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key, project=None: value if key == "tests.seats" else real(key, project))


def _run(readings, mode="on", seats=2):
    state, said = {}, []
    at = NOW
    for one in readings:
        at += 60
        state, actions = loadgov.governor_step(state, one, ROOMS, mode, HIGH, LOW, at, seats=seats)
        for action, cid in actions:
            if mode == "on" or action in (loadgov.RESUME, loadgov.RELEASE) or (action == loadgov.SEATS and state.get(loadgov.SEATS)):
                state = loadgov.governor_applied(state, action, cid, True, at)
        said.append([a for a in actions if a[0] == loadgov.SEATS])
    return state, said


def test_two_high_readings_take_one_seat_and_never_go_under_one(monkeypatch):
    _seats(monkeypatch)
    state, said = _run([HOT, HOT, HOT, HOT])
    assert said == [[], [(loadgov.SEATS, "1")], [], []]
    assert state[loadgov.SEATS] == 1
    assert loadgov.seat_count(NOW + 300, dict(state, mode="on")) == 1


def test_the_seats_come_back_with_the_low_readings(monkeypatch):
    _seats(monkeypatch)
    state, said = _run([HOT, HOT, COOL, COOL, COOL])
    assert said[-1] == [(loadgov.SEATS, "2")]
    assert loadgov.SEATS not in state
    assert loadgov.seat_count(NOW + 400, dict(state, mode="on")) == 2


def test_shadow_only_says_it_and_a_stale_state_keeps_no_seat_away(monkeypatch):
    _seats(monkeypatch)
    state, said = _run([HOT, HOT, HOT], mode="shadow")
    assert said[1] == [(loadgov.SEATS, "1")] and loadgov.SEATS not in state
    assert loadgov.seat_count(NOW, {"mode": "on", loadgov.SEATS: 1}) == 1
    assert loadgov.seat_count(NOW, {"mode": "shadow", loadgov.SEATS: 1}) == 2
    assert loadgov.seat_count(NOW, {}) == 2


def test_one_seat_in_the_setting_is_never_cut_further(monkeypatch):
    _seats(monkeypatch, 1)
    _, said = _run([HOT, HOT, HOT], seats=1)
    assert said == [[], [], []]


def test_pt_takes_only_the_seats_it_is_given():
    spec = importlib.util.spec_from_file_location("pt_seats", os.path.join(conftest.REPO_ROOT, "rig", "pt.py"))
    pt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pt)
    assert pt.seat_names("affected", 1) == ["pt-seat-1"]
    assert pt.seat_names("narrow", 2) == ["pt-seat-1", "pt-seat-2"]
    assert pt.seat_names("full", 1) == ["suite-seat-1"]


def test_the_setting_is_in_the_registry_with_both_words():
    item = settings.BY_KEY["tests.seats"]
    assert item.default == 2 and item.min == 1
