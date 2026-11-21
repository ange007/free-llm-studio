"""Ending one room never takes the place of another room of its task (an independent review, 2026-10-22).

`records.park_siblings` marked EVERY same-task room that was not running or waiting as stopped, and a stop the rig writes ("abandoned <cid>") reads as
`places.task_moved_on`: the room holds no place and nothing automatic wakes it. Automatic callers reached it - the stale and pause sweeps of
`room-superseded-close` (through the panel's `abandon`), and `requeue` - so ending the NEWEST paused attempt could park an older attempt that was green,
reviewed and waiting for its merge decision.

  1. Only the owner's own `abandon` click parks the task's other attempts. A sweep (a `free-llm/...` caller) and `requeue` end the room they target, and
     that room's own reviewers, nothing else.
  2. Even on the owner's click, the room that holds the task is never parked: one with an open card, one with a rig step in flight, the attempt the panel
     recommends (`pick_recommended_attempt`); and when the recommendation cannot be read, no sibling is.
  3. The place of such a room stays held.
"""
import json
import os
import time

import pytest

import conftest
from rigcore.common import places

TASK, OTHER_TASK = "pie-js-30", "pie-js-31"
ENDED = "c5744560-0000-4000-8000-000000000001"        # the room the caller ends
REVIEWER = "ea55be67-0000-4000-8000-000000000002"     # its reviewer
PLAIN = "357e08fd-0000-4000-8000-000000000003"        # an older attempt, finished, nothing holds it
APPROVED = "9a1b2c3d-0000-4000-8000-000000000004"     # an older attempt, green and reviewed, its merge card still open
STEPPING = "5e7e5e75-0000-4000-8000-000000000005"     # an older attempt with a merge in flight
RECOMMENDED = "7ec07ec0-0000-4000-8000-000000000006"  # the attempt the panel recommends
CLOSED_CARD = "c10c10c1-0000-4000-8000-000000000007"  # an older attempt whose card was answered
RUNNING = "a0a0a0a0-0000-4000-8000-000000000008"      # an older attempt that is running
MERGED = "3e63ed00-0000-4000-8000-000000000009"
ELSEWHERE = "e15e0000-0000-4000-8000-00000000000a"    # another task
SWEEP = {"ua": "free-llm/room-superseded-close"}
PERSON = {"ua": "curl/8.14.1"}


class _Answer:
    status = 200
    status_code = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def world(tmp_path, monkeypatch):
    rs = conftest.load_review_server(tmp_path)
    import rigcore.panel.roomadmission as roomadmission
    import rigcore.panel.roomstops as roomstops
    import rigcore.panel.roomsweeps as roomsweeps
    snaps = tmp_path / "run-snapshots"
    (snaps / "cards").mkdir(parents=True, exist_ok=True)
    rs.SNAP_DIR = str(snaps)
    state = {"status": {RUNNING: "running"}, "recommended": {TASK: RECOMMENDED}}

    def recommended(wanted):
        if isinstance(state["recommended"], Exception):
            raise state["recommended"]
        return {task: cid for task, cid in state["recommended"].items() if task in wanted}
    monkeypatch.setattr(roomadmission, "recommended_of_tasks", recommended)
    monkeypatch.setattr(roomstops, "stop_room_before_removal", lambda cid, **kw: True)
    monkeypatch.setattr(roomstops, "_live_status", lambda cid: "paused")
    monkeypatch.setattr(roomsweeps, "sweep_room_profiles", lambda why: None)
    monkeypatch.setattr(rs, "canvas", lambda path, timeout=0: {"execution_status": state["status"].get(path.rsplit("/", 1)[1], "paused")})
    monkeypatch.setattr(rs, "note_action", lambda *a, **kw: None)
    monkeypatch.setattr(rs, "room_keys", None, raising=False)
    import rigcore.canvas as canvas_module
    monkeypatch.setattr(canvas_module, "request", lambda *a, **kw: _Answer())

    class World:
        pass
    w = World()
    w.rs, w.state = rs, state

    def put(cid, **row):
        (snaps / ("%s.goal.json" % cid)).write_text(json.dumps(row), encoding="utf-8")

    def get(cid):
        return json.loads((snaps / ("%s.goal.json" % cid)).read_text(encoding="utf-8"))

    def card(cid, card_state):
        (snaps / "cards" / ("%s.json" % cid)).write_text(json.dumps({"card": {"kind": "merge", "state": card_state}}), encoding="utf-8")

    def marked(cid):
        return places.operator_stopped(get(cid))

    def standing():
        """The task's rooms as the rig finds them on a quiet evening."""
        put(ENDED, task=TASK)
        put(REVIEWER, review_of=ENDED, task=TASK)
        put(PLAIN, task=TASK)
        put(APPROVED, task=TASK, merge_ok=True, test_green=True)
        card(APPROVED, "open")
        put(STEPPING, task=TASK, rig_step={"merge": {"at": time.time(), "until": time.time() + 600}})
        put(RECOMMENDED, task=TASK)
        put(CLOSED_CARD, task=TASK)
        card(CLOSED_CARD, "merged")
        put(RUNNING, task=TASK)
        put(MERGED, task=TASK, merged=True)
        put(ELSEWHERE, task=OTHER_TASK)
    w.put, w.get, w.card, w.marked, w.standing = put, get, card, marked, standing
    w.release = lambda cid, caller, **kw: rs._release_stuck_room(cid, caller=caller, **kw)
    return w


# ---------------------------------------------------------------------------- 1 who may park the task's other attempts

def test_a_sweep_ending_a_stale_room_leaves_every_other_room_of_its_task(world):
    world.standing()
    world.release(ENDED, SWEEP)
    assert world.marked(REVIEWER), "the reviewer of the ended room goes with it"
    for cid in (PLAIN, APPROVED, STEPPING, RECOMMENDED, CLOSED_CARD, RUNNING, MERGED, ELSEWHERE, ENDED):
        assert not world.marked(cid), cid
    assert not places.task_moved_on(world.get(APPROVED)), "the approved attempt keeps its place"


def test_requeue_does_not_cascade(world):
    world.standing()
    world.release(ENDED, PERSON)                      # `requeue` calls the release with no `park`, whoever clicks
    assert world.marked(REVIEWER)
    for cid in (PLAIN, APPROVED, CLOSED_CARD, STEPPING, RECOMMENDED):
        assert not world.marked(cid), cid


def test_only_the_abandon_click_of_a_person_asks_for_the_cascade():
    # the room action POST route moved out of review-server into rigcore.panel.routes_room (2026-11-21): one `_act_<action>` function each
    source = conftest.read_source(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "panel", "routes_room.py"))
    requeue = source[source.index("def _act_requeue(room):"):source.index("def _act_abandon(room):")]
    abandon = source[source.index("def _act_abandon(room):"):source.index("def _act_review(room):")]
    # (2026-11-11: the requeue lifts the TASK's park first - `requeue_lifts_park` - and still asks no cascade of sibling parks: no `park=`)
    assert "_release_stuck_room(cid, caller=caller)" in requeue and "park=" not in requeue.replace("requeue_lifts_park(", "")
    assert "_release_stuck_room(cid, caller=caller, park=not panel._is_automatic(caller))" in abandon
    from rigcore.panel import roomstops
    assert roomstops._is_automatic(SWEEP) and not roomstops._is_automatic(PERSON) and not roomstops._is_automatic(None)


def test_the_owners_abandon_parks_the_old_attempts_except_the_room_that_holds_the_task(world):
    world.standing()
    world.release(ENDED, PERSON, park=True)
    for cid in (PLAIN, CLOSED_CARD, REVIEWER):
        assert world.marked(cid), "%s holds nothing: parked as before" % cid
    for cid in (APPROVED, STEPPING, RECOMMENDED):
        assert not world.marked(cid), "%s holds the task: never parked" % cid
    for cid in (RUNNING, MERGED, ELSEWHERE):
        assert not world.marked(cid), cid


def test_the_place_of_the_room_that_holds_the_task_stays_held(world):
    world.standing()
    world.release(ENDED, PERSON, park=True)
    young = lambda: time.time() - 60                   # silent for a minute: inside the hold window
    for cid in (APPROVED, STEPPING, RECOMMENDED):
        row = world.get(cid)
        assert not places.task_moved_on(row) and places.stale(row, young) is False, cid
    assert places.task_moved_on(world.get(PLAIN)) and places.stale(world.get(PLAIN), young) is True, "a parked room holds no place"


def test_when_the_recommendation_cannot_be_read_no_sibling_is_parked(world):
    world.standing()
    world.state["recommended"] = RuntimeError("the records are unreadable")
    world.release(ENDED, PERSON, park=True)
    assert world.marked(REVIEWER)
    for cid in (PLAIN, CLOSED_CARD, APPROVED, RECOMMENDED):
        assert not world.marked(cid), cid


# ---------------------------------------------------------------------------- 2 the record's own rules

@pytest.fixture
def snap(tmp_path):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.records as records
    d = tmp_path / "snaps"
    (d / "cards").mkdir(parents=True)

    def put(cid, **row):
        (d / ("%s.goal.json" % cid)).write_text(json.dumps(row), encoding="utf-8")
    return records, str(d), put


def test_park_siblings_without_the_task_marks_only_the_reviewers(snap):
    records, d, put = snap
    put("c574456b", task=TASK)
    put("ea55be67", review_of="c574456b", task=TASK)
    put("357e08fd", task=TASK)
    assert records.park_siblings("c574456b", snap_dir=d, same_task=False) == ["ea55be67"]
    assert records.park_siblings("c574456b", snap_dir=d) == ["357e08fd"], "the owner's own click takes the rest, as before"


def test_a_room_with_a_card_a_step_or_a_keeper_is_never_a_sibling_to_park(snap):
    records, d, put = snap
    put("c574456b", task=TASK)
    put("withcard", task=TASK)
    with open(os.path.join(d, "cards", "withcard.json"), "w", encoding="utf-8") as fh:
        json.dump({"card": {"state": "open"}}, fh)
    put("stepping", task=TASK, rig_step={"measure": {"at": 1.0, "until": time.time() + 60}})
    put("died", task=TASK, rig_step={"measure": {"at": 1.0, "until": time.time() - 60}})      # a stamp past its own `until` is a dead step
    put("kept", task=TASK)
    assert records.park_siblings("c574456b", snap_dir=d, keeps=lambda cid: cid == "kept") == ["died"]


def test_the_card_is_open_until_it_is_resolved(snap):
    records, d, _put = snap
    assert records.card_is_open("nobody", snap_dir=d) is False
    path = os.path.join(d, "cards", "r1.json")
    for card, want in (({"state": "open"}, True), ({"state": "merged"}, False), ({}, False), ("junk", False)):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"card": card}, fh)
        assert records.card_is_open("r1", snap_dir=d) is want, card
