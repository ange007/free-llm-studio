"""A project the owner stopped is not given rooms (2026-10-18: "dispatch dry mode is global, not per project; there is no 'stop a project'").

A project hold is the task hold (`test_task_hold_2026_10_18`) with task `*` in the same store: `holds.active` answers the task's own hold, else its
project's, so every gate that asks "is this task held" - `parked.owner_hold_detail` (the dispatcher's `judge_task`), `admission.parked_hold`
(`may_start`, `may_resume`), `task_hold_refusal` / `task_hold_why` (heirs, findings rooms, fix rounds) - answers held for every task of it with no
second rule. `project_usable` skips the project with one line; `pause_rooms` (default off) makes the parkhold sweep pause the rig's running rooms.
Tier 1.
"""
import json
import os
import time

import conftest
import test_task_hold_2026_10_18 as T
from test_task_hold_2026_10_18 import _fresh_rigcore, _open_gate, _room, gate   # noqa: F401 - the same fixtures, the same world

NOW = T.NOW
PROJECT, TASK, OTHER = T.PROJECT, T.TASK, "pie-js-33-another-task"
PROJ = ("project held by claude", "проєкт зупинено: claude")     # the sentence in either language the rig runs in


def _proj(text):
    return any(words in text for words in PROJ)


def _stop(state, who="claude", why="freezing it", hours=4, pause=False, project=PROJECT):
    entry, refusal = state["H"].hold(state["folder"], project, state["H"].PROJECT, who, why, hours, extra={"pause_rooms": pause})
    assert not refusal, refusal
    return entry


# ------------------------------------------------------------------------------------------------ the store

def test_a_project_hold_is_the_same_entry_with_task_star_and_answers_for_every_task_of_the_project(tmp_path):
    holds = T.holds
    folder = str(tmp_path)
    entry, refusal = holds.hold(folder, PROJECT, holds.PROJECT, "claude", "freezing it", now=NOW, extra={"pause_rooms": True})
    assert refusal == "" and entry == {"project": PROJECT, "task": "*", "who": "claude", "why": "freezing it", "since": NOW, "until": NOW + 4 * 3600,
                                       "pause_rooms": True}
    assert json.loads(open(os.path.join(folder, holds.FILE), encoding="utf-8").read())[PROJECT + "/*"] == entry
    assert holds.active(folder, PROJECT, TASK, now=NOW + 60) == entry and holds.active(folder, PROJECT, OTHER, now=NOW + 60) == entry
    assert holds.active(folder, "libs/other", TASK, now=NOW + 60) is None, "another project is not stopped"
    assert holds.is_project(entry) and holds.pauses_rooms(entry)
    assert holds.pauses_rooms(dict(entry, pause_rooms=False)) is False and holds.pauses_rooms({"task": TASK}) is True, "a task hold always pauses"


def test_a_tasks_own_hold_is_answered_ahead_of_its_projects_and_the_sentence_names_the_project(tmp_path):
    holds = T.holds
    folder = str(tmp_path)
    holds.hold(folder, PROJECT, holds.PROJECT, "claude", "freeze", now=NOW)
    mine, _ = holds.hold(folder, PROJECT, TASK, "codex", "this one by hand", now=NOW)
    assert holds.active(folder, PROJECT, TASK, now=NOW)["who"] == "codex" == mine["who"]
    assert holds.active(folder, PROJECT, OTHER, now=NOW)["who"] == "claude"
    text = holds.sentence(holds.active(folder, PROJECT, OTHER, now=NOW), now=NOW)
    assert _proj(text) and "UTC" in text and text.endswith("freeze")
    bare = holds.sentence({"task": "*", "who": "claude", "until": NOW + 3600}, now=NOW)
    assert _proj(bare) and bare.endswith("UTC"), "no why: nothing after the time"
    assert not _proj(holds.sentence({"task": TASK, "who": "claude", "until": NOW + 3600}, now=NOW)), "a task hold says 'taken'"


def test_release_expiry_and_a_second_holder_work_for_a_project_as_for_a_task(tmp_path):
    holds = T.holds
    folder = str(tmp_path)
    holds.hold(folder, PROJECT, holds.PROJECT, "claude", hours=2, now=NOW)
    entry, refusal = holds.hold(folder, PROJECT, holds.PROJECT, "codex", now=NOW + 60)
    assert entry is None and "held by claude" in refusal
    assert holds.give_back(folder, PROJECT, holds.PROJECT, now=NOW + 120) is True
    assert holds.active(folder, PROJECT, TASK, now=NOW + 120) is None, "released: every task is free again"
    holds.hold(folder, PROJECT, holds.PROJECT, "claude", hours=1, now=NOW)
    assert holds.active(folder, PROJECT, TASK, now=NOW + 2 * 3600) is None, "lapsed by itself"
    assert holds.clean(folder, now=NOW + 2 * 3600) == 1


def test_the_one_reading_answers_held_for_a_task_of_a_held_project(tmp_path):
    holds, parked = T.holds, T.parked
    folder = str(tmp_path)
    parked.park(folder, PROJECT, TASK, "same_red", "the same red line twice", "ad90de1a", "task/x", now=NOW - 100)
    holds.hold(folder, PROJECT, holds.PROJECT, "claude", "freeze", now=NOW)
    for task in (TASK, OTHER):
        kind, why = parked.owner_hold_detail([], parked.read_parks(folder), PROJECT, task, None, folder=folder, now=NOW + 1)
        assert kind == "held" and _proj(why), (task, kind, why)
    assert parked.owner_hold_detail([], {}, "libs/other", TASK, None, folder=folder, now=NOW + 1)[0] == ""
    assert parked.owner_hold_detail([], parked.read_parks(folder), PROJECT, TASK, None, folder=folder, now=NOW + 5 * 3600)[0] == "same_red"


# ------------------------------------------------------------------------------------- every gate refuses it

def test_every_gate_refuses_a_task_of_a_held_project_and_release_restores_them(gate, monkeypatch):    # noqa: F811
    _open_gate(gate, monkeypatch)
    A, holds = gate["A"], gate["H"]
    monkeypatch.setattr(A._canvas, "oh_get", lambda path: {"execution_status": "paused", "tags": {}})
    gate["goal"] = {"bbbbbbbb": {"task": OTHER, "projects": [PROJECT]}, "cccccccc": {"task": OTHER, "projects": [PROJECT], "owner_started": True}}
    monkeypatch.setattr(A._records, "row_projects", lambda row: row.get("projects") or [])
    monkeypatch.setattr(A._records, "clear_operator_stop", lambda cid, snap_dir=None: False)
    monkeypatch.setattr(A._hooks, "room_gate", lambda cid, row, tags, operator=False: (True, ""))
    assert A.parked_hold([PROJECT], OTHER) == ("", "") and A.may_resume("bbbbbbbb", grant=False)[0] is True
    _stop(gate)
    for task in (TASK, OTHER):
        kind, why = A.parked_hold([PROJECT], task)
        assert kind == "held" and _proj(why) and "freezing it" in why, task
        ok, refusal = A.may_start([PROJECT], task, replaces="aaaaaaaa", grant=False)
        assert not ok and _proj(refusal), "an heir, a fix round, a transient resume"
        assert not A.may_start([PROJECT], task, grant=False)[0], "a new room too"
        assert A.may_start([PROJECT], task, reviewer=True, grant=False)[0] and A.may_start([PROJECT], task, owner=True, grant=False)[0]
        assert A.may_start([PROJECT], task, operator=True, grant=False)[0]
        told = A.task_hold_refusal([PROJECT], task, replaces="ba8ed6fb-0000")
        assert _proj(told)
        assert A.task_hold_why(PROJECT, task, {}, False, {}, gate["P"].read_parks(gate["folder"]), [], T.OPEN_FILE) == told, "what the fix sweep asks"
    assert gate["marked"] == [] and gate["told"] == [], "no park mark on a predecessor: the hold lapses, a mark would not"
    ok, refusal = A.may_resume("bbbbbbbb", grant=False)
    assert not ok and _proj(refusal)
    assert A.may_resume("bbbbbbbb", grant=False, operator=True)[0] and A.may_resume("cccccccc", grant=False)[0], "the operator and the holder's own room"
    assert A.parked_hold(["libs/other"], TASK) == ("", ""), "another project"
    assert holds.give_back(gate["folder"], PROJECT, holds.PROJECT) is True
    assert A.parked_hold([PROJECT], TASK) == ("", "") and A.task_hold_refusal([PROJECT], OTHER, replaces="ba8ed6fb-0000") == ""
    assert A.may_start([PROJECT], OTHER, replaces="aaaaaaaa", grant=False)[0] and A.may_resume("bbbbbbbb", grant=False)[0]


def test_the_dispatcher_skips_a_held_project_with_one_clear_line_and_judge_task_would_hold_each_task(tmp_path):
    import importlib
    import test_scout as S
    S._repo(tmp_path, {"small-1": S.SMALL})
    ad = S._ad(tmp_path)
    ad.GOAL_DIR = str(tmp_path / "goals")
    os.makedirs(ad.GOAL_DIR)
    ad.run_read = lambda what: {} if what == "parks" else []
    holds = importlib.import_module("rigcore.common.holds")
    assert not ad.project_usable(S.PROJECT, {}, {}, {}, {})[1].startswith("project held by"), "free: nothing said about a hold"
    holds.hold(ad.GOAL_DIR, S.PROJECT, holds.PROJECT, "claude", "freezing it", hours=2)
    usable, why, category = ad.project_usable(S.PROJECT, {}, {}, {}, {})
    assert usable is False and category == "held" and why.startswith("project held by claude until ") and why.endswith("UTC - freezing it"), why
    assert ad.hold_code(why) == "project_held"
    import rigcore.panel.holds as panel_holds
    assert panel_holds.line("project_held", why).startswith(("the project was stopped by claude", "проєкт зупинив claude")) and "project_held" in panel_holds.UNBLOCK
    assert "claude" in ad.task_owner_hold(S.PROJECT, "small-1", {}), "and a task asked on its own (a fix round, the panel's start) is held by the same rule"
    holds.give_back(ad.GOAL_DIR, S.PROJECT, holds.PROJECT)
    assert ad.task_owner_hold(S.PROJECT, "small-1", {}) == ""


# ------------------------------------------------------------------------------------- the sweep: pause_rooms

def _three_rooms(gate):
    gate["rows"] = [_room("22514e8d-0000"), _room("dddddddd-0", owner_started=True), _room("eeeeeeee-0", review_of="22514e8d"),
                    dict(_room("ffffffff-0"), task=OTHER)]
    gate["status"] = {"22514e8d-0000": "running", "dddddddd-0": "running", "eeeeeeee-0": "running", "ffffffff-0": "running"}


def test_the_running_rooms_of_a_held_project_go_on_unless_pause_rooms_is_on(gate):      # noqa: F811
    entry = _stop(gate, pause=False)
    _three_rooms(gate)
    assert gate["K"].sweep_parked_rooms(dry_run=True) == 0 and gate["K"].sweep_parked_rooms() == 0
    assert gate["paused"] == [] and gate["noted"] == []
    gate["H"].give_back(gate["folder"], PROJECT, gate["H"].PROJECT)
    entry = _stop(gate, pause=True)
    assert gate["K"].sweep_parked_rooms(dry_run=True) == 2 and gate["paused"] == []
    assert gate["K"].sweep_parked_rooms() == 2
    assert sorted(gate["paused"]) == ["22514e8d-0000", "ffffffff-0"], "every rig room of every task of the project; not the owner's own, not a reviewer"
    assert gate["saved"]["22514e8d-0000"]["park_paused"] == {"kind": "held", "at": entry["since"]}
    assert sorted(cid for cid, _ in gate["noted"]) == ["22514e8d-0000", "ffffffff-0"]
    text = dict(gate["noted"])["22514e8d-0000"]
    assert "claude" in text and "freezing it" in text and "task/x" in text and text.startswith(("project held: claude", "проєкт зупинено: claude"))
    gate["rows"] = [_room("22514e8d-0000", park_paused=gate["saved"]["22514e8d-0000"]["park_paused"])]
    gate["status"] = {"22514e8d-0000": "running"}                      # resumed by the owner: it stands, once per hold
    assert gate["K"].sweep_parked_rooms() == 0


def test_a_task_hold_still_pauses_with_its_own_note_beside_a_project_hold_without_pause(gate):    # noqa: F811
    _stop(gate, pause=False)
    gate["H"].hold(gate["folder"], PROJECT, TASK, "codex", "this one by hand")
    _three_rooms(gate)
    assert gate["K"].sweep_parked_rooms() == 1
    (cid, text), = gate["noted"]
    assert cid == "22514e8d-0000" and text.startswith(("taken: codex", "взято: codex")), "the task's own hold pauses; the project's rooms go on"


# ------------------------------------------------------------------------------------- the projects page

def test_the_projects_answer_carries_the_project_hold_of_each_project():
    import rigcore.panel.projects as projects
    tasks = {PROJECT: {"open": [], "done": [], "done_recent": []}, "libs/other": {"open": [], "done": [], "done_recent": []}}
    held = [{"project": PROJECT, "task": "*", "who": "claude", "why": "freezing it", "until": NOW + 3600, "pause_rooms": True, "text": "project held by claude"},
            {"project": "libs/other", "task": "a-task", "who": "codex", "text": "taken by codex"}]
    answer = projects.projects_answer(tasks, holds=held, now=NOW)
    by = {p["project"]: p for p in answer["projects"]}
    assert by[PROJECT]["held"] == {"who": "claude", "why": "freezing it", "until": NOW + 3600, "pause_rooms": True, "text": "project held by claude"}
    assert by["libs/other"]["held"] is None, "a task hold is not the project's"
    assert all(p["held"] is None for p in projects.projects_answer(tasks, now=NOW)["projects"])
