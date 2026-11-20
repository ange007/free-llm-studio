"""A fix round of a room idle for hours reserves no lane (owner review of 2026-11-20/21).

Measured on CT 109 (rig-autodispatch journal, 22:04-22:10 UTC): "the panel says no place right now (fix_first) ... waiting for it (5d73fba7)" on every pass while 50
tasks were eligible. 5d73fba7 was paused by a handover at 08:23 and silent for 836 min; a late review (21:37) asked for changes, so the round "waited" and kept a lane
refused. A round of a room idle longer than `rooms.fix_hold_idle_h` still runs when a lane frees; it just keeps none.
"""
import conftest  # noqa: F401
from rigcore.common import places, settings

NOW = 1_000_000.0
H = 3600.0


def _rows():
    return [{"cid": "run1", "task": "t1", "projects": ["q"], "reviewer": False, "status": "running", "review_of": "", "holds": True, "lane": True},
            {"cid": "idle1", "task": "t2", "projects": ["q"], "reviewer": False, "status": "paused", "review_of": "", "holds": False, "lane": False},
            {"cid": "fresh1", "task": "t3", "projects": ["q"], "reviewer": False, "status": "paused", "review_of": "", "holds": False, "lane": False}]


def _waiting(*cids):
    return [{"cid": c, "task": "t-" + c, "projects": ["q"]} for c in cids]


def test_the_default_is_two_hours_and_zero_is_the_old_behaviour():
    item = settings.BY_KEY["rooms.fix_hold_idle_h"]
    assert item.default == 2 and 0 in range(int(item.min), int(item.max) + 1)
    waiting = _waiting("idle1")
    assert places.reserving(waiting, _rows(), lambda cid: NOW - 20 * H, 0, NOW) == waiting, "0: no limit"


def test_a_long_idle_room_keeps_no_lane_and_a_fresh_or_unknown_one_does():
    steps = {"idle1": NOW - 13.9 * H, "fresh1": NOW - 1.0 * H, "run1": NOW - 30 * H}
    waiting = _waiting("idle1", "fresh1", "run1", "ghost1")
    got = places.reserving(waiting, _rows(), steps.get, 2, NOW)
    assert [w["cid"] for w in got] == ["fresh1", "run1", "ghost1"], "a working room, a recent one and a room the rows do not know all reserve"
    assert [w["cid"] for w in places.reserving(_waiting("fresh1"), _rows(), lambda cid: None, 2, NOW)] == ["fresh1"], "an unreadable age keeps the lane (as `stale`)"


def test_the_lane_is_free_for_a_new_task_when_only_an_idle_round_waits():
    rows = _rows()
    waiting = _waiting("idle1")
    assert places.admit(rows, ["z"], "new", {}, 2, waiting=waiting)["code"] == "fix_first"       # before: one free lane, one round kept it
    kept = places.reserving(waiting, rows, lambda cid: NOW - 13.9 * H, 2, NOW)
    assert places.admit(rows, ["z"], "new", {}, 2, waiting=kept) is None
    assert places.admit(rows, ["w"], "t-idle1", {}, 2, replaces="idle1", waiting=kept) is None, "the round itself still starts when a lane is free"


def test_every_gate_applies_the_rule():
    import os
    root = conftest.REPO_ROOT
    for rel in ("devtools-stacks/rig-core/rigcore/admission.py", "devtools-stacks/rig-core/rigcore/panel/roomadmission.py",
                "devtools-stacks/host-scripts/rig-autodispatch"):
        text = open(os.path.join(root, rel), encoding="utf-8").read()
        assert "fix_rounds_that_reserve" in text or "_places.reserving" in text, rel
