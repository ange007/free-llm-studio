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
    assert _lines("dispatch_task") <= 90, "dispatch_task was 479 lines; the preflight (118), room (105) and tag-and-brief (243) blocks left it"
    assert _function("_preflight").args.args[0].arg == "d"
    assert _function("_open_room").args.args[0].arg == "d"
    assert [a.arg for a in _function("_tag_and_brief").args.args] == ["d", "cid"]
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


CID = "11111111-2222-3333-4444-555555555555"
HOOKS = {"pre_tool_use": [{"matcher": "*", "hooks": [{"command": "guard"}]}]}


def _to_the_room(rs, monkeypatch, created=None, refused=None):
    """`_open_room` with every external call stubbed: a profile, a guard, a canvas that creates the room `CID` (or refuses)."""
    D = _before_the_room(rs, monkeypatch)
    monkeypatch.setattr(D._roomsweeps, "published_shape", lambda project: {})
    monkeypatch.setattr(D._roomsweeps, "serverkit_serves", lambda project: (False, ""))
    monkeypatch.setattr(D._brief, "task_front", lambda path: ({}, ""))
    monkeypatch.setattr(D._dispatch, "profile_for", lambda *a, **k: ("default", "why"))
    monkeypatch.setattr(D._dispatch, "resolve_agent_profile", lambda chosen: ("p1", "default", ""))
    monkeypatch.setattr(D._dispatch, "canvas_hooks", lambda: HOOKS)
    monkeypatch.setattr(D._attemptlane, "attempt_lane_rule", lambda project, task, task_path: ("free", "the first rung", "rule"))
    monkeypatch.setattr(D._dispatch, "room_spec", lambda *a, **k: {"spec": k})
    rs.canvas = lambda path, timeout=60: {"workspace": {"working_dir": "/workspace/proj"}, "tags": {"a": 1}}

    def create_room(spec, **kwargs):
        if refused:
            raise refused
        return created
    monkeypatch.setattr(D._dispatch, "create_room", create_room)
    d = D._Dispatch("t1", "proj", False, "", False)
    d.row, d.task_path, d.carried, d.freed = {"id": "t1", "boxes": 4, "todo": 1}, "/x/t1.md", None, ""
    return D, d


def test_the_room_phase_returns_the_cid_and_leaves_what_the_brief_phase_reads(review_server, monkeypatch):
    D, d = _to_the_room(review_server, monkeypatch, created={"id": CID, "keyed": "room-key", "key_why": "", "rig_lane": "free"})
    assert D._open_room(d) == CID
    assert (d.guard, d.keyed, d.key_why, d.lane, d.lane_why, d.lane_rule) == (HOOKS, "room-key", "", "free", "the first rung", "rule")
    assert (d.profile_name, d.workdir, d.branch, d.keep) == ("default", "/workspace/proj", "", {"a": "1"})
    assert d.boxes == " - 1 of its 4 boxes are still unchecked"
    assert d.branch_why == "the canvas reported no working directory"


def test_the_room_phase_refuses_with_no_guard_no_profile_and_a_room_the_canvas_refuses(review_server, monkeypatch):
    D, d = _to_the_room(review_server, monkeypatch, created={"id": CID})
    monkeypatch.setattr(D._dispatch, "canvas_hooks", lambda: None)
    body, status = D._open_room(d)
    assert status == 409 and body["error"].startswith("won't dispatch a room with no pre_tool_use guard: ")
    D, d = _to_the_room(review_server, monkeypatch, created={"id": CID})
    monkeypatch.setattr(D._dispatch, "resolve_agent_profile", lambda chosen: ("", "", "none offered"))
    assert D._open_room(d) == ({"ok": False, "error": "no profile to start with: none offered"}, 502)
    D, d = _to_the_room(review_server, monkeypatch, refused=None, created={"id": ""})
    assert D._open_room(d) == ({"ok": False, "error": "the canvas created a room and did not say which"}, 502)
    dropped = []
    D, d = _to_the_room(review_server, monkeypatch, refused=D._dispatch.RoomRefused(CID, "the gateway is down", kind="key"))
    monkeypatch.setattr(D._roomsweeps, "drop_room", lambda cid, why: dropped.append((cid, why)))
    assert D._open_room(d) == ({"ok": False, "error": "the gateway is down"}, 502)
    assert dropped == [(CID, "the gateway is down")]


def _to_the_brief(rs, monkeypatch, posts, unguarded=""):
    """`_tag_and_brief` for a room whose canvas reported no working directory (no tree to rename), every external call stubbed."""
    D, d = _to_the_room(rs, monkeypatch, created={"id": CID})
    d.keyed, d.key_why, d.lane, d.lane_why, d.lane_rule, d.profile_name = "room-key", "", "free", "the first rung", "rule", "default"
    d.boxes, d.guard, d.keep, d.workdir, d.branch, d.branch_why = "", HOOKS, {}, "", "", "the canvas reported no working directory"
    rs.post_json = lambda url, body=None, method="POST", timeout=60: posts.append((method, url.split("/api")[-1], body)) or {}
    rs._rigcore_records = None
    monkeypatch.setattr(D._parked, "load_rows", lambda snap: [])
    monkeypatch.setattr(D._parked, "brief_since", lambda *a, **k: None)
    monkeypatch.setattr(D._parked, "carried_findings", lambda *a, **k: ([], None))
    monkeypatch.setattr(D._brief, "worker_brief", lambda *a, **k: "the brief")
    monkeypatch.setattr(D._brief, "brief_language", lambda: "")
    monkeypatch.setattr(D._worktrees, "own_checkout", lambda workdir, project: False)
    monkeypatch.setattr(D._roomguard, "stamp_start_head", lambda *a, **k: None)
    monkeypatch.setattr(D._roomguard, "note_room_opened", lambda *a, **k: None)
    monkeypatch.setattr(D._roomguard, "room_guard_wired", lambda cid, guard: unguarded)
    monkeypatch.setattr(D._roomguard, "drop_unguarded_room", lambda *a, **k: "dropped")
    monkeypatch.setattr(D, "note_mechanisms_of_start", lambda *a, **k: None)
    return D, d


def test_the_brief_phase_sends_the_brief_then_runs_the_room_and_answers_what_the_block_answered(review_server, monkeypatch):
    posts = []
    D, d = _to_the_brief(review_server, monkeypatch, posts)
    body, status = D._tag_and_brief(d, CID)
    assert status == 200 and body == {
        "ok": True, "cid": CID, "url": D._rooms.CANVAS_UI % CID, "workdir": "", "branch": "", "branch_why": "the canvas reported no working directory",
        "base": "", "keyed": "room-key", "keyed_why_not": "", "outcome_tool": D._outcome.OUTCOME_TOOL, "outcome_tool_drift": "", "worktree": False}
    assert [(m, u) for m, u, _b in posts] == [("PATCH", "/conversations/" + CID), ("POST", "/conversations/%s/events" % CID), ("POST", "/conversations/%s/run" % CID)]
    assert posts[0][2] == {"tags": {"projects": "proj", "keyed": "room-key"}}
    assert posts[1][2]["run"] is False and posts[1][2]["content"][0]["text"] == "the brief"


def test_the_brief_phase_drops_a_room_whose_guard_is_not_in_force_and_says_a_brief_that_was_refused(review_server, monkeypatch):
    posts = []
    D, d = _to_the_brief(review_server, monkeypatch, posts, unguarded="the hook is not loaded")
    body, status = D._tag_and_brief(d, CID)
    assert status == 409 and body["cid"] == CID and "won't run a room whose guard is not in force: the hook is not loaded (dropped)" in body["error"]
    assert not [u for _m, u, _b in posts if u.endswith("/run")], "a room with no guard is never told to run"
    posts[:] = []
    D, d = _to_the_brief(review_server, monkeypatch, posts)
    review_server.post_json = lambda url, body=None, method="POST", timeout=60: (_ for _ in ()).throw(OSError("down")) if url.endswith("/events") else {}
    body, status = D._tag_and_brief(d, CID)
    assert status == 502 and body["cid"] == CID and "was created and keyed but would not take its brief: down" in body["error"]


def test_dispatch_task_joins_the_three_phases_in_order(review_server, monkeypatch):
    D = _before_the_room(review_server, monkeypatch)
    calls = []
    monkeypatch.setattr(D, "_preflight", lambda d: calls.append("preflight"))
    monkeypatch.setattr(D, "_open_room", lambda d: calls.append("open_room") or CID)
    monkeypatch.setattr(D, "_tag_and_brief", lambda d, cid: calls.append("tag_and_brief:" + cid) or ({"ok": True}, 200))
    assert D.dispatch_task("t1", "proj") == ({"ok": True}, 200)
    assert calls == ["preflight", "open_room", "tag_and_brief:" + CID]
    monkeypatch.setattr(D, "_open_room", lambda d: calls.append("refused") or ({"ok": False}, 409))
    del calls[:]
    assert D.dispatch_task("t1", "proj") == ({"ok": False}, 409) and calls == ["preflight", "refused"]
