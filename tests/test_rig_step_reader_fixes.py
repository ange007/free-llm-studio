"""Defects an independent review found in "only a working room holds its project" (commit 3f22bde9).

The bridge's start gate waited on event reads; the review stamp was shorter than a review; the heaviest measurement was not
stamped; one stamp slot let steps erase each other; an errored room that had just been resumed lost its hold; the events
window fell back to the room's creation; the Now page kept the old clock. Real rule and real stamp writer; only the canvas
and the goal directory are stubbed.
"""
import time

import pytest

import conftest

HOUR = 3600.0


def _places():
    from rigcore.common import places
    return places


def _event(kind, stamp, **extra):
    return dict({"kind": kind, "timestamp": stamp}, **extra)


# ------------------------------------------------------------------------------------------ the one reading of activity

def test_tag_writes_do_not_count_and_error_events_do():
    p = _places()
    tags = _event("ConversationStateUpdateEvent", "2026-10-12T21:55:17", key="tags")
    assert p.is_activity(tags) is False
    for kind in ("ConversationErrorEvent", "AgentErrorEvent", "MessageEvent", "ActionEvent"):
        assert p.is_activity(_event(kind, "2026-10-12T21:55:17")) is True
    assert p.is_activity(_event("ConversationStateUpdateEvent", "2026-10-12T21:55:17", key="execution_status")) is True
    error = _event("ConversationErrorEvent", "2026-10-12T06:19:00.1")
    assert p.last_step([tags, error]) == p.epoch("2026-10-12T06:19:00")


def test_a_page_with_no_activity_falls_back_to_its_oldest_event_then_to_creation():
    p = _places()
    page = [_event("ConversationStateUpdateEvent", "2026-10-12T21:55:17", key="tags"),
            _event("ConversationStateUpdateEvent", "2026-10-12T17:05:00", key="tags")]
    assert p.last_step(page, "2026-10-01T00:00:00Z") == p.epoch("2026-10-12T17:05:00")     # not the creation, 11 days older
    assert p.last_step([], "2026-10-01T00:00:00Z") == p.epoch("2026-10-01T00:00:00")
    assert p.last_step([], None) is None


# ------------------------------------------------------------------------------------------ the stamp: one key per kind

@pytest.fixture
def goals(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.records as records
    monkeypatch.setattr(records, "goal_path", lambda cid, snap_dir=None: str(tmp_path / (str(cid) + ".goal.json")))
    monkeypatch.setattr(records, "tags_recall", lambda cid: {})
    monkeypatch.setattr(records, "tags_mirror", lambda cid, row: None)
    records._TAGS_TRIED.clear()
    return records


def _read(tmp_path, cid):
    import json
    path = tmp_path / (cid + ".goal.json")
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def test_one_key_per_kind_so_clearing_one_leaves_the_others(goals, tmp_path):
    goals.save_goal("c2", {"task": "t"})
    goals.mark_step("c2", "gate", 1000)
    goals.mark_step("c2", "merge", 500)
    goals.end_step("c2", "merge")
    assert list(_read(tmp_path, "c2")["rig_step"]) == ["gate"]
    with goals.stepping("c2", "lint", 100):
        assert sorted(_read(tmp_path, "c2")["rig_step"]) == ["gate", "lint"]
    assert list(_read(tmp_path, "c2")["rig_step"]) == ["gate"]
    stamp = _read(tmp_path, "c2")["rig_step"]["gate"]
    assert 990 < stamp["until"] - stamp["at"] <= 1000, "the expiry comes from the step's own bound"
    goals.end_step("c2", "gate")
    assert "rig_step" not in _read(tmp_path, "c2") and _read(tmp_path, "c2")["task"] == "t"


def test_a_step_that_raises_clears_its_stamp(goals, tmp_path):
    goals.save_goal("c3", {"task": "t"})

    @goals.rig_step("merge", ttl_s=900)
    def merge(cid):
        assert "merge" in _read(tmp_path, cid)["rig_step"]
        raise RuntimeError("merge failed")
    with pytest.raises(RuntimeError):
        merge("c3")
    assert "rig_step" not in _read(tmp_path, "c3")


def test_stamping_a_room_with_no_record_creates_no_record(goals, tmp_path):
    """A record holding only the stamp would exist, and a record that exists keeps `recall_goal` from reading the room's tags."""
    with goals.stepping("ghost", "gate", 100):
        assert _read(tmp_path, "ghost") is None
    assert _read(tmp_path, "ghost") is None


# ------------------------------------------------------------------------------------------ the bridge's reader is quick and cached

@pytest.fixture
def canvas_mod(tmp_path):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.canvas as canvas
    from rigcore import common
    common.cache_drop("")
    canvas._STEP_DOWN[0] = 0.0
    return canvas


def test_a_slow_canvas_answers_unknown_at_once_and_is_asked_once_a_minute(canvas_mod, monkeypatch):
    calls = []

    def slow(method, url, what, **kw):
        calls.append(kw.get("timeout"))
        raise canvas_mod.CanvasUnavailable("timed out")
    monkeypatch.setattr(canvas_mod, "_send", slow)
    started = time.time()
    assert canvas_mod.room_step("room-a", "2026-10-11T15:57:21Z") is None
    assert canvas_mod.room_step("room-a", "2026-10-11T15:57:21Z") is None          # cached, None included
    assert canvas_mod.room_step("room-b", "2026-10-11T15:57:21Z") is None          # the canvas is known down: not tried
    assert calls == [canvas_mod.ROOM_STEP_TIMEOUT_S] and canvas_mod.ROOM_STEP_TIMEOUT_S <= 5
    assert time.time() - started < 2


def test_the_bridge_reader_uses_the_shared_reading(canvas_mod, monkeypatch):
    page = {"items": [_event("ConversationStateUpdateEvent", "2026-10-12T21:55:17", key="tags"),
                      _event("ConversationErrorEvent", "2026-10-12T06:19:00.1"),
                      _event("ActionEvent", "2026-09-30T10:00:00")]}

    class Answer:
        ok, text = True, "{}"

        def json(self):
            return page
    monkeypatch.setattr(canvas_mod, "_send", lambda *a, **kw: Answer())
    assert canvas_mod.room_step("room-c", "2026-09-01T00:00:00Z") == _places().epoch("2026-10-12T06:19:00")


def test_the_gate_reads_the_canvas_only_for_a_silent_room_with_a_project_that_nothing_else_settles(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.admission as admission
    fresh = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())

    def room(cid, status="paused", **tags):
        return {"id": cid, "execution_status": status, "updated_at": fresh, "created_at": fresh, "tags": tags}
    rooms = [room("handedovr", project="p"), room("noproject"), room("inflight1", project="p"),
             room("working01", "running", project="p"), room("silent001", project="p")]
    goals = {"handedovr": {"handed_over": True},
             "inflight1": {"rig_step": {"gate": {"at": time.time(), "until": time.time() + 600}}}}
    asked = []
    monkeypatch.setattr(admission._canvas, "conversations", lambda limit=10: rooms)
    monkeypatch.setattr(admission._canvas, "room_step", lambda cid, created="": asked.append(cid) or time.time() - 20 * HOUR)
    monkeypatch.setattr(admission._records, "recall_goal", lambda cid: goals.get(cid) or {})
    admission._GRANTS.clear()
    rows = {r["cid"]: r for r in admission.rooms()}
    assert asked == ["silent001"]
    assert rows["handedovr"]["holds"] is False and rows["silent001"]["holds"] is False
    assert rows["inflight1"]["holds"] is True and rows["working01"]["holds"] is True


# ------------------------------------------------------------------------------------------ the errored room just resumed

def test_an_errored_room_resumed_a_moment_ago_keeps_its_hold():
    """9d3b8a54: resumed 2026-10-12 06:19 and errored 0.1 s later, its last ActionEvent from 09-30. The error event is activity."""
    from rigcore.common import stale
    p = _places()
    page = [_event("ConversationStateUpdateEvent", "2026-10-12T06:19:30", key="tags"),
            _event("ConversationErrorEvent", "2026-10-12T06:19:00.1"),
            _event("ActionEvent", "2026-09-30T10:00:00")]
    then = p.last_step(page)
    room = {"status": "error", "last_step": then, "updated": "2026-10-12T06:19:30Z"}
    assert stale.error_hold_left_h(room, now=then + 0.1 * HOUR) > 5.5
    assert stale.error_hold_left_h(room, now=then + 7 * HOUR) == 0.0


def test_the_now_page_and_the_dispatcher_use_the_same_error_clock():
    from rigcore.panel import states
    now = time.time()
    fresh_updated = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now))
    row = {"cid": "e1", "status": "error", "updated": fresh_updated, "last_step": now - (states.ERROR_WINDOW_H + 1) * HOUR}
    assert states.room_state(row, now=now) is None            # a tag write bumped `updated`; the room has been dead longer
    assert states.room_state(dict(row, last_step=now - 0.1 * HOUR), now=now) is not None


# ------------------------------------------------------------------------------------------ a reviewer holds its task's place

def _conv(cid, status, **tags):
    return {"id": cid, "execution_status": status, "tags": tags}


def test_a_working_reviewer_room_holds_no_place_of_its_own_or_its_tasks():
    p = _places()
    task_room = p.room_row(_conv("taskroom1", "paused", task="t1", project="vicus"), stale=True)
    reading = p.room_row(_conv("review001", "running", reviewof="taskroom1", projects="vicus"), task="")
    assert task_room["holds"] is False and reading["holds"] is True and reading["review_of"] == "taskroom1"
    assert p.admit([task_room, reading], ["vicus"], "t2", {"vicus": {"parallel_rooms": 1}}, None) is None
    working = p.room_row(_conv("taskroom2", "running", task="t3", project="vicus"))
    assert p.admit([working, reading], ["vicus"], "t2", {"vicus": {"parallel_rooms": 1}}, None)["rooms"][0]["cid"] == "taskroom2"
    assert list(p.places_of([working])) == ["t3"]


# ------------------------------------------------------------------------------------------ every heavy step is stamped

@pytest.fixture
def stamps(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.records as records
    events = []
    monkeypatch.setattr(records, "mark_step", lambda cid, kind, ttl_s=None: events.append(("mark", cid, kind, ttl_s)))
    monkeypatch.setattr(records, "end_step", lambda cid, kind: events.append(("end", cid, kind)))
    return events


def test_the_check_is_stamped_and_the_stamp_is_cleared_when_it_raises(stamps, monkeypatch):
    import rigcore.gate.check as check

    def boom(*a, **kw):
        raise RuntimeError("boom")
    monkeypatch.setattr(check, "restore_retired_tree", boom)
    with pytest.raises(RuntimeError):
        check._run_check("c1", {}, "cmd", "p", "h")
    assert stamps[0][:3] == ("mark", "c1", "measurement") and stamps[0][3] >= check.STEP_TIMEOUT_S
    assert stamps[-1] == ("end", "c1", "measurement")


def test_the_full_suite_is_stamped_with_a_bound_from_its_own_timeouts(stamps, monkeypatch):
    import rigcore.gate.tests as tests_gate
    monkeypatch.setattr(tests_gate._records, "recall_goal", lambda cid: {"worktree": True})
    monkeypatch.setattr(tests_gate._git, "branch_head", lambda cid, app: "h1")
    monkeypatch.setattr(tests_gate._check, "restore_retired_tree", lambda *a, **kw: "")
    monkeypatch.setattr(tests_gate._records, "is_library_project", lambda app: False)

    def boom(*a, **kw):
        raise RuntimeError("serverkit died")
    monkeypatch.setattr(tests_gate._serverkit, "sk_call", boom)
    with pytest.raises(RuntimeError):
        tests_gate.gate_run("c1", "p")
    assert stamps[0][:3] == ("mark", "c1", "gate") and stamps[0][3] >= 1500
    assert stamps[-1] == ("end", "c1", "gate")


def test_the_component_suite_is_stamped(stamps, monkeypatch):
    import rigcore.gate.tests as tests_gate
    monkeypatch.setattr(tests_gate, "_component_gate_run",
                        lambda project, key, cid=None, branch=None, report=None, ref=None, target=None: (True, "ok", "", "full"))
    assert tests_gate.component_gate_run("components/x", "k", cid="c1") == (True, "ok", "", "full")
    assert [e[:3] for e in stamps] == [("mark", "c1", "component"), ("end", "c1", "component")] and stamps[0][3] >= 1500


@pytest.mark.parametrize("fn,tool,kind", [("validate_gate_run", "validate_code", "validate"), ("lint_gate_run", "lint_code", "lint"),
                                          ("autofix_gate_run", "autofix_code", "autofix")])
def test_validate_lint_and_autofix_are_stamped_around_their_one_call(stamps, monkeypatch, fn, tool, kind):
    import rigcore.gate.validate as validate
    monkeypatch.setattr(validate._records, "recall_goal", lambda cid: {"branch": "b", "projects": ["p"], "worktree": True})
    monkeypatch.setattr(validate._records, "row_projects", lambda row: ["p"])
    monkeypatch.setattr(validate._git, "branch_head", lambda cid, p: "h")
    monkeypatch.setattr(validate, "changed_code_file_paths", lambda p, b: ["a.py"])

    def boom(name, args, timeout=0):
        assert name == tool
        raise RuntimeError("died")
    monkeypatch.setattr(validate._serverkit, "sk_call", boom)
    with pytest.raises(RuntimeError):
        getattr(validate, fn)("c1")
    assert [e[:3] for e in stamps] == [("mark", "c1", kind), ("end", "c1", kind)]


def test_the_merge_paths_are_stamped_even_when_they_raise(stamps, monkeypatch):
    import rigcore.merge.conflicts as conflicts
    import rigcore.merge.finish as finish

    def down(*a, **kw):
        raise RuntimeError("no canvas in a test")
    for name in ("oh_post", "oh_get", "send_message"):
        monkeypatch.setattr(conflicts._canvas, name, down, raising=False)
    monkeypatch.setattr(conflicts._records, "recall_goal", down)
    for fn, args, kind in ((conflicts.apply_conflict_patch, ("c1", "p", "b", None, "t"), "conflict_patch"),
                           (finish.git_finish_branch, ("c1", "p", "b", "t"), "merge")):
        del stamps[:]
        try:
            fn(*args)
        except Exception:                                              # noqa: BLE001 - only the stamps matter here
            pass
        assert stamps[0][:3] == ("mark", "c1", kind) and stamps[0][3] >= 1800
        assert stamps[-1] == ("end", "c1", kind)
