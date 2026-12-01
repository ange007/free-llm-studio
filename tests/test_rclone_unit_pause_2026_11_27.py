"""The rclone unit's pause (2026-11-27, the internal seam the rclone guard takes by the unit's exact registry key): a holder holds one
unit - no job of it may start while it holds (an explicit one, the tick's, or a dry run), a conflict answer waits, and a run that was
waking gives the slot back before it changes anything. The hold is a state of its own (`jobs/<slug>.hold.json`), written under the
unit's lock before the stop - the same lock a start's commit (its look and the systemd-run) and a run's commit (its lease taken, the
record saying running) use: a start whose look passed cannot commit its run after the hold, and a save of the job - any read-merge,
any full rewrite - can neither drop the hold nor overwrite it. A run that is active or stopping is stopped by its exact unit name, and
the hold is confirmed only when the unit answers a dead state - an issued stop is not it, and a unit still waking at the bound leaves
the hold on, unconfirmed, for the retry of the pause. The resume is by the same name, it starts nothing at once, and the global timer
is never touched.

In process on a scratch tree with a fake command runner: nothing touches a host, nothing calls systemd, rclone or ssh. The two
concurrency proofs use the unit's real kernel lock (the flock on `jobs/<slug>.lock`) with a thread of this process.
"""
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

import rigcore.common.projectsource as ps
from test_project_sync_v1_2026_10_25 import hostlib  # noqa: F401 - the fixture is shared with v1

UNITS = {
    "shop": {"kind": "rclone", "remote": "drive", "path": "work/shop", "mode": "pull", "every": "15m",
             "inherit": False, "ignore_add": [], "ignore_remove": []},
    "pulled": {"kind": "rclone", "remote": "drive", "path": "pulled", "mode": "push", "every": "manual",
               "inherit": False, "ignore_add": [], "ignore_remove": []},
}


class UnitSystem:
    """A fake command runner for a unit's systemd side: its state is the one word `systemctl is-active` answers (not a yes-or-no), every
    command is recorded, a stop really stops, and the global timer is refused - the pause is for one unit, never the schedule's own clock."""

    def __init__(self, unit, state="inactive"):
        self.unit, self.state, self.ran = unit, state, []

    def __call__(self, argv, stdin=None, timeout=0, env=None):
        self.ran.append(list(argv))
        if argv[:2] == ["systemctl", "is-active"]:
            if argv[-1] != self.unit:
                return 3, "", ""
            if "--quiet" in argv:
                return (0 if self.state == "active" else 3), "", ""
            return (0 if self.state == "active" else 3), self.state + "\n", ""
        if argv[:2] == ["systemctl", "stop"]:
            if argv[-1] == self.unit:
                self.state = "inactive"
            return 0, "", ""
        if argv[0] == "systemctl" and len(argv) > 1 and argv[1] in ("enable", "disable"):
            raise AssertionError("the global timer is the owner's, not the pause's: %s" % argv)
        return 0, "", ""

    def stops(self):
        return [a for a in self.ran if a[:2] == ["systemctl", "stop"]]


class SlowStop(UnitSystem):
    """A stop that is still running: the unit answers a dead state only after `dead_after` polls."""

    def __init__(self, unit, dead_after):
        super().__init__(unit, state="deactivating")
        self.dead_after, self.polls = dead_after, 0

    def __call__(self, argv, stdin=None, timeout=0, env=None):
        if argv[:2] == ["systemctl", "is-active"] and "--quiet" not in argv and argv[-1] == self.unit:
            self.polls += 1
            if self.polls > self.dead_after:
                self.state = "inactive"
        if argv[:2] == ["systemctl", "stop"]:
            self.ran.append(list(argv))
            return 0, "", ""                                                    # issued; the unit takes its time
        return super().__call__(argv, stdin=stdin, timeout=timeout, env=env)


@pytest.fixture
def pjobs(hostlib, tmp_path, monkeypatch):
    """A scratch app host: its registry copy, the projects root, the state door - the shape v2's `jobs` fixture builds for the run tests."""
    mod, store = hostlib["projjobs"], hostlib["projstore"]
    root = tmp_path / "projects"
    for key in UNITS:
        (root / key).mkdir(parents=True)
    copy = tmp_path / "copy.json"
    copy.write_text(json.dumps({"sync_units": UNITS, "sync_projects": {}, "sync_ignore": [], "listed": list(UNITS), "zone": "UTC"}))
    monkeypatch.setattr(hostlib["projectsource"], "COPY", str(copy))
    monkeypatch.setenv("APP_HOST_PROJECTS_ROOT", str(root))
    monkeypatch.delenv("RIG_SYNC_DATA", raising=False)
    monkeypatch.setattr(hostlib["projectsource"], "STORE", str(tmp_path / "no-store.json"))
    monkeypatch.setattr(mod, "WORK", str(tmp_path / "work"))
    monkeypatch.setattr(mod, "NOTIFY", str(tmp_path / "rig-notify"))
    monkeypatch.setattr(store, "CONF_DIR", str(tmp_path / "rclone"))
    monkeypatch.setattr(store, "CACHE", str(tmp_path / "rclone-cache"))
    (tmp_path / "rig-notify").write_text("")
    hostlib["projlib"].write_state(store.STATE, {"drive": {"bisync_ok": True, "modtime": True}})
    return mod, root


def _hold_file(mod, key):
    return os.path.join("jobs", mod.slug(key) + ".hold.json")


def _seed_hold(mod, key, by, at):
    mod.projlib.write_state(_hold_file(mod, key), {"by": by, "at": at})


def _lift_hold(mod, key):
    os.remove(mod.projlib.state_path(_hold_file(mod, key)))


def _rclone_ok(argv, timeout=0, **_kw):
    if "--log-file" in argv:
        log = argv[argv.index("--log-file") + 1]
        os.makedirs(os.path.dirname(log), exist_ok=True)
        with open(log, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"level": "notice", "stats": {"bytes": 1, "transfers": 1, "deletes": 0, "errors": 0}}) + "\n")
    return 0, "", ""


# ---------------------------------------------------------------------------------------------------- the hold lands, and what it blocks

def test_the_hold_lands_before_the_stop_and_blocks_every_start(pjobs):
    mod, _root = pjobs
    unit = mod.unit_name("shop")
    system = UnitSystem(unit, "inactive")
    assert mod.due(UNITS["shop"], {}, 9_000_000_000.0) is True                                    # owed, before the hold
    answer = mod.pause("shop", "guard-1", runner=system, now=1000.0, clock=lambda: 1234.0)
    assert answer["ok"] and answer["confirmed"] and answer["stopped"] is False and answer["problems"] == []
    assert system.stops() == [] and answer["paused"] == {"by": "guard-1", "at": 1000, "confirmed_at": 1234}
    assert mod.hold("shop") == {"by": "guard-1", "at": 1000, "confirmed_at": 1234}
    hold_file = os.path.join(mod.projlib.STATE, _hold_file(mod, "shop"))                           # the hold is a file of its own, through the state door
    assert json.load(open(hold_file, encoding="utf-8"))["by"] == "guard-1"
    assert mod.due(UNITS["shop"], mod.status(runner=system)["shop"], 9_000_000_000.0) is False    # and the schedule reads it
    for op in ("run", "dry"):                                                                     # explicit starts, a dry one included
        answer = mod.start("shop", op, runner=system)
        assert answer["ok"] is False and "paused by guard-1" in answer["problems"][0], op
    assert not [a for a in system.ran if a[0] == "systemd-run"]
    answer = mod.resolve("shop", "keep-server", runner=system)
    assert answer["ok"] is False and "lift the pause" in answer["problems"][0]
    assert mod.start("pulled", "run", runner=system)["ok"] is True                                # another unit's run is not the held one's


def test_a_second_holder_neither_takes_nor_lifts_the_hold(pjobs):
    mod, _root = pjobs
    system = UnitSystem(mod.unit_name("shop"), "inactive")
    _seed_hold(mod, "shop", "guard-1", 5)
    answer = mod.pause("shop", "guard-2", runner=system, now=1000.0)
    assert answer["ok"] is False and answer["problems"] == ["shop is paused by guard-1: only that holder lifts it"]
    assert mod.hold("shop")["by"] == "guard-1" and system.stops() == []                            # it did not stop the unit either
    answer = mod.resume("shop", "guard-2", runner=system)
    assert answer["ok"] is False and answer["problems"] == ["shop is paused by guard-1: only that holder lifts it"]
    assert mod.hold("shop")["by"] == "guard-1"
    assert mod.resume("shop", "guard-1", runner=system)["ok"] is True and mod.hold("shop") == {}


def test_the_hold_is_idempotent_for_its_own_holder(pjobs):
    mod, _root = pjobs
    system = UnitSystem(mod.unit_name("shop"), "inactive")
    _seed_hold(mod, "shop", "guard-1", 5)
    answer = mod.pause("shop", "guard-1", runner=system, now=1000.0, clock=lambda: 9.0)
    assert answer["ok"] and mod.hold("shop")["at"] == 5 and mod.hold("shop")["confirmed_at"] == 9  # the first hold keeps its time


def test_a_pause_takes_the_exact_key_and_names_its_holder(pjobs):
    mod, _root = pjobs
    system = UnitSystem(mod.unit_name("shop"), "inactive")
    assert mod.pause("nope", "guard-1", runner=system)["ok"] is False
    assert mod.pause("shop", "", runner=system)["ok"] is False
    assert mod.pause("shop", "x" * 81, runner=system)["ok"] is False
    assert mod.resume("nope", "guard-1", runner=system)["ok"] is False
    assert mod.hold("shop") == {}                                                                 # none of it landed


def test_a_job_save_cannot_drop_the_hold(pjobs):
    """The old door's lost update, by construction: a save of the job record that read it before the hold landed and writes it after -
    a read-merge and a full rewrite - cannot reach the hold, because the hold is not in the job record."""
    mod, _root = pjobs
    system = UnitSystem(mod.unit_name("shop"), "inactive")
    mod.save("shop", {"state": "idle"})                                                          # the job's own state exists
    stale = dict(mod.record("shop"))                                                             # a reader takes the record, before the hold
    assert mod.pause("shop", "guard-1", runner=system, now=1000.0, clock=lambda: 1.0)["ok"]      # ... and the hold lands
    mod.save("shop", {"state": "idle"})                                                          # the read-merge door writes after the hold
    mod.projlib.write_state(os.path.join("jobs", mod.slug("shop") + ".json"), stale)             # and the full rewrite lands
    assert mod.hold("shop") == {"by": "guard-1", "at": 1000, "confirmed_at": 1}                  # the hold is another file: intact
    answer = mod.start("shop", "run", runner=system)
    assert answer["ok"] is False and "paused by guard-1" in answer["problems"][0]                # and it still blocks
    assert mod.record("shop")["state"] == "idle"                                                 # the job's own state was saved


# ---------------------------------------------------------------------------------------------------- the stop: exact name, confirmed dead, the lease

def test_a_running_unit_is_stopped_by_its_exact_name_and_its_lease_goes_with_it(pjobs):
    mod, root = pjobs
    unit = mod.unit_name("shop")
    ps.lease_take(str(root), "shop", "rig-projsync", "r-1", 30)                                   # the run's own lease
    mod.save("shop", {"state": "running", "run": "r-1"})
    system = UnitSystem(unit, "active")
    answer = mod.pause("shop", "guard-1", runner=system, now=1000.0, clock=lambda: 1234.0, sleep=lambda _s: None)
    assert answer["ok"] and answer["confirmed"] and answer["stopped"]
    assert system.stops() == [["systemctl", "stop", unit]]                                        # one stop, the exact unit, nothing else
    held = mod.record("shop")
    assert held["state"] == "failed" and held["error"] == "stopped for pause (guard-1)"
    assert mod.hold("shop") == {"by": "guard-1", "at": 1000, "confirmed_at": 1234}
    assert ps.lease_read(str(root), "shop") == {}                                                 # the stopped run never ran its finally
    assert mod.resume("shop", "guard-1", runner=system)["ok"] is True                             # dead, and the same name lifts it
    held = mod.execute("shop", "run", runner=_rclone_ok, now=2000.0)                              # and the slot is really back
    assert held["state"] == "ok" and "waited" not in held


def test_the_pause_never_breaks_a_writers_lease(pjobs):
    mod, root = pjobs
    unit = mod.unit_name("shop")
    ps.lease_take(str(root), "shop", "merge", "w9", 10)                                           # a rig writer's lease is not the run's
    mod.save("shop", {"state": "queued"})
    answer = mod.pause("shop", "guard-1", runner=UnitSystem(unit, "activating"), now=1000.0, sleep=lambda _s: None)
    assert answer["ok"] and answer["confirmed"] and answer["stopped"]
    assert ps.lease_read(str(root), "shop").get("holder") == "merge"                               # the writer keeps its slot


def test_stopping_is_told_apart_from_stopped(pjobs):
    mod, _root = pjobs
    unit = mod.unit_name("shop")
    slow = SlowStop(unit, 10 ** 9)
    sleeps = []
    answer = mod.pause("shop", "guard-1", runner=slow, now=1000.0, wait=6, poll=2, sleep=sleeps.append)
    assert answer["ok"] is True and answer["confirmed"] is False and answer["stopped"] is True
    assert answer["problems"] == ["shop is still stopping: retry the pause once it is a dead unit"]
    assert sleeps == [2, 2, 2] and slow.stops() == [["systemctl", "stop", unit]]
    assert "confirmed_at" not in mod.hold("shop")                                                 # the hold stays on, unconfirmed
    answer = mod.resume("shop", "guard-1", runner=slow)
    assert answer["ok"] is False and "still stopping" in answer["problems"][0]                    # the same name, but the unit is not dead yet
    fast = SlowStop(unit, 0)
    answer = mod.pause("shop", "guard-1", runner=fast, now=1100.0, wait=6, poll=2, sleep=lambda _s: None)
    assert answer["ok"] and answer["confirmed"] and answer["stopped"] is False and fast.stops() == []
    assert mod.hold("shop")["at"] == 1000 and "confirmed_at" in mod.hold("shop")                  # the first hold kept its time
    assert mod.resume("shop", "guard-1", runner=fast)["ok"] is True and mod.hold("shop") == {}


@pytest.mark.parametrize("reply", [
    (124, "", "timed out after 120 s"),
    (1, "", "Failed to connect to bus"),
    (4, "unknown", ""),
    (4, "", ""),
])
def test_an_unverified_stop_keeps_the_lease_and_hold_until_retry(pjobs, reply):
    mod, root = pjobs
    unit = mod.unit_name("shop")
    assert ps.lease_take(str(root), "shop", "rig-projsync", "r-1", 30) == ""
    mod.save("shop", {"state": "running", "run": "r-1"})
    system = SlowStop(unit, 10 ** 9)

    def disconnected_after_stop(argv, **kw):
        if argv == ["systemctl", "is-active", unit] and system.stops():
            return reply
        if argv[:2] == ["systemctl", "show"]:
            return 1, "", "Failed to connect to bus"
        return system(argv, **kw)

    answer = mod.pause("shop", "guard-1", runner=disconnected_after_stop, wait=3, poll=1, sleep=lambda _: None)
    assert answer["ok"] and answer["stopped"] and not answer["confirmed"]
    assert "confirmed_at" not in mod.hold("shop")
    assert ps.lease_read(str(root), "shop")["run"] == "r-1"
    assert mod.record("shop")["state"] == "running"
    assert not mod.resume("shop", "guard-1", runner=disconnected_after_stop)["ok"]
    assert not mod.start("shop", "run", runner=system)["ok"]

    system.dead_after = 0
    assert mod.pause("shop", "guard-1", runner=system)["confirmed"]
    assert ps.lease_read(str(root), "shop") == {}
    assert mod.record("shop")["state"] == "failed"
    assert mod.resume("shop", "guard-1", runner=system)["ok"]


def test_systemd_can_verify_a_collected_transient_unit_is_absent(pjobs):
    mod, _root = pjobs
    unit = mod.unit_name("shop")

    def absent(argv, **_kw):
        assert argv[-1] == unit
        if argv[:2] == ["systemctl", "is-active"]:
            return 4, "unknown", ""
        assert argv[:2] == ["systemctl", "show"]
        return 0, "LoadState=not-found\nActiveState=inactive\n", ""

    answer = mod.pause("shop", "guard-1", runner=absent, wait=0, sleep=lambda _: None)
    assert answer["confirmed"] and not answer["stopped"]
    assert mod.resume("shop", "guard-1", runner=absent)["ok"]


def test_a_waking_unit_is_answered_by_the_retry(pjobs):
    """A unit that is still waking at the bound leaves the hold unconfirmed (it stays on: no start passes), and a retry of the pause -
    which stops at its first seeing of the unit live - confirms it. The wake here is a stop that did not take: the unit answers dead
    for a while, wakes again, and only the second stop takes."""
    mod, _root = pjobs
    unit = mod.unit_name("shop")

    class Wakes(UnitSystem):
        def __init__(self):
            super().__init__(unit, "active")
            self.polls, self.stop_count = 0, 0

        def __call__(self, argv, stdin=None, timeout=0, env=None):
            if argv[:2] == ["systemctl", "is-active"] and "--quiet" not in argv and argv[-1] == self.unit:
                self.polls += 1
                if self.state == "deactivating" and self.polls > 3 and self.stop_count == 1:
                    self.state = "active"                                                        # the first stop did not take; the unit wakes
                return super().__call__(argv, stdin=stdin, timeout=timeout, env=env)
            if argv[:2] == ["systemctl", "stop"] and argv[-1] == self.unit:
                self.stop_count += 1
                self.state = "inactive" if self.stop_count >= 2 else "deactivating"
                self.ran.append(list(argv))
                return 0, "", ""
            return super().__call__(argv, stdin=stdin, timeout=timeout, env=env)

    wakes = Wakes()
    mod.save("shop", {"state": "queued"})
    answer = mod.pause("shop", "guard-1", runner=wakes, now=1000.0, wait=6, poll=2, sleep=lambda _s: None)
    assert answer["ok"] is True and answer["confirmed"] is False and answer["stopped"] is True     # still waking at the bound
    assert wakes.stops() == [["systemctl", "stop", unit]]
    assert mod.hold("shop") == {"by": "guard-1", "at": 1000}                                       # the hold stays on, unconfirmed
    assert mod.start("shop", "run", runner=wakes)["ok"] is False                                   # ... so no start passes meanwhile
    answer = mod.pause("shop", "guard-1", runner=wakes, now=1100.0, wait=6, poll=2, sleep=lambda _s: None)
    assert answer["ok"] and answer["confirmed"]                                                    # the retry stops the wake and confirms it
    assert wakes.stops() == [["systemctl", "stop", unit], ["systemctl", "stop", unit]]
    assert mod.hold("shop")["at"] == 1000 and "confirmed_at" in mod.hold("shop")                   # the first hold kept its time
    held = mod.record("shop")
    assert held["state"] == "failed" and held["error"] == "stopped for pause (guard-1)"


# ---------------------------------------------------------------------------------------------------- the run that was waking, and the tick

def test_a_run_waking_meets_the_hold_before_any_change(pjobs):
    mod, root = pjobs
    _seed_hold(mod, "shop", "guard-1", 1)

    def no_rclone(argv, **_kw):
        raise AssertionError("the held unit's run must not run rclone: %s" % argv)

    held = mod.execute("shop", "run", runner=no_rclone, now=500.0)
    assert held["state"] == "idle" and held["waited"].startswith("paused (guard-1)")
    assert ps.lease_read(str(root), "shop") == {}                                                 # the waking run gave its slot back
    assert not os.path.exists(mod.WORK), "a refused run must not prepare its filters or work directories"


def test_pause_cannot_stop_a_waking_unit_before_its_lease_can_be_cleaned_up(pjobs, monkeypatch):
    mod, root = pjobs
    system = UnitSystem(mod.unit_name("shop"), "activating")
    lease_linked, publish_run = threading.Event(), threading.Event()
    running, finish_run = threading.Event(), threading.Event()
    link = os.link

    def link_lease(src, dst, *args, **kwargs):
        link(src, dst, *args, **kwargs)
        if os.path.basename(dst) == "shop.json" and os.path.basename(os.path.dirname(dst)) == ps.LEASES:
            lease_linked.set()
            assert publish_run.wait(10)

    def run_rclone(argv, **kwargs):
        running.set()
        assert finish_run.wait(10)
        return _rclone_ok(argv, **kwargs)

    monkeypatch.setattr(os, "link", link_lease)
    monkeypatch.setattr(mod, "LOCK_WAIT", 0)
    with ThreadPoolExecutor() as workers:
        result = workers.submit(mod.execute, "shop", "run", runner=run_rclone)
        try:
            assert lease_linked.wait(10)
            assert ps.lease_read(str(root), "shop")["holder"] == "rig-projsync"
            answer = mod.pause("shop", "guard-1", runner=system, sleep=lambda _: None)
            assert not answer["confirmed"] and not system.stops()
            publish_run.set()
            assert running.wait(10)
            answer = mod.pause("shop", "guard-1", runner=system, sleep=lambda _: None)
            assert answer["confirmed"] and answer["stopped"]
            assert ps.lease_read(str(root), "shop") == {}, "pause must release the stopped run's lease"
        finally:
            publish_run.set()
            finish_run.set()
        result.result(timeout=10)


def test_pause_cannot_confirm_while_conflict_resolution_is_moving_files(pjobs, monkeypatch):
    mod, root = pjobs
    system = UnitSystem(mod.unit_name("shop"))
    conflict = root / "shop" / "note.conflict1.txt"
    conflict.write_text("far contents")
    move_started, finish_move = threading.Event(), threading.Event()
    move = mod.fs.move

    def move_file(*args, **kwargs):
        move_started.set()
        assert finish_move.wait(10)
        return move(*args, **kwargs)

    monkeypatch.setattr(mod.fs, "move", move_file)
    monkeypatch.setattr(mod, "LOCK_WAIT", 0)
    with ThreadPoolExecutor() as workers:
        result = workers.submit(mod.resolve, "shop", "keep-both", runner=system)
        try:
            assert move_started.wait(10)
            answer = mod.pause("shop", "guard-1", runner=system)
            assert not answer["confirmed"] and not mod.hold("shop")
            assert conflict.is_file()
            assert ps.lease_read(str(root), "shop")["holder"] == "rig-projsync-resolve"
        finally:
            finish_move.set()
        assert result.result(timeout=10)["resolved"] == ["note.conflict1.txt"]
    assert list((root / "shop").glob("note.far-*.txt"))[0].read_text() == "far contents"
    assert not conflict.exists() and ps.lease_read(str(root), "shop") == {}
    assert mod.pause("shop", "guard-1", runner=system)["confirmed"]


def test_resume_cannot_lift_a_hold_while_its_stop_command_is_in_flight(pjobs, monkeypatch):
    mod, _root = pjobs
    unit = mod.unit_name("shop")
    system = UnitSystem(unit, "active")
    stop_started, finish_stop = threading.Event(), threading.Event()

    def stop_in_flight(argv, **kwargs):
        if argv == ["systemctl", "stop", unit]:
            stop_started.set()
            assert finish_stop.wait(10)
        return system(argv, **kwargs)

    monkeypatch.setattr(mod, "LOCK_WAIT", 0)
    with ThreadPoolExecutor() as workers:
        result = workers.submit(mod.pause, "shop", "guard-1", runner=stop_in_flight, sleep=lambda _: None)
        try:
            assert stop_started.wait(10)
            system.state = "inactive"
            assert not mod.resume("shop", "guard-1", runner=system)["ok"]
            assert not mod.start("shop", "run", runner=system)["ok"]
        finally:
            finish_stop.set()
        assert result.result(timeout=10)["confirmed"]
    assert mod.resume("shop", "guard-1", runner=system)["ok"]


def test_the_tick_keeps_a_held_unit_and_starts_nothing(pjobs):
    mod, _root = pjobs
    unit = mod.unit_name("shop")
    now = 1_761_400_000.0
    _seed_hold(mod, "shop", "guard-1", 1)
    mod.save("shop", {"state": "failed", "fails_in_row": 3, "last_ok": 0, "started": 0})
    system = UnitSystem(unit, "inactive")
    assert mod.tick(runner=system, now=now) == []                                                 # no notice for it, and no start
    assert not [a for a in system.ran if "rig-notify" in " ".join(a)]
    assert not [a for a in system.ran if a[0] == "systemd-run"] and "told" not in mod.record("shop")
    _lift_hold(mod, "shop")                                                                       # the same record, held by nobody
    assert mod.tick(runner=system, now=now) == ["told  shop failed3", "start shop ok"]            # ... and the unheld one is told and started


def test_a_resume_starts_nothing_and_the_schedule_comes_back(pjobs):
    mod, _root = pjobs
    unit = mod.unit_name("shop")
    system = UnitSystem(unit, "inactive")
    assert mod.pause("shop", "guard-1", runner=system, now=1000.0, clock=lambda: 1.0)["ok"]
    before = len(system.ran)
    assert mod.resume("shop", "guard-1", runner=system)["ok"] is True
    assert system.ran[before:] == [["systemctl", "is-active", unit]]                              # it looked; it started nothing
    assert mod.hold("shop") == {}
    answer = mod.resume("shop", "guard-1", runner=system)
    assert answer["ok"] is False and "not paused" in answer["problems"][0]
    assert mod.start("shop", "run", runner=system)["ok"] is True                                  # the owner's start brings it back
    assert [a for a in system.ran if a[0] == "systemd-run"] and mod.record("shop")["state"] == "queued"


# ---------------------------------------------------------------------------------------------------- the lock: the pause and a start are serialized on it

def test_a_start_behind_the_lock_sees_a_hold_that_landed_in_front(pjobs):
    """The start's commit (its look and the systemd-run) is under the unit's lock: a hold written while a start waits on the lock is
    seen by the start's look, and the start commits nothing. Deterministic: the hold is on disk before the lock frees, so whatever the
    start's scheduling, its look - under the lock - comes after it."""
    mod, _root = pjobs
    system = UnitSystem(mod.unit_name("shop"), "inactive")
    out = {}

    def start_it():
        out["start"] = mod.start("shop", "run", runner=system)

    with mod.unit_lock("shop"):
        t = threading.Thread(target=start_it)
        t.start()
        _seed_hold(mod, "shop", "guard-1", 7)                                                     # the hold lands while the start is waiting on the same lock
    t.join(15)
    assert out["start"]["ok"] is False and "paused by guard-1" in out["start"]["problems"][0]
    assert not [a for a in system.ran if a[0] == "systemd-run"]                                   # the commit never happened


def test_a_pause_waits_for_a_start_commit_that_is_underway(pjobs):
    """The other side of the same lock: a pause that is asked while a start's commit is under way (its systemd-run, under the lock)
    waits for the commit to finish before its hold lands. The commit that was already on ran - the pause answers it by stopping the
    unit; a start that asks after the hold is the refusal of the other test."""
    mod, _root = pjobs
    unit = mod.unit_name("shop")
    system = UnitSystem(unit, "inactive")
    commit = threading.Event()

    def run_argv(argv, **kw):
        if argv[0] == "systemd-run":
            commit.set()
            time.sleep(0.6)                                                                       # the commit is on: the lock is held through the systemd-run
        return system(argv, **kw)

    out = {}

    def start_it():
        out["start"] = mod.start("shop", "run", runner=run_argv)

    t = threading.Thread(target=start_it)
    t.start()
    assert commit.wait(10)                                                                        # the start is inside its commit, under the lock
    t0 = time.time()
    answer = mod.pause("shop", "guard-1", runner=system, now=1000.0, clock=lambda: 1234.0)
    waited = time.time() - t0
    t.join(15)
    assert waited >= 0.3, "the pause must wait for the start's commit that is under the same lock (waited %.3f s)" % waited
    assert out["start"]["ok"] is True                                                             # the commit that was already on ran - before the hold
    assert answer["ok"] and answer["confirmed"] and answer["paused"] == {"by": "guard-1", "at": 1000, "confirmed_at": 1234}
    assert mod.hold("shop")["by"] == "guard-1"
