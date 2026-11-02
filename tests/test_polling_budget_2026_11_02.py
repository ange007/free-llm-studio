"""The polling budget (2026-11-02, docs/research/2026-11-02-cpu-burners.md): what the rig may ask per room per refresh. Tier 1, no network."""
import time

import pytest
from types import SimpleNamespace

import conftest  # noqa: F401
from rigcore import git
from rigcore import records
from rigcore.common import diskcache
from rigcore import room as room_mod
from rigcore.common import state as _state
from rigcore.panel import dash_rooms as dr
from rigcore.panel import taskrows
from rigcore.review import independence


# ------------------------------------------------------------------ 1. the room list asks once per change

def _panel(monkeypatch, activity=None):
    calls = {"count": 0, "activity": 0}

    def canvas(path, timeout=30):
        calls["count"] += 1
        return 7

    def act(token):
        calls["activity"] += 1
        return {"spend": 1.5}

    fake = SimpleNamespace(canvas=canvas, room_keys=SimpleNamespace(activity=activity or act))
    monkeypatch.setattr(dr, "_legacy_panel", fake)
    dr._ASKED.clear()
    return calls


def test_a_stopped_room_that_did_not_change_costs_no_request_on_the_next_build(monkeypatch):
    calls = _panel(monkeypatch)
    conv = {"id": "aaaa1111", "updated_at": "2026-11-02T10:00:00Z", "execution_status": "finished"}
    mine = {"token": "tok"}
    assert dr._room_counts(conv, mine) == (7, {"spend": 1.5})
    assert dr._room_counts(conv, mine) == (7, {"spend": 1.5})
    assert calls == {"count": 1, "activity": 1}
    dr._room_counts(dict(conv, updated_at="2026-11-02T10:05:00Z"), mine)           # it moved: asked again
    assert calls == {"count": 2, "activity": 2}
    dr._room_counts(dict(conv, execution_status="paused"), mine)                    # its status moved too
    assert calls["count"] == 3


def test_a_live_room_is_asked_at_most_once_a_minute_and_a_failed_answer_is_not_kept(monkeypatch):
    calls = _panel(monkeypatch)
    live = {"id": "bbbb2222", "updated_at": "t1", "execution_status": "running"}
    dr._room_counts(live, {})
    dr._room_counts(dict(live, updated_at="t2"), {})                                # newer, but within the minute
    assert calls["count"] == 1
    seen, _at, steps, did = dr._ASKED["bbbb2222"]
    dr._ASKED["bbbb2222"] = (seen, time.time() - dr.LIVE_TTL_S - 1, steps, did)
    dr._room_counts(live, {})
    assert calls["count"] == 2

    def refuse(token):
        raise RuntimeError("gateway down")
    _panel(monkeypatch, activity=refuse)
    dr._room_counts({"id": "cccc3333", "updated_at": "t", "execution_status": "finished"}, {"token": "k"})
    assert "cccc3333" not in dr._ASKED


def test_the_room_memory_is_bounded(monkeypatch):
    _panel(monkeypatch)
    for number in range(dr._ASKED_MAX + 50):
        dr._room_counts({"id": "r%d" % number, "updated_at": "t", "execution_status": "finished"}, {})
    assert len(dr._ASKED) <= dr._ASKED_MAX


# ------------------------------------------------------------------ 2. one alias, one spend read per pass

def test_a_spend_alias_is_read_once_within_the_ttl_and_a_failure_is_not_kept(monkeypatch):
    reads = []
    monkeypatch.setattr(independence, "_read_spend_rows", lambda alias, days=3, call=None: reads.append(alias) or [{"served": "m"}])
    independence._SPEND_ROWS.clear()
    assert independence.fetch_spend_rows("room-x") == independence.fetch_spend_rows("room-x")
    assert reads == ["room-x"]
    independence.fetch_spend_rows("room-x", days=5)
    assert reads == ["room-x", "room-x"]
    monkeypatch.setattr(independence, "_read_spend_rows", lambda alias, days=3, call=None: reads.append(alias))   # None: unreadable
    independence.fetch_spend_rows("room-y")
    independence.fetch_spend_rows("room-y")
    assert reads.count("room-y") == 2


# ------------------------------------------------------------------ 3. /api/tasks is served from a short keep

def test_tasks_cached_builds_once_through_the_panels_warm_cache(monkeypatch):
    keep, built = {}, []

    def warm(key, ttl, produce):
        if key not in keep:
            keep[key] = produce()
        return keep[key]
    monkeypatch.setattr(taskrows, "_legacy_panel", SimpleNamespace(cached_warm=warm))
    monkeypatch.setattr(taskrows, "tasks", lambda: built.append(1) or [{"task": "t", "cid": "c", "projects": ["p"]}])
    assert taskrows.tasks_cached() == taskrows.tasks_cached()
    assert taskrows.current_attempts() == {("", "t"): "c"}
    assert len(built) == 1


# ------------------------------------------------------------------ 4. a plan is counted once a minute, by every process

def _plan_post(sent, counted="3\n", found="/p/proj/docs/plans/PLAN-a.md\n"):
    def post(path, body):
        sent.append(body["command"])
        return {"stdout": found} if body["command"].startswith("find") else {"stdout": counted}
    return post


def test_open_plan_items_resolves_the_path_once_and_counts_once_per_ttl(monkeypatch):
    sent = []
    monkeypatch.setattr(records._canvas, "oh_post", _plan_post(sent))
    assert records.open_plan_items(["proj"], ["PLAN-a.md"]) == 3
    assert records.open_plan_items(["proj"], ["PLAN-a.md"]) == 3
    assert len(sent) == 2                                                     # one find + one grep for any number of asks
    monkeypatch.setattr(records, "PLAN_COUNT_TTL_S", 0)                       # the count expired: the path is still known
    assert records.open_plan_items(["proj"], ["PLAN-a.md"]) == 3
    assert len(sent) == 3 and sent[2].startswith("if [ -f")


def test_two_fresh_processes_share_the_plan_count(monkeypatch):
    """goal-watch is a new process every few seconds: nothing in memory survives, so the second ask must be answered from the state folder."""
    sent = []
    monkeypatch.setattr(records._canvas, "oh_post", _plan_post(sent))
    assert records.open_plan_items(["proj"], ["PLAN-a.md"]) == 3
    records._common._CACHE.clear()                                            # a fresh process: no memory at all
    monkeypatch.setattr(records._canvas, "oh_post", lambda *a, **k: pytest.fail("a shell call for an answer the state folder holds"))
    assert records.open_plan_items(["proj"], ["PLAN-a.md"]) == 3


def test_a_plan_that_moved_is_found_again_once(monkeypatch):
    sent = []
    monkeypatch.setattr(records._canvas, "oh_post", _plan_post(sent))
    diskcache.disk_cached("plan-path:proj/PLAN-a.md", 3600, lambda: "/p/proj/PLAN-a.md")        # it lived in the root before it was closed

    def post(path, body):
        cmd = body["command"]
        if cmd.startswith("find"):
            return {"stdout": "/p/proj/docs/plans/PLAN-a.md\n"}
        return {"stdout": "skip\n" if "/p/proj/PLAN-a.md" in cmd else "0\n"}
    monkeypatch.setattr(records._canvas, "oh_post", post)
    assert records.open_plan_items(["proj"], ["PLAN-a.md"]) == 0
    assert diskcache.disk_cached("plan-path:proj/PLAN-a.md", 3600, lambda: None) == "/p/proj/docs/plans/PLAN-a.md"


# ------------------------------------------------------------------ 4b. a head and a hygiene file are read once per burst, by every process

def test_a_branch_head_is_read_once_per_ttl_and_fresh_reads_again(monkeypatch):
    sent = []

    def post(path, body):
        sent.append(body["command"])
        return {"stdout": "h%d\n" % len(sent)}
    monkeypatch.setattr(git._canvas, "oh_post", post)
    assert [git.branch_head(None, "proj") for _ in range(5)] == ["h1"] * 5     # a burst of gate readers: one shell call
    assert len(sent) == 1
    assert git.branch_head(None, "proj", fresh=True) == "h2"                   # the rig just committed: the live head, and it is what is kept now
    assert git.branch_head(None, "proj") == "h2"
    clock = [time.time() + git.BRANCH_HEAD_TTL_S + 1]
    monkeypatch.setattr(diskcache.time, "time", lambda: clock[0])              # the TTL passed: a moved head is seen
    assert git.branch_head(None, "proj") == "h3"


def test_a_failed_head_read_is_not_kept(monkeypatch):
    monkeypatch.setattr(git._canvas, "oh_post", lambda *a, **k: None)
    assert git.branch_head(None, "proj") is None
    monkeypatch.setattr(git._canvas, "oh_post", lambda *a, **k: {"stdout": "abc\n"})
    assert git.branch_head(None, "proj") == "abc"


def test_a_projects_hygiene_file_is_read_once_per_ttl(monkeypatch):
    sent = []

    def post(path, body):
        sent.append(body["command"])
        return {"stdout": "# note\n*.tmp\n"}
    monkeypatch.setattr(git._canvas, "oh_post", post)
    assert git.hygiene_project_overrides("proj") == ["*.tmp"]
    assert git.hygiene_project_overrides("proj") == ["*.tmp"]
    assert len(sent) == 1


# ------------------------------------------------------------------ 4c. a branch's commit count and a task file are read once per burst, by every process

def test_a_branch_load_is_read_once_per_ttl_and_shared_by_fresh_processes(monkeypatch):
    sent = []

    def post(path, body):
        sent.append(body["command"])
        return {"stdout": "%d\n" % (3 + len(sent))}
    monkeypatch.setattr(git._canvas, "oh_post", post)
    assert [git.branch_load("proj", "task/x") for _ in range(4)] == [4] * 4        # a burst: one shell call
    git._common._CACHE.clear()                                                    # a fresh process: nothing in memory
    assert git.branch_load("proj", "task/x") == 4
    assert git.branch_load("other", "task/x") == 5                                # another project is another answer
    assert len(sent) == 2
    assert git.branch_load("proj", "task/x", fresh=True) == 6                    # a reader that acts on the count reads live, and it is what is kept now
    assert git.branch_load("proj", "task/x") == 6
    clock = [time.time() + git.BRANCH_LOAD_TTL_S + 1]
    monkeypatch.setattr(diskcache.time, "time", lambda: clock[0])
    assert git.branch_load("proj", "task/x") == 7


def test_a_branch_load_that_could_not_be_read_is_not_kept_and_a_missing_branch_is(monkeypatch):
    monkeypatch.setattr(git._canvas, "oh_post", lambda *a, **k: None)
    assert git.branch_load("proj", "task/x") is None
    monkeypatch.setattr(git._canvas, "oh_post", lambda *a, **k: {"stdout": "NEMAE\n"})
    assert git.branch_load("proj", "task/x") == -1
    monkeypatch.setattr(git._canvas, "oh_post", lambda *a, **k: pytest.fail("a missing branch is an answer, kept"))
    assert git.branch_load("proj", "task/x") == -1


def test_branch_is_empty_passes_fresh_down(monkeypatch):
    seen = []
    monkeypatch.setattr(git, "branch_load", lambda project, branch, fresh=False: seen.append(fresh) or 0)
    monkeypatch.setattr(git._records, "recall_goal", lambda cid: {"branch": "task/x", "projects": ["proj"]})
    assert git.branch_is_empty("c", None, None) is True
    assert git.branch_is_empty("c", None, None, fresh=True) is True
    assert seen == [False, True]


def test_a_task_file_is_read_once_per_ttl_shared_by_fresh_processes_and_a_failure_is_not_kept(monkeypatch):
    from rigcore import admission
    sent = []

    def post(path, body):
        sent.append(1)
        return {"stdout": "---\nid: t\nstatus: open\n---\nbody\n"}
    monkeypatch.setattr(admission._canvas, "oh_post", post)
    first = admission.task_file_state("proj", "t")
    assert first[0] and first[0].get("status") == "open" and first[2] is False
    admission._common._CACHE.clear()                                              # a fresh process
    assert admission.task_file_state("proj", "t") == first
    assert len(sent) == 1
    admission.task_file_state("proj", "t", fresh=True)
    assert len(sent) == 2
    monkeypatch.setattr(admission._canvas, "oh_post", lambda *a, **k: None)
    assert admission.task_file_state("proj", "gone-away") == (None, "", False)
    monkeypatch.setattr(admission._canvas, "oh_post", lambda *a, **k: {"stdout": "@@IN-DONE@@\n"})
    assert admission.task_file_state("proj", "gone-away") == ({}, "", True)       # the failure above was not kept


# ------------------------------------------------------------------ 5. a deleted room is not watched any more

def test_a_room_the_canvas_does_not_know_is_dropped_from_the_supervised_rooms(monkeypatch):
    saved = []
    monkeypatch.setattr(_state, "STATE", {"rooms": {"room:gone": {"conversation_id": "gone"}, "room:live": {"conversation_id": "live"}}, "bindings": {}})
    monkeypatch.setattr(_state, "save_state", lambda st: saved.append(1))
    assert records.drop_room_entries("gone") == 1
    assert list(_state.STATE["rooms"]) == ["room:live"] and saved == [1]
    assert records.drop_room_entries("gone") == 0
    monkeypatch.setattr(room_mod, "_GONE_TOLD", {"gone2"})
    _state.STATE["rooms"]["room:gone2"] = {"conversation_id": "gone2"}
    room_mod.conversation_gone("gone2")                                       # told before: still let go of
    assert "room:gone2" not in _state.STATE["rooms"]
