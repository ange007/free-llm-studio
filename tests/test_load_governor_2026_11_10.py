"""rig-host-2026-11-10-a-load-governor-pauses-rooms-under-pressure-and-brings-them-back.

Measured 2026-11-09/10 (Proxmox RRD, PSI some): CT 109 at load 18-28 for hours, the panel timed out at 90 s, ships failed their post-check; the
hypervisor's CPU pressure was 15-38 % that evening and 3-10 % in normal hours. Nothing lowered the work. The governor (`rigcore.common.loadgov`)
reads the pressure every minute and, from these recorded readings: (1) holds new rooms after 2 high readings, (2) then pauses the least severe
running room per further high reading, never the last one, (3) resumes its rooms one per reading and lifts the hold only after 3 low readings,
(4) never resumes a room it did not pause and never writes the owner's switch or holds.
"""
import conftest  # noqa: F401

import ast
import json
import os
import time

import rigcore.common.loadgov as loadgov
import rigcore.panel.roomstops as roomstops

HIGH, LOW = 20.0, 8.0
NOW = 1789000000.0


def reading(serv1, ct109=None, vm105=None):
    return {"hosts": {"serv1": None if serv1 is None else {"cpu": serv1, "io": 1.0},
                      "ct109": None if ct109 is None else {"cpu": ct109, "io": 0.5},
                      "vm105": None if vm105 is None else {"cpu": vm105, "io": 0.2}}}


def rooms(**status):
    """Three task rooms: `crit` (critical, oldest), `minor1` and `minor2` (minor, minor2 the latest); a status per name."""
    base = {"crit": (0, 100.0), "minor1": (3, 200.0), "minor2": (3, 300.0)}
    return [{"cid": cid, "status": status.get(cid, "running"), "task": "t-" + cid, "project": "p", "created": created, "rank": rank}
            for cid, (rank, created) in base.items()]


class Rig:
    """Runs readings through `governor_step` and carries out its actions the way `rig-load-governor tick` does (every act works)."""

    def __init__(self):
        self.state, self.status, self.log, self.at, self.lag = {}, {}, [], NOW, False

    def step(self, one, mode="on", extra=()):
        self.at += 60
        listed = rooms(**self.status) + list(extra)
        self.state, actions = loadgov.governor_step(self.state, one, listed, mode, HIGH, LOW, self.at)
        for action, cid in actions:
            if mode == "on" or action in (loadgov.RESUME, loadgov.RELEASE):
                self.state = loadgov.governor_applied(self.state, action, cid, True, self.at, next((r for r in listed if r["cid"] == cid), None))
                if action == loadgov.PAUSE and not self.lag:          # `lag`: the step in flight has not ended, it still reads running
                    self.status[cid] = "paused"
                if action == loadgov.RESUME:
                    self.status[cid] = "running"
        self.log.append(actions)
        return actions


def test_two_high_readings_hold_new_rooms_then_rooms_pause_one_a_reading_never_the_last():
    rig = Rig()
    assert rig.step(reading(12.1, 6.0, 3.1)) == []                       # 11-09 22:00: normal
    assert rig.step(reading(20.9, 13.5, 7.6)) == []                      # one high reading is not enough
    assert rig.step(reading(21.7, 15.1, 7.2)) == [(loadgov.HOLD, "")]    # the second: new rooms stop first
    assert loadgov.governor_dispatch_hold(state=rig.state).startswith("the load governor holds new rooms")
    assert rig.step(reading(33.6, 34.1, 14.5)) == [(loadgov.PAUSE, "minor2")]   # least severe, latest started
    assert rig.step(reading(25.7, 21.5, 12.2)) == [(loadgov.PAUSE, "minor1")]
    assert rig.step(reading(30.7, 28.5, 13.9)) == []                     # crit is the last one running: it stays
    assert [p["cid"] for p in rig.state["paused"]] == ["minor2", "minor1"]


def test_three_low_readings_bring_rooms_back_one_a_reading_then_new_rooms():
    rig = Rig()
    for value in (25, 25, 25, 25):
        rig.step(reading(value))
    assert rig.status == {"minor2": "paused", "minor1": "paused"}
    assert rig.step(reading(5.0)) == [] and rig.step(reading(5.0)) == []
    assert rig.step(reading(12.0)) == []                                 # between the marks: the count of low readings starts again
    assert rig.step(reading(5.0)) == [] and rig.step(reading(5.0)) == []
    assert rig.step(reading(5.0)) == [(loadgov.RESUME, "minor2")]        # the oldest pause first
    assert rig.step(reading(4.0)) == [(loadgov.RESUME, "minor1")]
    assert loadgov.governor_dispatch_hold(state=rig.state)               # new rooms only after the last room is back
    assert rig.step(reading(4.0)) == [(loadgov.RELEASE, "")]
    assert loadgov.governor_dispatch_hold(state=rig.state) == ""


def test_pressure_that_stays_between_the_marks_gives_rooms_back_slowly():
    # 2026-11-10 23:28 -> 11-11 05:37: 9 rooms paused, 15-19.7 % for 6 h, the low mark 8 % never reached: pausing did not lower it
    rig = Rig()
    for value in (25, 25, 25, 25):
        rig.step(reading(value))
    assert rig.status == {"minor2": "paused", "minor1": "paused"}
    for _ in range(loadgov.STEADY_READINGS - 2):
        assert rig.step(reading(17.0)) == []
    assert rig.step(reading(25.0)) == []                                 # one high reading: the count starts again
    for _ in range(loadgov.STEADY_READINGS - 1):
        assert rig.step(reading(19.7)) == []
    assert rig.step(reading(15.3)) == [(loadgov.RESUME, "minor2")]
    for _ in range(loadgov.STEADY_STEP - 1):
        assert rig.step(reading(15.3)) == []
    assert rig.step(reading(15.3)) == [(loadgov.RESUME, "minor1")]
    for _ in range(loadgov.STEADY_STEP - 1):
        assert rig.step(reading(15.3)) == []
    assert rig.step(reading(15.3)) == [(loadgov.RELEASE, "")]


def test_an_unreadable_host_is_no_reading_never_pressure():
    rig = Rig()
    rig.step(reading(None, None, None))
    rig.step(reading(None, None, None))
    assert rig.state["pressure"] is None and rig.state["high_run"] == 0 and rig.log == [[], []]
    assert loadgov.load_pressure(reading(None, 6.0, None)) == 6.0        # the hosts that answered decide alone


def test_it_never_resumes_a_room_it_did_not_pause_nor_one_somebody_moved():
    rig = Rig()
    stranger = {"cid": "other", "status": "paused", "task": "t-other", "project": "p", "created": 50.0, "rank": 3}
    for value in (25, 25, 25, 25):
        rig.step(reading(value), extra=[stranger])
    rig.at += loadgov._waits.LOAD_PAUSE_SETTLE_S                          # long after its pause had landed...
    rig.status["minor1"] = "running"                                      # ...a person resumed it
    rig.step(reading(25), extra=[stranger])
    assert "minor1" in rig.state["spared"] and "minor1" not in [p["cid"] for p in rig.state["paused"]]
    assert all(cid != "minor1" for actions in rig.log[-1:] for _a, cid in actions)    # not paused again this episode
    resumed = []
    for _n in range(6):
        resumed += [cid for action, cid in rig.step(reading(3.0), extra=[stranger]) if action == loadgov.RESUME]
    assert resumed == ["minor2", "crit"]                                  # what it paused (crit after minor1 was taken back), never `other` or `minor1`
    assert rig.state["spared"] == [] and not rig.state.get("dispatch_held_since")


def test_a_refused_resume_is_tried_a_bounded_number_of_times():
    st = {"paused": [{"cid": "x", "at": NOW, "tries": 0}]}
    for _n in range(loadgov._budgets.GOVERNOR_RESUME_TRIES - 1):
        st = loadgov.governor_applied(st, loadgov.RESUME, "x", False, NOW, why="no free lane")
        assert [p["cid"] for p in st["paused"]] == ["x"]
    st = loadgov.governor_applied(st, loadgov.RESUME, "x", False, NOW, why="no free lane")
    assert st["paused"] == [] and st["left"][-1]["cid"] == "x"


def test_shadow_and_off_change_nothing_and_off_gives_back():
    rig = Rig()
    for value in (25, 25, 25):
        rig.step(reading(value), mode="shadow")
    assert rig.log[-1] == [(loadgov.HOLD, "")] and not rig.state.get("dispatch_held_since")    # shadow: only says it
    assert loadgov.governor_dispatch_hold(state=rig.state) == ""
    rig = Rig()
    for value in (25, 25, 25):
        rig.step(reading(value))
    assert rig.step(reading(25), mode="off") == [(loadgov.RESUME, "minor2")]    # switched off mid-episode: it gives back at once
    assert rig.step(reading(25), mode="off") == [(loadgov.RELEASE, "")]


def test_a_stale_state_holds_nothing(tmp_path, monkeypatch):
    path = tmp_path / "load-governor.json"
    monkeypatch.setenv("RIG_LOAD_GOVERNOR", str(path))
    st = {"at": time.time(), "mode": "on", "dispatch_held_since": time.time() - 120, "pressure": 30, "high": 20,
          "paused": [{"cid": "abcd1234-0000", "at": time.time()}]}
    path.write_text(json.dumps(st))
    assert loadgov.governor_dispatch_hold() and loadgov.governor_holds_room("abcd12340000")
    assert loadgov.governor_now()["state"] == "holding"
    path.write_text(json.dumps(dict(st, at=time.time() - loadgov._waits.LOAD_READING_STALE_S - 5)))
    assert loadgov.governor_dispatch_hold() == "" and not loadgov.governor_holds_room("abcd12340000")


def test_other_timers_may_not_resume_its_rooms_the_governor_and_a_person_may(tmp_path, monkeypatch):
    path = tmp_path / "load-governor.json"
    monkeypatch.setenv("RIG_LOAD_GOVERNOR", str(path))
    path.write_text(json.dumps({"at": time.time(), "mode": "on", "paused": [{"cid": "abcd1234", "at": time.time()}]}))
    timer = {"ua": "free-llm/1.0 (+https://github.com/free-llm; model routing gateway)"}
    assert roomstops.governor_refusal("abcd1234", timer)
    assert roomstops.governor_refusal("abcd1234", {"ua": loadgov.AGENT}) == ""
    assert roomstops.governor_refusal("abcd1234", {"ua": "Mozilla/5.0"}) == ""
    assert roomstops.governor_refusal("ffff0000", timer) == ""


def test_it_writes_neither_the_switch_nor_a_hold():
    source = open(loadgov.__file__, encoding="utf-8").read()
    imported = {alias.name for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Import) for alias in node.names}
    assert "rigcore.common.holds" not in imported and "_settings.write" not in source and "put_members" not in source
    script = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-load-governor")
    text = open(script, encoding="utf-8").read()
    assert "dispatch.mode\"" not in text and "/api/dash/settings" not in text


def test_a_room_still_finishing_its_step_stays_its_own_and_is_not_counted_as_running():
    rig = Rig()
    rig.lag = True                                                        # `/pause` lands when the step in flight ends
    for value in (25, 25, 25, 25):
        rig.step(reading(value))
    assert rig.log[-2:] == [[(loadgov.PAUSE, "minor2")], [(loadgov.PAUSE, "minor1")]]
    assert rig.step(reading(25)) == []                                    # crit is the one left: the two still finishing do not count
    assert [p["cid"] for p in rig.state["paused"]] == ["minor2", "minor1"] and rig.state["spared"] == []
