"""A task taken by hand is not given to rooms (2026-10-18, the owner: "do we have a way to pause tasks via MCP, e.g. when you or another agent takes
a task on yourselves?" - no).

`rigcore.common.holds` is the store (`task-holds.json` beside the parks: `{project, task, who, why, since, until}`, 4 h by default, 72 h at most,
an expired entry ignored and dropped by the next write). `parked.owner_hold_detail` answers `held` for it first of all, and that one reading is
what the dispatcher (`owner_hold`), the bridge (`task_hold_refusal`, `task_hold_why`: heirs, findings rooms, fix rounds) and the start/resume gate
(`parked_hold`: `may_start`, `may_resume`) already ask; `review.parkhold` pauses the rig's rooms running on the held task - not the holder's own.
Tier 1.
"""
import importlib
import json
import os
import time

import pytest

import conftest

NOW = 2_000_000_000.0
PROJECT, TASK = "pie-js", "pie-js-32-filter-entries"
OPEN_FILE = "---\nseverity: low\nacceptance: it passes\n---\n# the task\n"
holds = parked = None


@pytest.fixture(autouse=True)
def _fresh_rigcore():
    """The store's tests read `holds` and `parked` as module globals: a fresh import each, with the settings registry aimed at this test's own file."""
    global holds, parked
    conftest._purge_rigcore()
    holds = importlib.import_module("rigcore.common.holds")
    parked = importlib.import_module("rigcore.common.parked")
    conftest._point_registry()
    yield


def _file(folder):
    return json.loads(open(os.path.join(str(folder), holds.FILE), encoding="utf-8").read())


# ------------------------------------------------------------------------------------------------ the store

def test_a_hold_lasts_four_hours_by_default_and_names_who_why_since_and_until(tmp_path):
    entry, refusal = holds.hold(str(tmp_path), PROJECT, TASK, "claude", "doing it by hand", now=NOW)
    assert refusal == "" and entry == {"project": PROJECT, "task": TASK, "who": "claude", "why": "doing it by hand", "since": NOW, "until": NOW + 4 * 3600}
    assert _file(tmp_path)["%s/%s" % (PROJECT, TASK)] == entry
    assert holds.active(str(tmp_path), PROJECT, TASK, now=NOW + 3 * 3600)["who"] == "claude"
    assert holds.active(str(tmp_path), PROJECT, "another-task", now=NOW) is None


def test_the_length_is_the_asked_hours_never_more_than_72_and_the_setting_when_none_is_asked(tmp_path):
    folder = str(tmp_path)
    assert holds.hold(folder, PROJECT, "a", "x", hours=2, now=NOW)[0]["until"] == NOW + 2 * 3600
    assert holds.hold(folder, PROJECT, "b", "x", hours=500, now=NOW)[0]["until"] == NOW + 72 * 3600, "the longest hold is 72 h"
    for bad in (0, -3, "soon", None, float("nan")):
        assert holds.hold(folder, PROJECT, "c", "x", hours=bad, now=NOW)[0]["until"] == NOW + 4 * 3600, bad
    settings = holds._settings
    assert settings.BY_KEY["holds.default_hours"].default == 4 and settings.BY_KEY["holds.default_hours"].max == 72
    changed, refused = settings.write({"holds.default_hours": 6}, "test")
    assert not refused, refused
    assert holds.default_hours() == 6
    assert holds.hold(folder, PROJECT, "d", "x", now=NOW)[0]["until"] == NOW + 6 * 3600, "the setting is the TTL when none is named"


def test_an_expired_hold_is_ignored_by_every_reader_and_dropped_by_the_next_write(tmp_path):
    folder = str(tmp_path)
    holds.hold(folder, PROJECT, "old", "claude", hours=1, now=NOW)
    holds.hold(folder, PROJECT, "fresh", "claude", hours=4, now=NOW)
    later = NOW + 2 * 3600
    assert holds.active(folder, PROJECT, "old", now=later) is None
    assert sorted(holds.read_holds(folder, now=later)) == ["%s/fresh" % PROJECT], "listed: only the live one"
    assert "%s/old" % PROJECT in _file(tmp_path), "a read changes nothing on disk"
    assert holds.clean(folder, now=later) == 1
    assert sorted(_file(tmp_path)) == ["%s/fresh" % PROJECT]
    assert holds.clean(folder, now=later) == 0
    holds.hold(folder, PROJECT, "third", "claude", hours=1, now=NOW)
    holds.give_back(folder, PROJECT, "third", now=later + 4 * 3600)           # a write sweeps the expired "fresh" away too
    assert _file(tmp_path) == {}


def test_a_task_somebody_else_holds_is_not_overwritten_and_the_same_holder_extends_its_own(tmp_path):
    folder = str(tmp_path)
    holds.hold(folder, PROJECT, TASK, "claude", "first", hours=2, now=NOW)
    entry, refusal = holds.hold(folder, PROJECT, TASK, "codex", "me too", now=NOW + 60)
    assert entry is None and "held by claude" in refusal
    assert holds.active(folder, PROJECT, TASK, now=NOW + 60)["who"] == "claude"
    again, _ = holds.hold(folder, PROJECT, TASK, "claude", "still", hours=5, now=NOW + 3600)
    assert again["since"] == NOW and again["until"] == NOW + 3600 + 5 * 3600 and again["why"] == "still", "one continuous hold keeps its first time"
    taken, _ = holds.hold(folder, PROJECT, TASK, "codex", "after", now=NOW + 7 * 3600)
    assert taken["who"] == "codex", "the first holder's hold ran out: free"


def test_release_lets_the_task_go_and_says_whether_there_was_a_hold(tmp_path):
    folder = str(tmp_path)
    holds.hold(folder, PROJECT, TASK, "claude", now=NOW)
    assert holds.give_back(folder, PROJECT, TASK, now=NOW + 10) is True
    assert holds.active(folder, PROJECT, TASK, now=NOW + 10) is None
    assert holds.give_back(folder, PROJECT, TASK, now=NOW + 10) is False
    holds.hold(folder, PROJECT, TASK, "claude", hours=1, now=NOW)
    assert holds.give_back(folder, PROJECT, TASK, now=NOW + 7200) is False, "a lapsed hold is nothing to release"


def test_a_hold_needs_a_holder_and_a_task(tmp_path):
    assert holds.hold(str(tmp_path), PROJECT, TASK, "", now=NOW)[0] is None
    assert holds.hold(str(tmp_path), PROJECT, "", "claude", now=NOW)[0] is None
    assert not os.path.exists(os.path.join(str(tmp_path), holds.FILE))
    assert holds.active("", PROJECT, TASK) is None and holds.active(str(tmp_path), "", TASK) is None


def test_the_sentence_is_the_one_every_gate_and_card_shows(tmp_path):
    entry = {"who": "claude", "why": "rewriting the filter", "until": NOW + 4 * 3600}
    text = holds.sentence(entry, now=NOW)
    assert "claude" in text and "rewriting the filter" in text and time.strftime("%H:%M", time.gmtime(NOW + 4 * 3600)) in text and "UTC" in text
    assert "rewriting" not in holds.sentence({"who": "claude", "until": NOW + 3600}, now=NOW)
    assert time.strftime("%m-%d %H:%M", time.gmtime(NOW + 50 * 3600)) in holds.sentence({"who": "x", "until": NOW + 50 * 3600}, now=NOW), "more than a day away: with the date"


def test_the_one_reading_answers_held_first_and_no_cleared_on_lifts_it(tmp_path):
    folder = str(tmp_path)
    parked.park(folder, PROJECT, TASK, "same_red", "the same red line twice", "ad90de1a", "task/x", now=NOW - 100)
    holds.hold(folder, PROJECT, TASK, "claude", "by hand", now=NOW)
    parks = parked.read_parks(folder)
    kind, why = parked.owner_hold_detail([], parks, PROJECT, TASK, NOW + 99, folder=folder, now=NOW + 1)
    assert kind == "held" and "claude" in why, "ahead of the park, and a cleared_on dated after the park does not lift a hold"
    assert parked.owner_hold([], parks, PROJECT, TASK, None, folder=folder, now=NOW + 1) == why
    kind, _ = parked.owner_hold_detail([], parks, PROJECT, TASK, None, folder=folder, now=NOW + 5 * 3600)
    assert kind == "same_red", "the hold ran out: the park speaks again"
    assert parked.owner_hold_detail([], {}, PROJECT, TASK, None, now=NOW + 1)[0] == "", "no folder: no store to read, as before"


# ------------------------------------------------------------------------------------- every gate refuses it

@pytest.fixture
def gate(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.admission as A
    import rigcore.common.holds as H
    import rigcore.common.parked as P
    import rigcore.review.parkhold as K
    state = {"file": OPEN_FILE, "rows": [], "paused": [], "marked": [], "noted": [], "saved": {}, "status": {}, "goal": {}, "told": [], "log": []}

    def read_file(project, task):
        meta, _body = A._taskfile.parse(state["file"])
        return A._taskfile.flat(meta), state["file"], False
    monkeypatch.setattr(A, "task_file_state", read_file)
    monkeypatch.setattr(P, "load_rows", lambda folder: state["rows"])
    monkeypatch.setattr(A._common, "log", lambda tag, text, *a, **k: state["log"].append(text))
    monkeypatch.setattr(A._records, "recall_goal", lambda cid: state["goal"].get(cid, {}))
    monkeypatch.setattr(A._records, "update_goal", lambda cid, fn, light=False: state["marked"].append(cid))
    monkeypatch.setattr(A._records, "card_record_outcome", lambda cid, action, st, text, source, payload=None: state["told"].append((cid, text)))
    monkeypatch.setattr(K._canvas, "conversations", lambda limit=10: [{"id": c, "execution_status": s} for c, s in state["status"].items()])
    monkeypatch.setattr(K._canvas, "oh_get", lambda path: {"execution_status": state["status"].get(path.rsplit("/", 1)[-1], "paused")})

    def interrupt(cid, action):
        assert action == "interrupt", "pause, not stop: the goal loop is kept"
        state["paused"].append(cid)
        state["status"][cid] = "paused"
    monkeypatch.setattr(K._canvas, "agent_control", interrupt)
    monkeypatch.setattr(K._records, "mark_operator_stop", lambda cid, why="stop", snap_dir=None: state["marked"].append((cid, why)) or True)
    monkeypatch.setattr(K._records, "update_goal", lambda cid, fn, light=False: state["saved"].setdefault(cid, {}).update((lambda r: (fn(r), r)[1])({})))
    monkeypatch.setattr(K._notify, "card_note", lambda cid, text, keyboard=None: state["noted"].append((cid, text)))
    os.makedirs(A._config.SNAP_DIR, exist_ok=True)
    state.update(A=A, H=H, P=P, K=K, folder=A._config.SNAP_DIR)
    return state


def _take(state, who="claude", why="doing it by hand", hours=4):
    return state["H"].hold(state["folder"], PROJECT, TASK, who, why, hours)[0]


def _open_gate(gate, monkeypatch):
    A = gate["A"]
    monkeypatch.setattr(A, "_canvas_rows", lambda: [])
    monkeypatch.setattr(A._records, "project_policy_all", lambda: {})
    monkeypatch.setattr(A, "rounds_waiting", lambda: [])
    monkeypatch.setattr(A, "task_done_refusal", lambda *a, **k: "")
    monkeypatch.setattr(A._places, "admit", lambda *a, **k: "")


def test_parked_hold_answers_held_without_reading_the_task_file(gate, monkeypatch):
    assert gate["A"].parked_hold([PROJECT], TASK) == ("", "")
    _take(gate)
    monkeypatch.setattr(gate["A"], "task_file_state", lambda *a: 1 / 0)       # a hold needs no file and no `cleared_on`
    kind, why = gate["A"].parked_hold([PROJECT], TASK)
    assert kind == "held" and "claude" in why and "doing it by hand" in why
    assert gate["A"].parked_hold([PROJECT], "another-task") == ("", "")


def test_may_start_refuses_a_held_task_but_not_a_reviewer_the_owner_or_a_persons_start(gate, monkeypatch):
    _open_gate(gate, monkeypatch)
    A = gate["A"]
    assert A.may_start([PROJECT], TASK, replaces="aaaaaaaa", grant=False)[0] is True
    _take(gate)
    ok, why = A.may_start([PROJECT], TASK, replaces="aaaaaaaa", grant=False)
    assert not ok and "claude" in why, "a fix round, an heir, a transient resume: every start the bridge makes"
    assert not A.may_start([PROJECT], TASK, grant=False)[0], "a new room too"
    assert A.may_start([PROJECT], TASK, reviewer=True, grant=False)[0], "a reviewer serves the merge"
    assert A.may_start([PROJECT], TASK, owner=True, grant=False)[0] and A.may_start([PROJECT], TASK, operator=True, grant=False)[0]
    gate["H"].give_back(gate["folder"], PROJECT, TASK)
    assert A.may_start([PROJECT], TASK, replaces="aaaaaaaa", grant=False)[0] is True


def test_may_resume_refuses_a_room_on_a_held_task_but_not_the_operators_nor_the_holders_own_room(gate, monkeypatch):
    _open_gate(gate, monkeypatch)
    A = gate["A"]
    monkeypatch.setattr(A._canvas, "oh_get", lambda path: {"execution_status": "paused", "tags": {}})
    gate["goal"] = {"bbbbbbbb": {"task": TASK, "projects": [PROJECT]}, "cccccccc": {"task": TASK, "projects": [PROJECT], "owner_started": True}}
    monkeypatch.setattr(A._records, "row_projects", lambda row: row.get("projects") or [])
    monkeypatch.setattr(A._records, "clear_operator_stop", lambda cid, snap_dir=None: False)
    monkeypatch.setattr(A._hooks, "room_gate", lambda cid, row, tags, operator=False: (True, ""))
    assert A.may_resume("bbbbbbbb", grant=False)[0] is True
    _take(gate)
    ok, why = A.may_resume("bbbbbbbb", grant=False)
    assert not ok and "claude" in why
    assert A.may_resume("bbbbbbbb", grant=False, operator=True)[0]
    assert A.may_resume("cccccccc", grant=False)[0], "the room the holder started itself is the work being done"


def test_an_heir_a_findings_room_and_a_fix_round_are_refused_and_the_predecessor_is_not_marked_parked(gate):
    A = gate["A"]
    _take(gate)
    why = A.task_hold_refusal([PROJECT], TASK, replaces="ba8ed6fb-0000")
    assert "claude" in why
    assert gate["marked"] == [] and gate["told"] == [], "a park mark on the predecessor would outlive the hold"
    assert A.task_hold_refusal([PROJECT], TASK, replaces="ba8ed6fb-0000") == why and len([l for l in gate["log"] if "no further room" in l]) == 1, "told once"
    assert A.task_hold_refusal([PROJECT], TASK, operator=True) == "" and A.task_hold_refusal([PROJECT], TASK, reviewer=True) == ""
    fix = A.task_hold_why(PROJECT, TASK, {}, False, {}, gate["P"].read_parks(gate["folder"]), [], OPEN_FILE)     # what the fix sweep asks before a round
    assert fix == why
    gate["H"].give_back(gate["folder"], PROJECT, TASK)
    assert A.task_hold_refusal([PROJECT], TASK, replaces="ba8ed6fb-0000") == ""


def test_an_expired_hold_refuses_nothing(gate, monkeypatch):
    _open_gate(gate, monkeypatch)
    gate["H"].hold(gate["folder"], PROJECT, TASK, "claude", "x", 1, now=time.time() - 2 * 3600)
    assert gate["A"].parked_hold([PROJECT], TASK) == ("", "")
    assert gate["A"].task_hold_refusal([PROJECT], TASK, replaces="aaaaaaaa") == ""
    assert gate["A"].may_start([PROJECT], TASK, replaces="aaaaaaaa", grant=False)[0]


def test_the_dispatcher_does_not_pick_a_held_task(tmp_path):
    import test_scout as T
    T._repo(tmp_path, {"small-1": T.SMALL})
    ad = T._ad(tmp_path)
    ad.GOAL_DIR = str(tmp_path / "goals")
    os.makedirs(ad.GOAL_DIR)
    ad.run_read = lambda what: {} if what == "parks" else []
    assert ad.task_owner_hold(T.PROJECT, "small-1", {}) == ""
    holds_mod = importlib.import_module("rigcore.common.holds")
    holds_mod.hold(ad.GOAL_DIR, T.PROJECT, "small-1", "claude", "by hand")
    assert "claude" in ad.task_owner_hold(T.PROJECT, "small-1", {}), "judge_task refuses with this sentence (`owner_hold`)"


# ------------------------------------------------------------------------------------- the sweep

def _room(cid, created="2026-10-18T08:00:00Z", **extra):
    return dict({"_cid": cid, "task": TASK, "project": PROJECT, "projects": [PROJECT], "branch": "task/x", "created": created}, **extra)


def test_a_running_rig_room_of_a_held_task_is_paused_once_with_the_holders_note_but_the_holders_own_room_is_not(gate):
    entry = _take(gate, "claude", "rewriting the filter by hand")
    gate["rows"] = [_room("22514e8d-0000"), _room("dddddddd-0", owner_started=True), _room("eeeeeeee-0", review_of="22514e8d"), _room("ad90de1a-0000")]
    gate["status"] = {"22514e8d-0000": "running", "dddddddd-0": "running", "eeeeeeee-0": "running", "ad90de1a-0000": "finished"}
    assert gate["K"].sweep_parked_rooms(dry_run=True) == 1 and gate["paused"] == []
    assert gate["K"].sweep_parked_rooms() == 1
    assert gate["paused"] == ["22514e8d-0000"], "the rig's room only: not the holder's own, not a reviewer, not a finished room"
    assert ("22514e8d-0000", "parked held") in gate["marked"]
    assert gate["saved"]["22514e8d-0000"]["park_paused"] == {"kind": "held", "at": entry["since"]}
    (cid, text), = gate["noted"]
    assert cid == "22514e8d-0000" and "claude" in text and "rewriting the filter by hand" in text and "task/x" in text
    assert text.startswith(("взято: claude", "taken: claude"))
    gate["rows"] = [_room("22514e8d-0000", park_paused=gate["saved"]["22514e8d-0000"]["park_paused"])]
    gate["status"] = {"22514e8d-0000": "running"}                      # resumed by the owner: it stands
    assert gate["K"].sweep_parked_rooms() == 0
    gate["H"].give_back(gate["folder"], PROJECT, TASK)
    _take(gate, "codex", "a second hold")                              # a NEW hold is a new reason: the room is paused again
    assert gate["K"].sweep_parked_rooms() == 1


def test_nothing_is_paused_once_the_hold_ran_out_and_the_sweep_drops_the_leftover(gate):
    gate["H"].hold(gate["folder"], PROJECT, TASK, "claude", "x", 1, now=time.time() - 2 * 3600)
    gate["rows"] = [_room("22514e8d-0000")]
    gate["status"] = {"22514e8d-0000": "running"}
    assert gate["K"].sweep_parked_rooms() == 0 and gate["paused"] == []
    assert gate["H"].read_holds(gate["folder"]) == {}
    assert json.loads(open(os.path.join(gate["folder"], gate["H"].FILE), encoding="utf-8").read()) == {}, "cleaned from the file"


def test_a_park_still_pauses_with_its_own_note(gate):
    gate["P"].park(gate["folder"], PROJECT, TASK, "same_red", "the same red line twice", "ad90de1a", "task/x", now=time.time())
    gate["rows"] = [_room("22514e8d-0000")]
    gate["status"] = {"22514e8d-0000": "running"}
    assert gate["K"].sweep_parked_rooms() == 1
    assert "same_red" in gate["noted"][0][1] and gate["saved"]["22514e8d-0000"]["park_paused"]["kind"] == "same_red"
