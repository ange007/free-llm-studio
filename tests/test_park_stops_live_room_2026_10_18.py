"""A task parked for the owner stops spending (2026-10-18).

Measured: pie-js-32-filter-entries-recomposite-the-whole-stack-s2-cach was parked by its ladder (room ad90de1a) and room 22514e8d, another room
of the same task, kept running for hours (3685 events). `admission.parked_hold` is the one reading of "parked" for every start and resume
(`may_start`, `may_resume`: a person's own act may override); `review.parkhold` pauses the rooms already running there. Tier 1.
"""
import os
import time

import pytest

import conftest

PROJECT, TASK = "pie-js", "pie-js-32-filter-entries"
OPEN_FILE = "---\nseverity: low\nacceptance: it passes\n---\n# the task\n"


@pytest.fixture
def gate(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.admission as A
    import rigcore.common.parked as P
    import rigcore.review.parkhold as H
    state = {"file": OPEN_FILE, "rows": [], "paused": [], "marked": [], "noted": [], "saved": {}, "status": {}}

    def read_file(project, task):
        meta, _body = A._taskfile.parse(state["file"])
        return A._taskfile.flat(meta), state["file"], False
    monkeypatch.setattr(A, "task_file_state", read_file)
    monkeypatch.setattr(P, "load_rows", lambda folder: state["rows"])
    monkeypatch.setattr(A._common, "log", lambda tag, text, *a, **k: None)
    monkeypatch.setattr(H._common, "log", lambda tag, text, *a, **k: None)
    monkeypatch.setattr(H._canvas, "conversations", lambda limit=10: [{"id": c, "execution_status": s} for c, s in state["status"].items()])
    monkeypatch.setattr(H._canvas, "oh_get", lambda path: {"execution_status": state["status"].get(path.rsplit("/", 1)[-1], "paused")})

    def interrupt(cid, action):
        assert action == "interrupt", "pause, not stop: the goal loop is kept"
        state["paused"].append(cid)
        state["status"][cid] = "paused"
    monkeypatch.setattr(H._canvas, "agent_control", interrupt)
    monkeypatch.setattr(H._records, "mark_operator_stop", lambda cid, why="stop", snap_dir=None: state["marked"].append((cid, why)) or True)
    monkeypatch.setattr(H._records, "update_goal", lambda cid, fn, light=False: state["saved"].setdefault(cid, {}).update((lambda r: (fn(r), r)[1])({})))
    monkeypatch.setattr(H._notify, "card_note", lambda cid, text, keyboard=None: state["noted"].append((cid, text)))
    os.makedirs(A._config.SNAP_DIR, exist_ok=True)
    state.update(A=A, P=P, H=H)
    return state


def _park(state, at=None):
    state["P"].park(state["A"]._config.SNAP_DIR, PROJECT, TASK, "same_red", "the same red line twice", "ad90de1a", "task/x", now=at or time.time())


def _room(cid, created="2026-10-18T08:00:00Z", **extra):
    return dict({"_cid": cid, "task": TASK, "project": PROJECT, "projects": [PROJECT], "branch": "task/x", "created": created}, **extra)


def test_parked_hold_reads_the_park_and_a_cleared_on_dated_today_lifts_it(gate):
    assert gate["A"].parked_hold([PROJECT], TASK) == ("", "")
    _park(gate)
    kind, why = gate["A"].parked_hold([PROJECT], TASK)
    assert kind == "same_red" and "ad90de1a" in why
    gate["file"] = OPEN_FILE.replace("severity: low", "cleared_on: %s\nseverity: low" % time.strftime("%Y-%m-%d", time.gmtime()))
    assert gate["A"].parked_hold([PROJECT], TASK) == ("", "")


def test_a_task_with_no_name_or_project_is_never_held(gate):
    _park(gate)
    assert gate["A"].parked_hold([PROJECT], "") == ("", "")
    assert gate["A"].parked_hold([], TASK) == ("", "")


def _open_gate(gate, monkeypatch):
    A = gate["A"]
    monkeypatch.setattr(A, "_canvas_rows", lambda: [])
    monkeypatch.setattr(A._records, "project_policy_all", lambda: {})
    monkeypatch.setattr(A, "rounds_waiting", lambda: [])
    monkeypatch.setattr(A, "task_done_refusal", lambda *a, **k: "")
    monkeypatch.setattr(A._places, "admit", lambda *a, **k: "")


def test_may_start_refuses_a_parked_task_but_not_a_reviewer_or_a_persons_start(gate, monkeypatch):
    _open_gate(gate, monkeypatch)
    A = gate["A"]
    assert A.may_start([PROJECT], TASK, replaces="aaaaaaaa", grant=False)[0] is True
    _park(gate)
    ok, why = A.may_start([PROJECT], TASK, replaces="aaaaaaaa", grant=False)
    assert not ok and why.startswith("parked for the owner (same_red")
    assert A.may_start([PROJECT], TASK, reviewer=True, grant=False)[0], "a reviewer serves the merge"
    assert A.may_start([PROJECT], TASK, owner=True, grant=False)[0], "the owner's explicit second room"
    assert A.may_start([PROJECT], TASK, operator=True, grant=False)[0], "a person's own resume"


def test_a_transient_resume_of_a_room_on_a_parked_task_is_refused_but_the_operators_is_not(gate, monkeypatch):
    _open_gate(gate, monkeypatch)
    A = gate["A"]
    monkeypatch.setattr(A._canvas, "oh_get", lambda path: {"execution_status": "paused", "tags": {}})
    monkeypatch.setattr(A._records, "recall_goal", lambda cid: {"task": TASK, "projects": [PROJECT]})
    monkeypatch.setattr(A._records, "row_projects", lambda row: row.get("projects") or [])
    monkeypatch.setattr(A._records, "clear_operator_stop", lambda cid, snap_dir=None: False)
    monkeypatch.setattr(A._hooks, "room_gate", lambda cid, row, tags, operator=False: (True, ""))
    assert A.may_resume("bbbbbbbb", grant=False)[0] is True
    _park(gate)
    ok, why = A.may_resume("bbbbbbbb", grant=False)
    assert not ok and "parked for the owner" in why
    assert A.may_resume("bbbbbbbb", grant=False, operator=True)[0]


def test_a_running_room_of_a_parked_task_is_paused_once_with_a_card_note(gate):
    _park(gate, at=time.mktime(time.strptime("2026-10-18 09:00:00", "%Y-%m-%d %H:%M:%S")) - time.timezone)
    gate["rows"] = [_room("22514e8d-0000"), _room("ad90de1a-0000")]
    gate["status"] = {"22514e8d-0000": "running", "ad90de1a-0000": "finished"}
    assert gate["H"].sweep_parked_rooms(dry_run=True) == 1
    assert gate["paused"] == []
    assert gate["H"].sweep_parked_rooms() == 1
    assert gate["paused"] == ["22514e8d-0000"]
    assert gate["marked"] == [("22514e8d-0000", "parked same_red")]
    assert gate["saved"]["22514e8d-0000"]["park_paused"]["kind"] == "same_red"
    assert len(gate["noted"]) == 1 and "same_red" in gate["noted"][0][1] and "task/x" in gate["noted"][0][1]
    gate["rows"] = [_room("22514e8d-0000", park_paused=gate["saved"]["22514e8d-0000"]["park_paused"])]
    gate["status"]["22514e8d-0000"] = "running"                       # the owner resumed it: it stands
    assert gate["H"].sweep_parked_rooms() == 0


def test_reviewers_merged_rooms_and_the_owners_own_room_are_not_paused(gate):
    _park(gate, at=time.mktime(time.strptime("2026-10-18 09:00:00", "%Y-%m-%d %H:%M:%S")) - time.timezone)
    gate["rows"] = [_room("aaaaaaaa-0", review_of="22514e8d"), _room("bbbbbbbb-0", merged=True),
                    _room("cccccccc-0", created="2026-10-18T10:00:00Z", owner_started=True)]
    gate["status"] = {c["_cid"]: "running" for c in gate["rows"]}
    assert gate["H"].sweep_parked_rooms() == 0 and gate["paused"] == []


def test_a_room_that_does_not_stop_is_not_marked_and_is_asked_again(gate, monkeypatch):
    _park(gate, at=time.mktime(time.strptime("2026-10-18 09:00:00", "%Y-%m-%d %H:%M:%S")) - time.timezone)
    gate["rows"] = [_room("22514e8d-0000")]
    gate["status"] = {"22514e8d-0000": "running"}
    monkeypatch.setattr(gate["H"]._canvas, "agent_control", lambda cid, action: None)   # the interrupt does nothing
    assert gate["H"].sweep_parked_rooms() == 0
    assert gate["marked"] == [] and gate["noted"] == []
    assert gate["H"].sweep_parked_rooms(dry_run=True) == 1


def test_nothing_running_means_no_work_and_the_gate_spaces_the_sweep(gate, monkeypatch):
    gate["rows"] = [_room("22514e8d-0000")]
    assert gate["H"].sweep_parked_rooms() == 0
    calls = []
    monkeypatch.setattr(gate["H"], "sweep_parked_rooms", lambda: calls.append(1) or 0)
    gate["H"]._SWEPT_AT[0] = 0.0
    gate["H"].maybe_sweep_parked_rooms()
    gate["H"].maybe_sweep_parked_rooms()
    assert calls == [1]


def test_a_room_the_rig_made_after_the_park_is_paused_like_the_rest(gate):
    """daf6e88a: a continuation opened six minutes after the ladder parked its task, by the rig and not by the owner."""
    _park(gate, at=time.mktime(time.strptime("2026-10-18 03:18:00", "%Y-%m-%d %H:%M:%S")) - time.timezone)
    gate["rows"] = [_room("daf6e88a-0000", created="2026-10-18T03:24:31Z", inherit_of="22514e8d-0000", task_of="22514e8d-0000")]
    gate["status"] = {"daf6e88a-0000": "running"}
    assert gate["H"].sweep_parked_rooms() == 1
    assert gate["paused"] == ["daf6e88a-0000"]


def _heir_gate(gate, monkeypatch, record, tag=""):
    """`start_conversation` for an heir of a predecessor with the record and canvas tag as given; the call must end before any room is made."""
    import rigcore.dispatch as D
    monkeypatch.setattr(D._admission, "task_done_refusal", lambda *a, **k: "")
    monkeypatch.setattr(D, "projects_taken", lambda projects: [])
    monkeypatch.setattr(D._records, "recall_goal", lambda cid: dict(record))
    monkeypatch.setattr(D._canvas, "oh_get", lambda path, **kw: {"tags": {"task": tag} if tag else {}})
    monkeypatch.setattr(D._common, "log", lambda tag_, text, *a, **k: gate.setdefault("log", []).append(text))
    monkeypatch.setattr(D._admission, "may_start", lambda *a, **k: (False, "no place"))        # a start that passed the holds stops here
    return D


def test_an_heir_of_a_task_room_whose_task_cannot_be_named_does_not_start(gate, monkeypatch):
    """The gate and the ledger both key on the task name: with none, a parked task got an heir that nothing counted (daf6e88a, 6a396b94, 644d20c1)."""
    D = _heir_gate(gate, monkeypatch, {"branch": "task/pie-js-32-filter-entries-rec-22514e8d", "projects": [PROJECT]})
    assert D.start_conversation("go on", projects=[PROJECT], inherit_from="22514e8d-0000", role="heir") is None
    assert any("task cannot be named" in line for line in gate["log"]), "refused by the name check, not by the place gate"


def test_an_heir_is_asked_the_park_by_the_predecessors_canvas_tag_when_its_record_has_no_task(gate, monkeypatch):
    _park(gate)
    D = _heir_gate(gate, monkeypatch, {"branch": "task/x", "projects": [PROJECT]}, tag=TASK)
    assert D.start_conversation("go on", projects=[PROJECT], inherit_from="22514e8d-0000", role="heir") is None
    assert any("parked for the owner (same_red" in line for line in gate["log"]), "the park was asked, with the tag's task"


def test_a_room_without_a_task_branch_is_not_blocked_by_the_name_check(gate, monkeypatch):
    D = _heir_gate(gate, monkeypatch, {"branch": "openhands/abc", "projects": [PROJECT]})
    assert D.start_conversation("go on", projects=[PROJECT], inherit_from="22514e8d-0000", role="heir") is None
    assert not any("task cannot be named" in line for line in gate["log"]) and "no place" in " ".join(gate["log"])


def test_an_owners_start_is_marked_so_the_sweep_leaves_it_alone(gate, monkeypatch):
    D = _heir_gate(gate, monkeypatch, {})
    saved = []
    monkeypatch.setattr(D._records, "update_goal", lambda cid, fn, light=False: saved.append((lambda r: (fn(r), r)[1])({})))
    monkeypatch.setattr(D._backend, "is_canvas", lambda: True)
    monkeypatch.setattr(D, "room_spec", lambda *a, **k: type("Spec", (), {"room_cid": "r1"})())
    monkeypatch.setattr(D, "create_room", lambda spec: (_ for _ in ()).throw(RuntimeError("stop before the canvas")))
    monkeypatch.setattr(D._admission, "may_start", lambda *a, **k: (True, ""))
    for kwargs in ({"owner": True}, {"topic_by_caller": True}, {}):
        try:
            D.start_conversation("go", projects=[PROJECT], task="t", **kwargs)
        except RuntimeError:
            pass
    # The in-flight reservation (design 2026-11-27) writes its own save on the record before the start's
    # lineage save; the owner mark is read off the start's own saves, not the mark's.
    plain = [s for s in saved if "base_pin_reservation" not in s]
    assert [s.get("owner_started") for s in plain[-3:]] == [True, True, None]
