"""A finished room's work is not lost between the agent (which cannot commit) and the bridge (which does).

rig-bridge-2026-10-04-a-finished-room-with-uncommitted-work-is-settled-as-empty and
rig-audit-2026-10-04-the-audit-deletes-a-finished-room-before-the-bridge-commits-its-work.

The agent may not commit, so a finished room's branch is empty until the bridge's ending pass commits what sits in
its tree. Three readers took that for "the room did nothing": goal-watch settled it as empty for six hours,
room-failures recorded `no-commits` -> `gave-up-early` (and the next dispatch started from another base), and
room-outcome-audit deleted the room. The bridge now RECORDS its look at the tree (`left_work_state`), and the other
two wait for it (`rigcore.records.work_pending`).
"""
import json
import os
import re
import time

import conftest
from rigcore import records

GOAL_WATCH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "studio-bridge", "goal-watch.py")
FAILURES = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "room-failures")


# ------------------------------------------------------------------------------------------ the predicate

def test_work_pending_reads_the_bridges_recorded_look():
    now = time.time()
    row = {"branch": "task/x"}
    assert records.work_pending({}, branch="main", ended_at=now) is False            # not a task branch
    assert records.work_pending({"branch": "task/x", "review_of": "c"}, ended_at=now) is False
    assert records.work_pending(row, ended_at=now - 60) is True                       # no look yet, inside the grace
    assert records.work_pending(row, ended_at=now - 3 * 3600) is False                # grace over: nothing waits forever
    assert records.work_pending(row, ended_at=now - 3 * 3600, grace=None) is True     # a deleter has no grace
    for state in ("committed", "clean"):
        done = dict(row, left_work_state=state, left_work_at=now)
        assert records.work_pending(done, ended_at=now - 30, grace=None) is False
    for state in ("unread", "refused"):
        assert records.work_pending(dict(row, left_work_state=state, left_work_at=now), ended_at=now - 30,
                                    grace=None) is True
    stale = dict(row, left_work_state="clean", left_work_at=now - 3600)               # an earlier ending's look
    assert records.work_pending(stale, ended_at=now, grace=None) is True


# ------------------------------------------------------------------------------------------ goal-watch

def _run_pass(module):
    src = open(GOAL_WATCH, encoding="utf-8").read()
    src = re.sub(r"loader = .*?loader\.exec_module\(b\)\n", "", src, flags=re.S)
    ns = {"b": module, "__name__": "goal_watch_under_test"}
    exec(compile(src, GOAL_WATCH, "exec"), ns)
    if ns.get("_lock") is not None:
        ns["_lock"].close()
    return ns


def _finished_room(bridge, cid, dirty, commit):
    m = bridge.module
    m.save_goal(cid, {"objective": "do the thing", "projects": ["kontrl"], "branch": "task/x", "title": "x"})
    bridge.router.routes["oh_get:/conversations/%s" % cid] = {"execution_status": "finished"}
    m.tree_dirty = lambda c, projects: dirty()
    m.branch_head = lambda c, project: "base"
    m.branch_is_empty = lambda c, projects=None, branch=None, **k: True
    m.git_commit_task = commit
    m.say_conv = lambda *a, **k: None
    m.task_home = lambda c, row=None: ""
    return m


def test_goal_watch_does_not_settle_a_finished_room_whose_tree_is_still_dirty(bridge, capsys):
    """The commit is refused (a key-shaped diff): branch at base, tree dirty -> not `settled_head`, state `refused`."""
    m = _finished_room(bridge, "lost-1", lambda: {"kontrl": 5}, lambda *a, **k: [])
    _run_pass(m)
    row = m.recall_goal("lost-1")
    assert not row.get("settled_head"), "a dirty tree must not be settled as an empty room"
    assert row["left_work_state"] == "refused"
    assert "в дереві лишились зміни" in capsys.readouterr().out


def test_goal_watch_commits_a_finished_rooms_tree_before_it_calls_the_branch_empty(bridge):
    state = {"dirty": 5, "made": []}

    def commit(projects, title, cid=None, extra=None):
        state["dirty"] = 0
        state["made"].append(cid)
        return [("kontrl", "abc1234", None)]
    m = _finished_room(bridge, "lost-2", lambda: {"kontrl": state["dirty"]}, commit)
    _run_pass(m)
    assert state["made"] == ["lost-2"], "the bridge's own commit path ran"
    row = m.recall_goal("lost-2")
    assert row["left_work_state"] == "committed" and row["left_work_heads"] == ["abc1234"]


def test_after_its_own_commit_goal_watch_reads_the_branch_fresh_not_the_cached_empty(bridge):
    """2026-11-06, 36f2e4e2: the pass committed the room's work (7f26c693), then a branch load cached ~30 s earlier said "empty" and the
    room was settled as empty - its ADR never reached the gate. After a commit the head and the load are read fresh."""
    state = {"dirty": 3, "fresh": []}

    def commit(projects, title, cid=None, extra=None):
        state["dirty"] = 0
        return [("kontrl", "7f26c69", None)]
    m = _finished_room(bridge, "lost-4", lambda: {"kontrl": state["dirty"]}, commit)
    m.branch_head = lambda c, project, fresh=False: "7f26c69" if fresh else "base"
    m.branch_is_empty = lambda c, projects=None, branch=None, fresh=False, **k: state["fresh"].append(fresh) or True   # the ending path is not under test
    _run_pass(m)
    row = m.recall_goal("lost-4")
    assert state["fresh"] == [True], "the load after the commit is read fresh"
    assert row.get("settled_head") == "7f26c69", "the head after the commit is read fresh, not the cached base"


def test_goal_watch_records_a_clean_tree_so_an_empty_room_is_still_settled(bridge):
    m = _finished_room(bridge, "lost-3", lambda: {"kontrl": 0}, lambda *a, **k: [])
    _run_pass(m)
    row = m.recall_goal("lost-3")
    assert row["left_work_state"] == "clean" and row["settled_head"] == "base"


# ------------------------------------------------------------------------------------------ room-failures

def _failures(tmp_path, goal, updated_ago):
    module = conftest._load_module_from_path(FAILURES, "room_failures_lost", {})
    module.OUT, module.STATE = str(tmp_path / "out.jsonl"), str(tmp_path / "state.json")
    module.room_keys = None
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - updated_ago))
    room = {"id": "lost-room-0001", "execution_status": "finished", "created_at": stamp, "updated_at": stamp,
            "tags": {"task": "t", "project": "kontrl", "branch": "task/x"}}
    module.goal_rows = lambda: {"lost-room-0001": goal}
    asked = []
    module.evaluate = lambda cid, meta, goals, metas, dry_run=False, path=None: asked.append(cid)
    module.run_pass(rooms=[room])
    return asked


def test_room_failures_waits_for_the_bridge_before_it_calls_a_finished_room_empty(tmp_path):
    asked = _failures(tmp_path, {"branch": "task/x", "outcome": "done"}, updated_ago=300)
    assert asked == [], "no `no-commits` record while the bridge has not looked at the tree"


def test_room_failures_reads_the_room_once_the_bridge_has_recorded_its_look(tmp_path):
    goal = {"branch": "task/x", "outcome": "done", "left_work_state": "committed", "left_work_at": time.time()}
    assert _failures(tmp_path, goal, updated_ago=300) == ["lost-room-0001"]


def test_room_failures_does_not_wait_forever_for_a_room_the_bridge_never_reached(tmp_path):
    assert _failures(tmp_path, {"branch": "task/x"}, updated_ago=3 * 3600) == ["lost-room-0001"]


# ------------------------------------------------------------------------------------------ room-outcome-audit

def _audit(room_outcome_audit, tmp_path, goal):
    """One audit pass over a finished room that left its task file alone, on a dead lane, branch at base."""
    m = room_outcome_audit
    tasks = tmp_path / "projects" / "kontrl" / "docs" / "TASKS"
    tasks.mkdir(parents=True)
    task = tasks / "t.md"
    task.write_text("x")
    os.utime(str(task), (1, 1))
    goals = tmp_path / "goals"
    goals.mkdir()
    m.GOAL_DIR = str(goals)
    if goal is not None:
        (goals / "lost-room-0001.goal.json").write_text(json.dumps(goal))
    guard = tmp_path / "guard.json"
    guard.write_text(json.dumps({"version": 1, "usable_lanes": ["good"], "dead_lanes": ["dead"],
                                 "recommended_lane": "good"}))
    m.GUARD = str(guard)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 600))
    room = {"id": "lost-room-0001", "execution_status": "finished", "created_at": stamp, "updated_at": stamp,
            "tags": {"task": "t", "project": "kontrl", "branch": "task/x"},
            "agent": {"llm": {"model": "litellm_proxy/dead"}}}
    calls = []

    def call(url, method="GET", body=None, timeout=120):
        calls.append((method, url))
        return {"items": [room]} if "/search" in url else {"ok": True, "cid": "newroom00001"}
    m.call = call
    m.branch_touched_task_file = lambda *a, **k: False
    m.task_branch_empty = lambda project, branch: True
    m.project_edits = lambda project: 0
    m.final_words = lambda cid: ""
    m.record_failures = lambda rooms: 0
    m.tell = lambda *a, **k: None
    m.drop_room_key = lambda cid: None
    m.hold_stranded_lane = lambda *a, **k: []
    m.resume_transient = lambda *a, **k: None
    m.replace_stranded = lambda *a, **k: []
    m.report_stranded_reviewers = lambda *a, **k: []
    try:
        m.main()
    except Exception:                                              # noqa: BLE001 - the tail of main() is not under test
        pass
    return calls


def test_the_audit_does_not_delete_a_finished_room_before_the_bridge_has_looked_at_its_tree(room_outcome_audit,
                                                                                            tmp_path):
    calls = _audit(room_outcome_audit, tmp_path, {"branch": "task/x", "outcome": "done"})
    assert not [c for c in calls if c[0] == "DELETE"], "no delete"
    assert not [c for c in calls if c[0] == "POST"], "no re-dispatch"


def test_the_audit_still_replaces_an_empty_room_once_the_tree_is_known_clean(room_outcome_audit, tmp_path):
    goal = {"branch": "task/x", "left_work_state": "clean", "left_work_at": time.time()}
    calls = _audit(room_outcome_audit, tmp_path, goal)
    assert [c for c in calls if c[0] == "DELETE"], "an empty room on a dead lane is still replaced"
