"""2026-10-20, CT 109, components/pie-js (parallel-safe, two places): room 433bdfc1 opened on pie-js-30-s3 at 22:14; at 22:17 the next
tick picked the same task again (the panel's task row did not name the new room yet), the endpoint refused it 409 `working` ("a room is
working on this task"), and that was read as the project's fault: every pie-js task - pie-js-32-s4 among them, free since s3 merged at
22:34 - backed off 30 minutes. A room working THIS task is the task taken (`room_on_it`), and the endpoint saying so is occupancy, not a
project's fault. Tier 1, no network."""
import time

from test_rigcore_dispatcher import _load


def test_a_room_already_working_the_task_is_the_task_taken_not_an_overlap_to_measure(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    branches, explain = mods["branches"], mods["explain"]
    monkeypatch.setattr(branches, "room_branch_files", lambda project, branch, workdir="": [])     # a room just opened: nothing changed yet
    monkeypatch.setattr(branches, "task_named_paths", lambda project, task: ["src/a.ts"])
    holding = [{"cid": "433bdfc1", "branch": "b", "task": "pie-js-30-s3"}]
    said = branches.holding_overlap("components/pie-js", "pie-js-30-s3", holding)
    assert said == "room 433bdfc1 is on it" and explain.hold_code(said) == "room_on_it"
    assert branches.holding_overlap("components/pie-js", "pie-js-32-s4", holding) == "", "another task of the project still runs beside it"
    reviewer = [{"cid": "aaaaaaaa", "task": "pie-js-30-s3", "reviewer": True}]
    assert branches.holding_overlap("components/pie-js", "pie-js-30-s3", reviewer) == "", "a reviewer of the task takes nothing"


def test_the_endpoint_saying_a_room_works_the_task_is_occupancy_and_backs_no_project_off(tmp_path):
    _ad, mods = _load(tmp_path)
    panelio = mods["panelio"]
    reason = panelio.Refusal("a room is working on this task")
    reason.code = "working"
    state = {"last_attempt": {"at": time.time()}}
    kind, _why = panelio.apply_dispatch_refusal(state, "components/pie-js", 409, reason)
    assert kind == "occupied" and "project_backoff" not in state and "last_attempt" not in state
    kind, _why = panelio.apply_dispatch_refusal(state, "components/pie-js", 409, "no open task file")
    assert kind == "project" and state["project_backoff"]["components/pie-js"]["minutes"] == 30, "a real refusal still backs off"
