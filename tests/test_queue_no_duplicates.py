"""The start queue made duplicate rooms (review of 2026-10-18).

A room with its own tree was refused for the project's old one-holder claim and queued as a plain new task - heirs and continuations
too, with no link to the room they continued. `queue_task` never deduped (38 copies of one stage task in a week), and goal-watch started
every copy with `force=True`, no task and no predecessor: each became a room on a fresh branch from base while a live room worked the
same task. Rooms with no task each took a project place of their own; `branch_task_id` matched a stage branch to its parent task.
"""
import os
import re
import time
import types

import pytest

import conftest

GOAL_WATCH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "studio-bridge", "goal-watch.py")


@pytest.fixture
def dispatch(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.dispatch as dispatch
    monkeypatch.setattr(dispatch._config, "SNAP_DIR", str(tmp_path / "snap"))
    return dispatch


def _queued(dispatch):
    return dispatch._fs.names(os.path.join(dispatch._config.SNAP_DIR, "queue"), ".json")


# ------------------------------------------------------------------------------------------ queue_task

def test_a_task_is_queued_once(dispatch):
    dispatch.queue_task("text", "t", ["p"], None, "busy", task="p-1-stage")
    dispatch.queue_task("text again", "t", ["p"], None, "busy", task="p-1-stage")
    assert len(_queued(dispatch)) == 1
    dispatch.queue_task("text", "t", ["p"], None, "busy", task="p-2-other")
    assert len(_queued(dispatch)) == 2
    dispatch.queue_task("text", "t", ["q"], None, "busy", task="p-1-stage")          # the same name in another project is another task
    assert len(_queued(dispatch)) == 3


def test_a_task_with_no_name_is_deduped_by_its_text(dispatch):
    dispatch.queue_task("same words", "t", ["p"], None, "busy")
    dispatch.queue_task("same words", "t", ["p"], None, "busy")
    assert len(_queued(dispatch)) == 1
    dispatch.queue_task("other words", "t", ["p"], None, "busy")
    assert len(_queued(dispatch)) == 2


# ------------------------------------------------------------------------------------------ start_conversation

def test_a_room_with_its_own_tree_asks_no_claim_and_a_continuation_is_never_queued(dispatch, monkeypatch):
    monkeypatch.setattr(dispatch._config, "NATIVE_WORKTREE", True)
    monkeypatch.setattr(dispatch, "projects_taken", lambda projects: [("p", "held-by")])
    queued = []
    monkeypatch.setattr(dispatch, "queue_task", lambda *a, **kw: queued.append(a))
    monkeypatch.setattr(dispatch._admission, "task_done_refusal", lambda *a, **kw: "stop here")      # ends the call after the claim step
    # its own tree: the old claim is not even asked, so the call reaches the next gate
    assert dispatch.start_conversation("x", "t", projects=["p"], task="p-1") is None
    assert queued == []
    # no tree of its own (a given directory) and the claim busy: a new task is queued, a continuation refused
    monkeypatch.setattr(dispatch._config, "NATIVE_WORKTREE", False)
    assert dispatch.start_conversation("x", "t", projects=["p"], task="p-1") is None
    assert len(queued) == 1 and queued[0][4].startswith("busy") and queued[0][4].count("held-by") == 1
    assert dispatch.start_conversation("x", "heir", projects=["p"], inherit_from="pred") is None
    assert dispatch.start_conversation("x", "fix", projects=["p"], parent="pred") is None
    assert dispatch.start_conversation("x", "rev", projects=["p"], of="pred", reviewer=True) is None
    assert len(queued) == 1, "a room that continues another must not become a plain new task"


def test_every_room_carries_the_task_of_the_room_it_serves(dispatch, monkeypatch):
    monkeypatch.setattr(dispatch._config, "NATIVE_WORKTREE", True)
    monkeypatch.setattr(dispatch._backend, "is_canvas", lambda: True)
    monkeypatch.setattr(dispatch._admission, "task_done_refusal", lambda *a, **kw: "")
    monkeypatch.setattr(dispatch._admission, "task_hold_refusal", lambda *a, **kw: "")
    monkeypatch.setattr(dispatch._admission, "may_start", lambda *a, **kw: (True, ""))
    dispatch._records.save_goal("pred-1", {"task": "p-9-stage", "projects": ["p"]})
    seen = []

    def spec_of(role, text, projects, **kw):
        seen.append(kw["room_cid"])
        return types.SimpleNamespace(room_cid=kw["room_cid"], lane="")

    def create(spec):
        seen.append(dict(dispatch._records.recall_goal(spec.room_cid) or {}))
        raise RuntimeError("stop after the create")
    monkeypatch.setattr(dispatch, "room_spec", spec_of)
    monkeypatch.setattr(dispatch, "create_room", create)
    for kw in ({"inherit_from": "pred-1"}, {"of": "pred-1"}, {"task": "p-3-own"}):
        seen.clear()
        with pytest.raises(RuntimeError, match="stop after the create"):
            dispatch.start_conversation("x", "t", projects=["p"], force=True, **kw)
        want = kw.get("task") or "p-9-stage"
        assert seen[1].get("task") == want, kw


# ------------------------------------------------------------------------------------------ goal-watch

def _next_queued(tmp_path, monkeypatch, entries, may_start, started):
    src = open(GOAL_WATCH, encoding="utf-8").read()
    body = src[src.index("def start_next_queued"):src.index("# rig-canvas-66 (2)")]
    folder = tmp_path / "queue"
    folder.mkdir(exist_ok=True)
    import json
    for name, entry in entries.items():
        (folder / name).write_text(json.dumps(entry), encoding="utf-8")
    b = types.SimpleNamespace(
        SNAP_DIR=str(tmp_path), claim_of=lambda p: ("", 0), claim_stale=lambda h: False, may_start=may_start,
        start_conversation=lambda text, **kw: started.append(kw) or {"id": "abcd1234"}, allowed_chats=lambda: [], say=lambda *a: None)
    ns = {"b": b, "os": os, "json": json, "time": time, "QUEUE_TTL_SECONDS": 86400, "QUEUE_RETRY_SECONDS": 300,
          "_dispatch": types.SimpleNamespace(NO_PLACE=[""], KEY_REFUSED=[""])}
    exec(compile(body, GOAL_WATCH, "exec"), ns)
    ns["start_next_queued"]()
    return sorted(os.listdir(folder))


def test_the_queue_starts_with_the_task_and_waits_while_a_room_is_on_it(tmp_path, monkeypatch):
    entry = {"text": "x", "title": "t", "projects": ["p"], "task": "p-1", "queued": time.time()}
    asked, started = [], []

    def refuse(projects, task, **kw):
        asked.append(task)
        return False, "кімната 136cb13d вже працює над цією задачею"
    assert _next_queued(tmp_path, monkeypatch, {"1.json": entry}, refuse, started) == ["1.json"]
    assert asked == ["p-1"] and started == []
    assert _next_queued(tmp_path, monkeypatch, {"1.json": entry}, lambda p, t, **kw: (True, ""), started) == []
    assert started[0]["task"] == "p-1" and started[0]["force"] is True


def test_a_queue_entry_older_than_the_setting_is_dropped_not_started(tmp_path, monkeypatch):
    old = {"text": "x", "title": "t", "projects": ["p"], "task": "p-1", "queued": time.time() - 2 * 86400}
    started = []
    assert _next_queued(tmp_path, monkeypatch, {"1.json": old}, lambda p, t, **kw: (True, ""), started) == []
    assert started == []


# ------------------------------------------------------------------------------------------ branch_task_id

def test_branch_task_id_matches_the_whole_task_name_only(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.handover as handover
    ls = "pie-js-40-parent.md\npie-js-40-parent-s2-stage.md\n"
    monkeypatch.setattr(handover._canvas, "oh_post", lambda path, body: {"stdout": ls})
    # a branch name is cut to a length: its body can be a prefix of a longer task name, which is not that task
    assert handover.branch_task_id("pie-js", "task/pie-js-pie-js-40-parent-s2-stage-aaaa1111") == "pie-js-40-parent-s2-stage"
    assert handover.branch_task_id("pie-js", "task/pie-js-pie-js-40-parent-aaaa1111") == "pie-js-40-parent"
    assert handover.branch_task_id("pie-js", "task/pie-js-pie-js-40-parent-s2-aaaa1111") == "", "a prefix must not name the parent task"


def test_the_queue_gate_is_asked_with_the_lane_the_room_starts_on(tmp_path, monkeypatch):
    """A queued start on a paid tier is a paid move for the run budget: the gate must be told the lane (the start itself is forced past the gate)."""
    entry = {"text": "x", "title": "t", "projects": ["p"], "task": "p-1", "tier": "strong", "queued": time.time()}
    asked = []

    def gate(projects, task, **kw):
        asked.append(kw.get("lane"))
        return False, "the run budget holds this task"
    started = []
    assert _next_queued(tmp_path, monkeypatch, {"1.json": entry}, gate, started) == ["1.json"] and started == []
    assert asked == ["strong"]
