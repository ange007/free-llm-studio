"""rig-panel-2026-10-26-scratch-does-not-start-from-base.

The owner's "з нуля" on components/pie-js pie-js-30-...-s4 reset the task branch to the base (tag attempt/.../1), yet room f9ace640 was cut
from 7da63aad's `refs/rig/best` checkpoint 7b9f8b7 (`redispatch_base`: the earlier attempt "ended badly"), and the red_gate_same park the
dispatch had skipped paused the room after 7 calls (`review.parkhold`). "З нуля" now means the base, lifts what the owner's "clear" lifts
(one `cleared_on`) and the room is the owner's own start (`owner_started`), which the parked-rooms sweep leaves running."""
import inspect

import pytest


def _to_the_scratch_step(rs, monkeypatch, kind, resets, cleared, clear_ok=True):
    import rigcore.panel.dispatching as D
    rs.lane_pause = lambda: None
    rs._onbase = None
    rs.rig_origin = None
    rs.dash_tasks = lambda: {"proj": {"open": [{"id": "t1", "boxes": 0, "todo": 0}]}}
    # The base pin gate's store read (the settings store these tests never create reads UNREADABLE - a refusal):
    # confirmed unpinned, the legacy base resolution these tests have always meant.
    monkeypatch.setattr(D._basepinstore, "read_pin", lambda project: (D._basepinstore.UNPINNED, {"project": project, "revision": 0}))
    monkeypatch.setattr(D._worktrees, "carried_base", lambda project, task: None)
    monkeypatch.setattr(D._roomguard, "dispatch_project_guard", lambda *a, **k: None)
    monkeypatch.setattr(D._worktrees, "room_preflight", lambda project: ([], []))
    monkeypatch.setattr(D._roomsweeps, "refresh_shapes", lambda why: (True, "ok"))
    monkeypatch.setattr(D._roomsweeps, "published_shape", lambda project: {})
    monkeypatch.setattr(D._roomsweeps, "serverkit_serves", lambda project: (False, ""))
    monkeypatch.setattr(D._dispatch, "profile_for", lambda *a, **k: ("default", "why"))
    monkeypatch.setattr(D._dispatch, "resolve_agent_profile", lambda chosen: ("p1", "default", ""))
    monkeypatch.setattr(D._dispatch, "canvas_hooks", lambda: {"pre_tool_use": []})
    monkeypatch.setattr(D._pageactions, "task_dispatch_hold_detail", lambda project, task: (kind, "parked for the owner (%s)" % kind if kind else ""))
    monkeypatch.setattr(D, "clear_task", lambda project, task, label: cleared.append(label) or (("abc123", "") if clear_ok else ("", "no front matter")))
    # the reset is refused here, so the test stops before a room is asked of the canvas
    monkeypatch.setattr(D._worktrees, "reset_task_branch", lambda project, task: resets.append(task) or (False, "stopped by the test"))
    return D


@pytest.mark.parametrize("kind", ["red_gate_same", "ladder", "rejected", "attempts_day"])
def test_scratch_lifts_a_park_the_owners_clear_lifts(review_server, monkeypatch, kind):
    resets, cleared = [], []
    D = _to_the_scratch_step(review_server, monkeypatch, kind, resets, cleared)
    answer, status = D.dispatch_task("t1", "proj", from_scratch=True)
    assert cleared == ["task cleared (from a clean base)"] and resets == ["t1"]
    assert status == 409 and "stopped by the test" in answer["error"]


@pytest.mark.parametrize("kind", ["attempts", "ready_unmerged", ""])
def test_scratch_writes_no_clear_where_a_clear_lifts_nothing(review_server, monkeypatch, kind):
    resets, cleared = [], []
    D = _to_the_scratch_step(review_server, monkeypatch, kind, resets, cleared)
    D.dispatch_task("t1", "proj", from_scratch=True)
    assert cleared == [] and resets == ["t1"]


def test_a_failed_clear_resets_nothing(review_server, monkeypatch):
    resets, cleared = [], []
    D = _to_the_scratch_step(review_server, monkeypatch, "red_gate_same", resets, cleared, clear_ok=False)
    answer, status = D.dispatch_task("t1", "proj", from_scratch=True)
    assert status == 409 and "could not be cleared" in answer["error"] and resets == []


def test_scratch_is_never_cut_from_a_checkpoint_and_is_the_owners_start(review_server):
    import rigcore.panel.dispatching as D
    body = inspect.getsource(D._open_room) + inspect.getsource(D._tag_and_brief)   # dispatch_task is cut into phases: the text is in these
    assert "fresh_base = None if from_scratch else _worktrees.redispatch_base(project, task)" in body
    assert body.index("clear_task(") < body.index("_worktrees.reset_task_branch(")
    assert "owner_started=True" in body


def test_the_sweep_leaves_the_owners_scratch_room_running():
    import rigcore.review.parkhold as parkhold
    assert parkhold._own_work({"owner_started": True}) and not parkhold._own_work({})


def test_start_anyway_and_scratch_share_one_clear(review_server):
    import rigcore.panel.rungates as G
    body = inspect.getsource(G.run_now)
    assert "_dispatching.clear_task(" in body and "_rigcore_taskfile.edit(" not in body
