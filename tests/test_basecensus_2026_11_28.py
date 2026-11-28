"""`rigcore.panel.basecensus`: the room census a base-pin selection reads, built from the rig's own records
(design 2026-11-27, project base branch and sync health).

The census is two legs read in one walk: the canvas's rooms (a strict reader - the tests here hand in their
own rows, and the refusals pin that a reader that cannot answer is a refusal, never an empty census) and the
goal records of the records directory (a walk that lists, reads every record AND its retired twin, and
refuses - never passes - a census it could not read whole). One row per (room, project), `can_land` a strict
bool, and only proof lands `False`: the merge step's own flag or git's answer, the close of a room that never
ran, a superseded attempt, a hand-over, an abandoned room. A live room, a record that is not proven over -
with or without an in-flight mark standing on it - and a room with no record at all each keep the way out,
and `rigcore.common.branchapply` is what takes the refusal (the seam below feeds the real builder's rows into
the real guard).

The in-flight reservation a dispatch writes before it makes a room is tested here as the door it is: with
the policy gate off (the default) the store is not read and only the mark is written, with it on every
involved project's pin is read under the policy locks in sorted project order and the durable mark is WRITTEN
under them - the locks are held THROUGH the write, not released before it, so a base pin's move cannot land
between the read and the write. A start over a pin that cannot be read, or a mark the record would not take,
is refused under enforcement. The record's own lock is taken INSIDE the policy locks, never before - a path
never asks for `policy_held` while holding `goal_lock` (verified from the doors below, not by sleep).

Every test points the settings registry at its own file under tmp_path (conftest's autouse fixture); none
touches the host's store, snap dir or lease directory.
"""
import ast
import contextlib
import json
import os

import pytest

import conftest


# Placeholder room ids (built of two hex digits, the shape the private-refs audit exempts; `records`
# reads no uuid out of them, so the shape owes nothing to the canvas).
CID_A = "00000000-0000-0000-0000-00000000000a"
CID_B = "00000000-0000-0000-0000-00000000000b"
CID_C = "00000000-0000-0000-0000-00000000000c"

RECORDS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "devtools-stacks", "rig-core", "rigcore", "records.py")


@pytest.fixture
def snap(tmp_path, monkeypatch):
    """The records directory the census walks: this test's own, pointed at the config the records read."""
    import rigcore.common.config as cfg
    folder = tmp_path / "snap"
    folder.mkdir()
    monkeypatch.setattr(cfg, "SNAP_DIR", str(folder))
    return folder


@pytest.fixture
def bc(snap):
    import rigcore.panel.basecensus as module
    return module


@pytest.fixture
def records(snap):
    import rigcore.records as module
    return module


@pytest.fixture
def reg():
    return conftest.registry()


@pytest.fixture(autouse=True)
def _the_policy_lease_root(tmp_path, monkeypatch):
    """`pin` and the gate-on reserve hold the project's policy lock, whose lease lives under the projects
    root (`rigcore.common.policylock`): that root is this test's tmp, never the host's default."""
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path / "projects"))


@pytest.fixture
def bs(reg):
    import rigcore.common.basepinstore as module
    return module


@pytest.fixture
def bp(reg):
    import rigcore.common.branchpreview as module
    return module


@pytest.fixture
def ba(reg):
    import rigcore.common.branchapply as module
    return module


def _record(snap, cid, path=None, **fields):
    """A goal record (or its retired twin, when `path` names the `.gone` file) written as the census will find it."""
    import rigcore.records as r
    target = path if path is not None else r.goal_path(cid, str(snap))
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(fields, handle)
    return target


def _row(rows, cid, project):
    return [r for r in rows if r["cid"] == cid and r["project"] == project]


# --------------------------------------------------------------- the builder: one row per (room, project)

def test_one_row_per_room_and_project_and_the_verdict_is_a_strict_bool(bc, snap):
    _record(snap, CID_A, project="proj")
    rows = bc.census_rows(snap_dir=str(snap), canvas_rows=lambda: [{"cid": CID_A, "live": False, "projects": "proj,alpha"}])
    assert rows == [
        {"cid": CID_A, "project": "alpha", "can_land": True},
        {"cid": CID_A, "project": "proj", "can_land": True},
    ], rows
    assert all(type(r["can_land"]) is bool for r in rows)


def test_a_canvas_room_is_a_row_even_with_no_record_and_live_keeps_the_way(bc, snap):
    # A room the canvas knows and no record documents: nothing proves its work gone, and a live room is a
    # room that can still take a step against the base.
    rows = bc.census_rows(snap_dir=str(snap), canvas_rows=lambda: [
        {"cid": CID_A, "live": True, "projects": "proj"},
        {"cid": CID_B, "live": False, "project": "other"},
    ])
    assert rows == [
        {"cid": CID_A, "project": "proj", "can_land": True},
        {"cid": CID_B, "project": "other", "can_land": True},
    ], rows


def test_a_finished_room_whose_record_keeps_its_work_can_still_land(bc, snap):
    # The case a live flag misses: the run is over, the merge has not landed - the branch the room worked can
    # still be merged, and the census says so from the record alone.
    _record(snap, CID_A, project="proj", branch="task/proj-t1", status="finished")
    rows = bc.census_rows(snap_dir=str(snap), canvas_rows=lambda: [])
    assert rows == [{"cid": CID_A, "project": "proj", "can_land": True}], rows


@pytest.mark.parametrize("proof", (
    {"closed": "true"},
    {"superseded_by": "other"},
    {"handed_over": "other"},
    {"abandoned": "true"},
    {"merged": "true"},
    {"merged": True},
    {"merged_git": "true"},
))
def test_each_proof_of_over_closes_the_way(bc, snap, proof):
    _record(snap, CID_A, project="proj", **proof)
    rows = bc.census_rows(snap_dir=str(snap), canvas_rows=lambda: [])
    assert rows == [{"cid": CID_A, "project": "proj", "can_land": False}], (proof, rows)


@pytest.mark.parametrize("mark", ({"retired": "true"}, {"task_parked": "true"}))
def test_a_retired_record_and_a_parked_task_keep_their_work(bc, snap, mark):
    # `retired` is a record the canvas stopped knowing - `records.retire_gone_record` keeps one whose branch
    # carries work, and the census must too. A parked task's branch is what the owner may still merge.
    _record(snap, CID_A, project="proj", **mark)
    rows = bc.census_rows(snap_dir=str(snap), canvas_rows=lambda: [])
    assert rows == [{"cid": CID_A, "project": "proj", "can_land": True}], (mark, rows)


def test_the_retired_twin_of_a_record_is_walked(bc, snap):
    # `<cid>.goal.json.gone` - the twin `records.retire_gone_record` sets aside - is a record this census
    # walks, not a file it skips: a room the canvas forgot is still a room whose work can land.
    import rigcore.records as r
    _record(snap, CID_A, path=r.goal_path(CID_A, str(snap)) + ".gone", project="proj", branch="task/proj-t1")
    _record(snap, CID_B, path=r.goal_path(CID_B, str(snap)) + ".gone", project="proj", merged="true")
    rows = bc.census_rows(snap_dir=str(snap), canvas_rows=lambda: [])
    assert rows == [
        {"cid": CID_A, "project": "proj", "can_land": True},
        {"cid": CID_B, "project": "proj", "can_land": False},
    ], rows


def test_a_room_on_both_legs_is_one_row_per_project_not_one_per_leg(bc, snap):
    _record(snap, CID_A, project="proj")
    rows = bc.census_rows(snap_dir=str(snap), canvas_rows=lambda: [{"cid": CID_A, "live": False, "projects": "proj"}])
    assert rows == [{"cid": CID_A, "project": "proj", "can_land": True}], rows


def test_the_in_flight_mark_names_a_project_the_record_does_not(bc, snap):
    # A start in flight for `proj` whose record still says only `other`: the census holds the way for proj
    # too - the mark is the room's own word that a start of it is being made.
    _record(snap, CID_A, project="other", base_pin_reservation={"proj": None})
    rows = bc.census_rows(snap_dir=str(snap), canvas_rows=lambda: [])
    assert rows == [
        {"cid": CID_A, "project": "other", "can_land": True},
        {"cid": CID_A, "project": "proj", "can_land": True},
    ], rows


def test_a_closed_record_with_a_mark_of_a_start_that_gave_it_back_cannot_land(bc, snap):
    # The reconciliation of a refused start closes the record and leaves the mark standing on it: the proof
    # of over wins over the mark - a start that gave the record back is not a start in flight, and a refused
    # room must not hold the project's pin for life.
    _record(snap, CID_A, project="proj", closed="true", base_pin_reservation={"proj": None})
    rows = bc.census_rows(snap_dir=str(snap), canvas_rows=lambda: [])
    assert rows == [{"cid": CID_A, "project": "proj", "can_land": False}], rows


# --------------------------------------------------------------- the builder: a census that cannot be read is a refusal

def test_a_census_that_cannot_list_its_records_refuses(bc, tmp_path):
    target = tmp_path / "not-a-directory"
    target.write_text("a file where the records directory should be", encoding="utf-8")
    with pytest.raises(OSError, match="cannot list the goal records"):
        bc.census_rows(snap_dir=str(target), canvas_rows=lambda: [])


def test_a_census_that_cannot_read_a_record_refuses(bc, snap):
    _record(snap, CID_A, project="proj")
    (snap / (CID_B + ".goal.json")).write_text("{ not json", encoding="utf-8")
    with pytest.raises(OSError, match="cannot read the goal record of " + CID_B[:24]):
        bc.census_rows(snap_dir=str(snap), canvas_rows=lambda: [])


def test_a_canvas_reader_that_does_not_answer_a_list_of_rooms_refuses(bc, snap):
    for reader in ("not callable", lambda: {"cid": CID_A}, lambda: [42], lambda: [{"status": "running"}]):
        with pytest.raises(OSError):
            bc.census_rows(snap_dir=str(snap), canvas_rows=reader)


# --------------------------------------------------------------- the seam: the builder's rows feed the apply's guard

MAIN_SHA = "c3" * 20
NEXT_SHA = "d4" * 20


def _mirror_answer():
    return {"ok": True, "project": "proj", "source": {"kind": "git", "from": "mirror", "branch": "main",
                                                       "id": "proj-mirror-0000000000000001"},
            "top_level": "/srv/projects/proj", "common_dir": "/srv/projects/proj/.git",
            "heads": {"main": MAIN_SHA, "next": NEXT_SHA}, "source_heads": {"main": MAIN_SHA}}


def test_the_real_census_feeds_the_guard_and_an_over_room_lands_the_apply(bc, reg, bp, bs, ba, snap):
    reg.write({"theme": "dark"}, "bootstrap")
    got = bp.preview("proj", "main", _mirror_answer())
    assert got["ok"], got
    digest = got["preview"]["digest"]
    _record(snap, CID_A, project="proj", merged="true")
    got = ba.apply_selection("proj", "main", _mirror_answer(), digest,
                             census=lambda: bc.census_rows(snap_dir=str(snap), canvas_rows=lambda: []))
    assert got == {"ok": True, "project": "proj", "branch": "main", "revision": 1, "digest": digest}, got
    state, value = bs.read_pin("proj")
    assert state == bs.PINNED and value == {"project": "proj", "branch": "main", "revision": 1}, (state, value)


def test_the_real_census_that_holds_a_living_room_refuses_the_apply(bc, reg, bp, bs, ba, snap):
    reg.write({"theme": "dark"}, "bootstrap")
    got = bp.preview("proj", "main", _mirror_answer())
    assert got["ok"], got
    _record(snap, CID_A, project="proj", branch="task/proj-t1")
    got = ba.apply_selection("proj", "main", _mirror_answer(), got["preview"]["digest"],
                             census=lambda: bc.census_rows(snap_dir=str(snap), canvas_rows=lambda: []))
    assert got["ok"] is False and got["refused"] == "rooms_open" and CID_A[:24] in got["problems"][0], got
    state, value = bs.read_pin("proj")
    assert state == "unpinned" and value == {"project": "proj", "revision": 0}, "a refusal writes nothing"


def test_the_real_census_that_cannot_be_read_is_the_static_refusal(bc, reg, bp, bs, ba, tmp_path):
    reg.write({"theme": "dark"}, "bootstrap")
    got = bp.preview("proj", "main", _mirror_answer())
    assert got["ok"], got
    got = ba.apply_selection("proj", "main", _mirror_answer(), got["preview"]["digest"],
                             census=lambda: bc.census_rows(snap_dir=str(tmp_path / "absent"), canvas_rows=lambda: []))
    assert got == {"ok": False, "refused": "no_census", "problems": ["the room census cannot be read"]}, got
    state, value = bs.read_pin("proj")
    assert state == "unpinned" and value == {"project": "proj", "revision": 0}, "a refusal writes nothing"


# --------------------------------------------------------------- the door: the in-flight reservation

def _record_of(records, snap, cid):
    path = records.goal_path(cid, str(snap))
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def test_the_reserve_with_the_gate_off_reads_no_store_and_clears_off_itself(reg, records, bc, snap):
    def no_store(project):
        pytest.fail("the store is read with the gate off")

    held = records.base_pin_reserve_start(["proj"], CID_A, read_pin=no_store)
    assert held == {"proj": None}, "the gate off: no pin facts, a start in flight"
    assert _record_of(records, snap, CID_A)["base_pin_reservation"] == {"proj": None}
    assert bc.census_rows(snap_dir=str(snap), canvas_rows=lambda: []) == \
        [{"cid": CID_A, "project": "proj", "can_land": True}], "the mark holds the way while the start is in flight"
    assert records.base_pin_clear_reservation(CID_A) is not None
    assert _record_of(records, snap, CID_A).get("base_pin_reservation") is None


def test_the_reserve_with_the_gate_on_carries_the_pin_the_store_confirms(reg, bs, records, snap):
    reg.write({"theme": "dark"}, "bootstrap")
    assert bs.pin("proj", "base", 0) == ("", 1)
    held = records.base_pin_reserve_start(["proj"], CID_A, enforce=True)
    assert held == {"proj": {"branch": "base", "revision": 1}}, held
    assert _record_of(records, snap, CID_A)["base_pin_reservation"] == held


def test_the_reserve_with_the_gate_on_carries_the_unpinned_receipt_not_a_guess(reg, records, snap):
    reg.write({"theme": "dark"}, "bootstrap")          # the store exists and confirms: unpinned at revision 0
    held = records.base_pin_reserve_start(["proj"], CID_A, enforce=True)
    assert held == {"proj": {"branch": "", "revision": 0}}, held


def test_a_store_that_cannot_be_read_refuses_the_reserve_and_writes_no_record(reg, records, snap):
    # The store file does not exist: UNREADABLE, not unpinned. A start over a pin nobody read is refused -
    # and a refusal leaves no record to hold the way.
    held = records.base_pin_reserve_start(["proj"], CID_A, enforce=True)
    assert held is None
    assert _record_of(records, snap, CID_A) is None


def test_the_policy_locks_are_taken_sorted_and_held_through_the_record_write(reg, records, snap):
    # The order every path keeps (`rigcore.common.policylock`), the safety of the reservation: the policy
    # locks, in sorted project order, all of them at once - and the record's own lock is taken while they
    # are STILL held. The durable mark is the write that closes the gap; a lock released before it leaves
    # exactly the gap open.
    import rigcore.common.basepinstore as store
    seen, record = [], records.goal_path(CID_A, str(snap))

    @contextlib.contextmanager
    def held(project):
        seen.append("take " + project)
        try:
            yield
        finally:
            seen.append((project, "give", os.path.exists(record)))
    facts = records.base_pin_reserve_start(["zeta", "proj", "zeta"], CID_A, enforce=True, policy_held=held,
                                           read_pin=lambda p: (store.UNPINNED, {"project": p, "revision": 0}))
    assert facts == {"proj": {"branch": "", "revision": 0}, "zeta": {"branch": "", "revision": 0}}, facts
    assert [s for s in seen if isinstance(s, str)] == ["take proj", "take zeta"], seen
    gave = {s[0]: s[2] for s in seen if isinstance(s, tuple)}
    assert gave == {"proj": True, "zeta": True}, \
        "the durable mark is written while every policy lock is still held, not after they are released"
    assert _record_of(records, snap, CID_A)["base_pin_reservation"] == facts


def test_a_mark_the_record_would_not_take_refuses_the_start_under_enforcement(reg, records, snap, monkeypatch):
    # The mark is the safety: a record that would not take it leaves the room invisible to the census for the
    # whole gap between the decision and the canvas's answer - so with enforcement on the answer is None (the
    # caller refuses), not `{}` (a dispatch made over an invisible room).
    reg.write({"theme": "dark"}, "bootstrap")
    monkeypatch.setattr(records._config, "base_pin_enforce", lambda: True)
    monkeypatch.setattr(records, "base_pin_reserve_room", lambda cid, facts: False)
    assert records.base_pin_reserve_start(["proj"], CID_A) is None
    assert _record_of(records, snap, CID_A) is None, "a refusal writes nothing: no half-written mark to hold the way"


def test_a_mark_the_record_would_not_take_does_not_refuse_with_the_gate_off(reg, records, snap, monkeypatch):
    # With the gate off no pin exists to move under a room: an unreadable record is a bookkeeping failure, not
    # a refusal, and the dispatch made no store read gains no new one.
    monkeypatch.setattr(records._config, "base_pin_enforce", lambda: False)
    monkeypatch.setattr(records, "base_pin_reserve_room", lambda cid, facts: False)
    assert records.base_pin_reserve_start(["proj"], CID_A, read_pin=lambda p: None) == {}
    assert _record_of(records, snap, CID_A) is None


def test_the_policy_lock_is_still_held_when_the_mark_is_written(reg, records, snap, monkeypatch):
    # The race itself, pinned behaviorally: at the moment the durable mark is written, the calling thread
    # still holds every policy lock the facts were read under. Asked of the lock's own per-thread
    # bookkeeping - the re-entrancy it documents - so no sleep and no file spelling decides it.
    import rigcore.common.basepinstore as store
    import rigcore.common.policylock as locks
    reg.write({"theme": "dark"}, "bootstrap")
    at_write = []

    def write(cid, facts):
        at_write.append(bool(getattr(locks._LOCAL, "held", None)))
        return True
    monkeypatch.setattr(records, "base_pin_reserve_room", write)
    held = records.base_pin_reserve_start(["proj"], CID_A, enforce=True,
                                          read_pin=lambda p: (store.UNPINNED, {"project": p, "revision": 0}))
    assert held == {"proj": {"branch": "", "revision": 0}}, held
    assert at_write == [True], \
        "the mark is written with the policy lock still held - a release before the write is the gap"


def test_a_holder_of_the_policy_lock_keeps_the_reservation_waiting(reg, records, snap):
    # The concurrency the lock is for, pinned with events (no sleep decides): the reservation and a pin's
    # move share one lock, so while another path holds it the reservation cannot read, cannot write and
    # cannot answer - no pin moves into the gap, and nothing is written while it waits.
    import threading
    import rigcore.common.basepinstore as store
    import rigcore.common.policylock as locks
    reg.write({"theme": "dark"}, "bootstrap")
    entered, release = threading.Event(), threading.Event()

    def holder():
        with locks.policy_held("proj", wait=10):
            entered.set()
            release.wait(timeout=10)
    taken = threading.Thread(target=holder)
    taken.start()
    assert entered.wait(timeout=10), "the holder never took the policy lock"
    result = {}

    def reserve():
        result["held"] = records.base_pin_reserve_start(["proj"], CID_A, enforce=True,
                                                        read_pin=lambda p: (store.UNPINNED, {"project": p, "revision": 0}))
    worker = threading.Thread(target=reserve)
    worker.start()
    worker.join(timeout=1.5)
    assert worker.is_alive(), "the reservation went ahead while another path held the policy lock"
    assert _record_of(records, snap, CID_A) is None, "nothing is written while the lock is held by another path"
    release.set()
    worker.join(timeout=15)
    taken.join(timeout=15)
    assert not worker.is_alive(), "the reservation never completed once the lock was free"
    assert result["held"] == {"proj": {"branch": "", "revision": 0}}, result
    assert _record_of(records, snap, CID_A)["base_pin_reservation"] == result["held"]


def test_the_panel_door_refuses_when_the_mark_cannot_be_written(reg, records, bc, snap, monkeypatch):
    # The door the panel's `_open_room` answers with: with the gate on and a record that would not take the
    # mark, the refusal names the mark - and it is a refusal, never a dispatch made over an invisible room.
    reg.write({"theme": "dark"}, "bootstrap")
    monkeypatch.setattr(records._config, "base_pin_enforce", lambda: True)
    monkeypatch.setattr(records, "base_pin_reserve_room", lambda cid, facts: False)
    facts, why = bc.reserve_start_for("proj", CID_A)
    assert facts == {} and "could not be reserved" in why and "would not take the mark" in why, (facts, why)
    assert _record_of(records, snap, CID_A) is None, "a refusal writes nothing: no half-written mark to hold the way"


def test_a_name_the_store_cannot_key_refuses_the_reserve_and_writes_nothing(reg, records, snap):
    def no_key(project):
        raise ValueError("the settings store cannot key %s" % project)

    with pytest.raises(ValueError):
        records.base_pin_reserve_start(["a"], CID_A, enforce=True, read_pin=no_key)
    assert _record_of(records, snap, CID_A) is None


def test_a_start_that_will_make_no_room_gives_the_record_back(reg, records, bc, snap):
    records.base_pin_reserve_room(CID_A, {"proj": None})
    records.base_pin_release_reservation(CID_A, "the gateway is down", gone=True)
    assert _record_of(records, snap, CID_A) is None, "the canvas confirmed the delete: the record is no room of any run"

    records.base_pin_reserve_room(CID_B, {"proj": None})
    records.base_pin_release_reservation(CID_B, "the gateway is down")
    row = _record_of(records, snap, CID_B)
    assert row["closed"] == "true" and row["unstarted"] == "the gateway is down", row
    assert bc.census_rows(snap_dir=str(snap), canvas_rows=lambda: []) == \
        [{"cid": CID_B, "project": "proj", "can_land": False}], "a closed room cannot land"


def test_clear_invents_no_record_for_a_room_that_never_had_one(reg, records, snap):
    assert records.base_pin_clear_reservation(CID_C) is None
    assert os.listdir(str(snap)) == [], "a room with no record is not invented to clear it"


def test_reservation_of_lists_what_the_mark_names(reg, records):
    assert records.base_pin_reservation_of(
        {"base_pin_reservation": {"b": None, "a": {"branch": "x", "revision": 2}}}) == \
        [("a", {"branch": "x", "revision": 2}), ("b", None)]
    assert records.base_pin_reservation_of({"project": "proj"}) == []


# --------------------------------------------------------------- the order, pinned in structure not by sleep

def _function(name):
    tree = ast.parse(open(RECORDS, encoding="utf-8").read())
    return next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)


def test_the_reserve_writes_the_record_inside_the_policy_locks():
    # The reservation's whole safety is the order: the policy locks, held, then the record's own lock taken
    # while they are held - never after them. The structural pin is the cheap one; the behavioral one above
    # (a record that already exists when each lock is released) is what would have caught the gap. The
    # enforcement branch is the one that matters: the gate-off path writes the mark with no policy read.
    node = _function("base_pin_reserve_start")
    with_node = next(n for n in ast.walk(node) if isinstance(n, ast.With)
                     and isinstance(n.items[0].context_expr, ast.Call)
                     and getattr(n.items[0].context_expr.func, "attr", "") == "ExitStack")
    writes = [n for n in ast.walk(node) if isinstance(n, ast.Call)
              and isinstance(n.func, ast.Name) and n.func.id == "base_pin_reserve_room"]
    held = [w for w in writes if with_node.lineno <= w.lineno <= with_node.end_lineno]
    assert held, "the record's own lock is taken only after the policy locks are released - that is the gap"
    assert with_node.lineno <= held[0].lineno and held[0].lineno <= with_node.end_lineno, \
        "the enforcement branch writes the mark while the policy locks are still held"


def test_the_records_write_never_asks_for_a_policy_lock():
    # The other half of the order: the writer of the mark takes only the record's own lock - a path that
    # held `goal_lock` while asking for `policy_held` would invert the documented order and deadlock the pin
    # against the record's sweep.
    node = _function("base_pin_reserve_room")
    names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
    attrs = {n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)}
    assert not (names & {"policy_held"} or attrs & {"policy_held", "policylock"}), \
        "base_pin_reserve_room asks for a policy lock it must not ask for"
