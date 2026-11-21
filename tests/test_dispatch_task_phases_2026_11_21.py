"""rig-panel-2026-11-21-dispatch-task-*: `dispatch_task` (479 lines on origin/future) is cut into named phases over a `_Dispatch` carrier, the way
`rigcore/loop.py` cut `events_loop`. Each phase holds the statements of its block unchanged; these tests pin that the phases exist, that
`dispatch_task` keeps only the lines that join them, and that a phase called with stubs answers what the block answered."""
import ast
import os

import pytest

DISPATCHING = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "devtools-stacks", "rig-core", "rigcore", "panel", "dispatching.py")


def _function(name):
    tree = ast.parse(open(DISPATCHING, encoding="utf-8").read())
    return next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)


def _lines(name):
    node = _function(name)
    return node.end_lineno - node.lineno + 1


def _before_the_room(rs, monkeypatch):
    """Every external call of the pre-room phase stubbed the way the dispatch tests do: nothing holds, nothing refuses."""
    import rigcore.panel.dispatching as D
    rs.lane_pause = lambda: None
    rs._onbase = None
    rs.rig_origin = None
    rs.dash_tasks = lambda: {"proj": {"open": [{"id": "t1", "boxes": 0, "todo": 0}]}}
    monkeypatch.setattr(D._worktrees, "carried_base", lambda project, task: None)
    monkeypatch.setattr(D._roomguard, "dispatch_project_guard", lambda *a, **k: None)
    monkeypatch.setattr(D._worktrees, "room_preflight", lambda project: ([], []))
    monkeypatch.setattr(D._roomsweeps, "refresh_shapes", lambda why: (True, "ok"))
    monkeypatch.setattr(D._pageactions, "task_dispatch_hold_detail", lambda project, task: ("", ""))
    return D


def test_dispatch_task_is_shorter_than_it_was_and_the_preflight_phase_exists():
    assert _lines("dispatch_task") <= 380, "dispatch_task was 479 lines; the preflight block (118 lines) left it"
    assert _function("_preflight").args.args[0].arg == "d"
    assert any(isinstance(n, ast.ClassDef) and n.name == "_Dispatch" for n in ast.parse(open(DISPATCHING, encoding="utf-8").read()).body)


def test_the_preflight_of_an_open_task_refuses_nothing_and_leaves_what_the_next_phase_reads(review_server, monkeypatch):
    D = _before_the_room(review_server, monkeypatch)
    d = D._Dispatch("t1", "proj", False, "", False)
    assert D._preflight(d) is None
    assert d.row == {"id": "t1", "boxes": 0, "todo": 0}
    assert d.task_path == os.path.join(review_server.PROJECTS_ROOT, "proj", "docs", "TASKS", "t1.md")
    assert d.carried is None and d.freed == ""


def test_the_preflight_refuses_a_task_with_no_open_file_with_the_same_body_and_status(review_server, monkeypatch):
    D = _before_the_room(review_server, monkeypatch)
    body, status = D._preflight(D._Dispatch("gone", "proj", False, "", False))
    assert status == 404 and body == D.refused_by("task", "no open task file gone in proj", 404)[0]


def test_the_preflight_refuses_a_held_task_and_a_paused_gateway(review_server, monkeypatch):
    D = _before_the_room(review_server, monkeypatch)
    monkeypatch.setattr(D._pageactions, "task_dispatch_hold_detail", lambda project, task: ("parked", "parked for the owner"))
    body, status = D._preflight(D._Dispatch("t1", "proj", False, "", False))
    assert status == 409 and body["gate"] == "hold" and body["code"] == "held" and body["kind"] == "parked"
    assert D._preflight(D._Dispatch("t1", "proj", True, "", False)) is None, "from_scratch is not asked for the hold"
    review_server.lane_pause = lambda: {"until": 0}
    body, status = D._preflight(D._Dispatch("t1", "proj", False, "", False))
    assert status == 409 and body["gate"] == "paused"


def test_dispatch_task_returns_the_refusal_of_the_preflight_unchanged(review_server, monkeypatch):
    D = _before_the_room(review_server, monkeypatch)
    assert D.dispatch_task("gone", "proj") == D.refused_by("task", "no open task file gone in proj", 404)
