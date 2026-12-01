"""rig-room-2026-10-14-a-room-outlives-its-tree-and-writes-the-canonical-tree.

The merge of a room's branch removed its tree and left the conversation running; three automatic resumes woke it, every hook failed
to start (`blocked: false`), and it ran `git checkout task/...` in the canonical tree, which the dispatcher then read as the task
list. Tier 1, no network: the one predicate "may this room run?", the refusal on every resume path, stop-before-remove, fail
closed, the dispatcher's staged-index hold, and the watcher's notice."""
import json
import os
import subprocess
import time
import types

import conftest
import pytest

REPO = conftest.REPO_ROOT
WATCH_PATH = os.path.join(REPO, "devtools-stacks", "host-scripts", "shared-checkout-write-watch")


@pytest.fixture(autouse=True)
def _this_checkouts_rigcore():
    """This checkout's rigcore, not an installed one: a chunk run on a host (`--affected`) can start a test with /usr/local/lib/free-llm ahead of
    the checkout on `sys.path` (tests/test_rigcore_move_tool.py puts it there when it is collected)."""
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    yield


def _src(*parts):
    return conftest.read_source(os.path.join(REPO, *parts))


def _git(path, *args):
    got = subprocess.run(["git", "-C", str(path)] + list(args), capture_output=True, text=True)
    assert got.returncode == 0, got.stderr
    return got.stdout.strip()


def _write(path, text):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "w", encoding="utf-8") as fh:
        fh.write(text)


# ------------------------------------------------------------------------------------------ 1. the one predicate
@pytest.fixture
def tree(tmp_path, monkeypatch):
    bridge, _router = conftest.load_bridge(tmp_path, free_project=False)       # the real may_resume/may_start, not the test stubs
    bridge = types.SimpleNamespace(module=bridge)
    import rigcore.gate.tree as T
    seen = {"ensure": [], "answer": (True, "")}
    monkeypatch.setattr(T._room, "guard_missing", lambda cid: "")
    monkeypatch.setattr(T._git, "ensure_task_tree",
                        lambda home, projects, branch, task="": seen["ensure"].append((branch, task)) or seen["answer"])
    monkeypatch.setattr(T._git, "task_home", lambda cid, row=None: "/workspace/.worktrees/r/demo")
    monkeypatch.setattr(T._notify, "card_note", lambda cid, text, keyboard=None: None)
    return T, bridge.module, seen


def _row(**extra):
    return dict({"branch": "task/x", "projects": ["demo"], "worktree": "/workspace/.worktrees/r"}, **extra)


def test_ended_reason_reads_merged_closed_and_retired_from_the_record_or_the_tags():
    import rigcore.common.places as P
    assert P.ended_reason({}) == "" and P.ended_reason({"merged": False}, {"merged": ""}) == ""
    assert "merged" in P.ended_reason({"merged": True})
    assert "closed" in P.ended_reason({}, {"closed": "true"})
    assert "retired" in P.ended_reason({"retired": True})


def test_a_merged_room_is_not_ready_and_its_tree_is_not_repaired(tree):
    T, b, seen = tree
    b.save_goal("m1", _row(merged=True))
    ok, why = T.room_tree_ready("m1")
    assert ok is False and "merged" in why
    assert seen["ensure"] == [], "a merged room's tree is never rebuilt"


def test_an_operator_resume_skips_the_card_reading_but_not_the_tree(tree):
    T, b, seen = tree
    b.save_goal("m2", _row(merged=True))
    assert T.room_may_run("m2", operator=True) == (True, "")        # the tree is repairable: it is their call
    assert seen["ensure"] == [("task/x", "")], "the repair carries the task the room is on: a cut-over project's tree is seeded from the store"
    seen["ensure"].clear()
    seen["answer"] = (False, "tree gone and the branch with it")
    ok, why = T.room_may_run("m2", operator=True)
    assert ok is False and "gone" in why


def test_the_panel_reads_the_tree_from_disk_and_unknown_is_not_gone(tmp_path, tree, monkeypatch):
    import rigcore.admission as A
    T, b, seen = tree
    root = tmp_path / "projects"
    live = root / ".worktrees" / "abcdef12" / "kontrl"
    (live).mkdir(parents=True)
    (live / ".git").write_text("gitdir: x\n")
    gone = root / ".worktrees" / "12345678" / "kontrl"
    assert A.worktree_missing_on_disk(str(gone)) is True
    assert A.worktree_missing_on_disk(str(live)) is False
    skeleton = root / ".worktrees" / "99999999" / "kontrl"
    (skeleton / ".git").mkdir(parents=True)                   # what the agent server makes of a released path
    assert A.worktree_missing_on_disk(str(skeleton)) is True, "a `.git` directory is not a link file"
    assert A.worktree_missing_on_disk(str(tmp_path / "elsewhere" / ".worktrees" / "x" / "p")) is False, "this host cannot see those trees"
    assert A.worktree_missing_on_disk(str(root / "kontrl")) is False, "not a room's tree"
    assert T.room_may_run("c", {}, {}, local_dir=str(gone))[0] is False
    assert T.room_may_run("c", {}, {}, local_dir=str(live)) == (True, "")
    assert T.room_may_run("c", {"merged": True}, {}, local_dir=str(live))[0] is False
    monkeypatch.setattr(T._canvas, "oh_get", lambda path, **kw: {"workspace": {"working_dir": ""}})
    assert T.room_may_run("c", {}, {"reviewof": "x"}, local_dir=str(live)) == (True, ""), "a reviewer has no tree of its own: its subject's decides"
    assert T.room_may_run("c", {}, {"reviewof": "x"}, local_dir=str(gone))[0] is False, "and a gone subject tree stops it"


# ------------------------------------------------------------------------------------------ 2. every resume path refuses
def _paused(monkeypatch, admission, tags=None):
    monkeypatch.setattr(admission._canvas, "oh_get", lambda path, **kw: {"execution_status": "paused", "tags": tags or {}})
    reached = []
    monkeypatch.setattr(admission, "may_start", lambda *a, **kw: reached.append(a) or (True, ""))
    return reached


def test_may_resume_refuses_a_merged_room_and_a_missing_tree_and_asks_the_lanes_only_for_a_live_one(tree, monkeypatch):
    import rigcore.admission as A
    T, b, seen = tree
    reached = _paused(monkeypatch, A)
    b.save_goal("m3", _row(merged=True))
    ok, why = A.may_resume("m3")
    assert ok is False and "merged" in why and reached == []
    b.save_goal("m4", _row())
    seen["answer"] = (False, "tree /x is gone")
    ok, why = A.may_resume("m4")
    assert ok is False and "gone" in why and reached == []
    seen["answer"] = (True, "")
    b.save_goal("m7", _row())
    assert A.may_resume("m7") == (True, "") and len(reached) == 1


def test_resume_or_push_raises_for_a_merged_room_before_it_touches_the_canvas(tree, monkeypatch):
    import rigcore.room as R
    T, b, seen = tree
    _paused(monkeypatch, R._admission)
    sent = []
    monkeypatch.setattr(R._canvas, "agent_control", lambda cid, action: sent.append(action))
    b.save_goal("m5", _row(merged=True))
    with pytest.raises(R.NoPlace):
        R.resume_or_push("m5")
    assert sent == []


def test_a_stall_revive_does_not_wake_a_merged_room(tree):
    T, b, seen = tree
    b.save_goal("m6", _row(merged=True))
    ok, why = b.revive_room("m6")
    assert ok is False and "merged" in why


def test_the_panel_run_continue_and_admit_endpoint_refuses_a_merged_room_and_a_gone_tree(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    root = str(tmp_path / "projects")
    gone = "/workspace/.worktrees/abcdef1234/kontrl"
    os.makedirs(os.path.join(root, ".worktrees"), exist_ok=True)
    auto = {"ua": "rig-autodispatch"}
    merged = rs.admit_existing_room("c" * 32, {"tags": {"merged": "true", "project": "kontrl", "task": "t"}}, auto)
    assert merged and merged["code"] == "ended" and "merged" in merged["error"]
    treeless = rs.admit_existing_room("c" * 32, {"tags": {"project": "kontrl", "task": "t", "workdir": gone}}, auto)
    assert treeless and treeless["code"] == "tree" and "gone" in treeless["error"]
    working = rs.admit_existing_room("c" * 32, {"workspace": {"working_dir": gone}, "tags": {"project": "kontrl"}}, auto)
    assert working and working["code"] == "tree"
    # the person's own click skips the card reading, not the tree
    assert rs.room_run_refusal("c" * 32, {"tags": {"merged": "true"}}, {"ua": "curl"}) is None
    assert rs.room_run_refusal("c" * 32, {"tags": {"workdir": gone}}, {"ua": "curl"})["code"] == "tree"
    # the POST route moved out of review-server into rigcore.panel.routes_room (2026-11-21)
    handler = _src("devtools-stacks", "rig-core", "rigcore", "panel", "routes_room.py")
    assert "refusal = panel.admit_existing_room(cid, info, caller)" in handler
    block = handler[handler.index('if action in ("run", "continue", "message", "admit")'):]
    # the refusal is asked before the action is dispatched (it used to precede `if action == "run":`; now the `_RoomCall` and the `_ACTIONS` dispatch)
    assert block.index("panel.admit_existing_room(cid, info, caller)") < block.index("call = _RoomCall(") < block.index('_ACTIONS["admit"](call)')


def test_the_transient_resume_does_not_wait_for_a_merged_room(tmp_path):
    import rigcore.common.stale as S
    row = {"cid": "c1", "status": "error", "fail_retryable": True, "fail_kind": next(iter(S.TRANSIENT_KINDS)),
           "last_step": time.time() - 60, "merged": True}
    assert S.transient_waiting([row]) == []
    assert len(S.transient_waiting([dict(row, merged="")])) == 1


# ------------------------------------------------------------------------------------------ 3. stop before remove
def test_stop_before_removal_requests_the_stop_then_reads_it_back(monkeypatch):
    import rigcore.canvas as C
    order = []
    monkeypatch.setattr(C, "agent_control", lambda cid, action: order.append(("control", action)))
    states = iter(["running", "running", "paused"])
    monkeypatch.setattr(C, "oh_get", lambda path, **kw: order.append("read") or {"execution_status": next(states)})
    monkeypatch.setattr(C.time, "sleep", lambda s: None)
    assert C.stop_before_removal("c" * 32, children=False) is True
    assert order[0] == "read" and order[1] == ("control", "stop") and order.count("read") == 3, "what the room was doing is read, then the stop, then read back"
    monkeypatch.setattr(C, "oh_get", lambda path, **kw: {"execution_status": "running"})
    assert C.stop_before_removal("c" * 32, wait_s=0, children=False) is False, "a room that will not stop is reported, not waited for"


def test_a_room_the_canvas_does_not_know_needs_no_stop(monkeypatch):
    import rigcore.canvas as C

    def missing(path, **kw):
        raise RuntimeError("404 not found")
    monkeypatch.setattr(C, "agent_control", lambda cid, action: (_ for _ in ()).throw(RuntimeError("no sandbox")))
    monkeypatch.setattr(C, "oh_get", missing)
    assert C.stop_before_removal("c" * 32) is True


def test_the_merge_teardown_stops_the_room_before_it_asks_about_the_checkout(bridge, monkeypatch):
    import rigcore.git as G
    order = []
    monkeypatch.setattr(G._canvas, "agent_control", lambda cid, action: order.append("stop"))
    monkeypatch.setattr(G._canvas, "oh_get", lambda path, **kw: {"execution_status": "paused"})
    monkeypatch.setattr(G._canvas, "oh_post", lambda path, body=None, **kw: order.append("bash") or {"stdout": "GONE"})
    monkeypatch.setattr(G._records, "card_teardown_record", lambda *a, **kw: None)
    assert G.tree_teardown("c" * 32, "demo", G._config.CANON_ROOT + "/.worktrees/" + "c" * 32) == ""
    assert order[0] == "stop" and "bash" in order
    order.clear()
    assert G.tree_teardown("c" * 32, "demo", G._config.CANON_ROOT + "/.worktrees/" + "c" * 32, stopped=True) == ""
    assert "stop" not in order and "bash" in order, "a caller that already stopped the room does not stop it twice"
    finish = _src("devtools-stacks", "rig-core", "rigcore", "merge", "finish.py")
    assert "tree_teardown(cid, project, host_home, stopped=True)" in finish and "room_stopped = _canvas.stop_before_removal(cid, who=\"merge\")" in finish


@pytest.mark.parametrize("rel,removal", [
    (("devtools-stacks", "rig-core", "rigcore", "merge", "finish.py"), 'cleanup.append("git -C %s worktree remove --force %s 2>&1 | tail -1"'),
    (("devtools-stacks", "rig-core", "rigcore", "merge", "conflicts.py"), 'cleanup.append("git -C %s worktree remove --force %s 2>&1 | tail -1"'),
    (("devtools-stacks", "rig-core", "rigcore", "handover.py"), 'git -C %s worktree remove --force %s >/dev/null 2>&1; %s'),
    (("devtools-stacks", "rig-core", "rigcore", "git.py"), '"%s; git -C %s worktree remove --force %s 2>&1 | tail -1; %s; rm -f'),
])
def test_every_core_path_that_removes_a_room_tree_stops_the_room_first(rel, removal):
    src = _src(*rel)
    assert removal in src
    at = src.index(removal)
    assert "stop_before_removal(cid" in src[max(0, at - 4500):at], rel[-1]


def test_the_panel_release_and_leak_sweep_and_delete_stop_the_room_first(tmp_path, monkeypatch):
    rs = conftest.load_review_server(tmp_path)
    order = []
    monkeypatch.setattr(rs, "stop_room_before_removal", lambda cid, **kw: order.append(("stop", cid)) or True)
    monkeypatch.setattr(rs.subprocess, "run", lambda argv, **kw: order.append(("git", argv[-3:])) or types.SimpleNamespace(
        returncode=0, stdout="", stderr=""))
    root = str(tmp_path / "projects" / "kontrl")
    path = os.path.join(str(tmp_path / "projects"), ".worktrees", "abcdef123456", "kontrl")
    assert rs._release_worktree(root, path) == (True, "")
    assert order[0] == ("stop", "abcdef123456") and order[1][0] == "git"
    assert rs._room_of_tree(os.path.join(str(tmp_path), ".worktrees", "_merge-abc", "p")) == "", "a scratch merge tree is no room"
    # the sweep and the delete route moved out of review-server into rigcore.panel (2026-11-21)
    sweeps = _src("devtools-stacks", "rig-core", "rigcore", "panel", "roomsweeps.py")
    leak = sweeps[sweeps.index("def sweep_initializing_worktrees"):]
    assert leak.index("stop_room_before_removal(_roomstops._room_of_tree(path), who=") < leak.index('git_in(root, "worktree", "remove", "--force", path')
    routes = _src("devtools-stacks", "rig-core", "rigcore", "panel", "routes_room.py")
    gone = routes[routes.index("def _act_delete(room):"):]
    assert gone.index("stop_room_before_removal(cid, who=") < gone.index('_canvas.request("delete", "/conversations/%s" % cid')
    stops = _src("devtools-stacks", "rig-core", "rigcore", "panel", "roomstops.py")
    assert "status_code = panel.interrupt_room(cid)" in routes and "interrupt_room(cid, timeout=60)" in stops, "the stop action and the stop-before-remove share one call"


def test_the_panel_waits_for_the_room_to_leave_running(tmp_path, monkeypatch):
    rs = conftest.load_review_server(tmp_path)
    monkeypatch.setattr(rs, "interrupt_room", lambda cid, timeout=0: 200)
    states = iter(["running", "paused"])
    monkeypatch.setattr(rs, "canvas", lambda path, timeout=0: {"execution_status": next(states)})
    monkeypatch.setattr(rs.time, "sleep", lambda s: None)
    assert rs.stop_room_before_removal("c" * 32, children=False) is True


def test_the_leaked_tree_sweep_of_the_host_stops_the_room_before_removing(tmp_path, monkeypatch):
    gc = conftest.load_worktree_gc(tmp_path)
    order = []
    monkeypatch.setattr(gc, "conversation_status", lambda cid: "finished")
    monkeypatch.setattr(gc, "stop_before_remove", lambda cid, apply_, status: order.append("stop"))
    monkeypatch.setattr(gc, "salvage", lambda *a: ("", ""))
    monkeypatch.setattr(gc, "rm_rf", lambda path, apply_: order.append("remove") or (True, ""))
    dirty = tmp_path / "projects" / ".worktrees" / ("a" * 32) / "p"
    dirty.mkdir(parents=True)
    row = gc.judge("a" * 32, "p", str(dirty), {}, True)
    assert row["decision"] == "salvage-remove" and order == ["stop", "remove"]


def test_the_gc_stops_no_room_for_a_tree_it_keeps_and_a_canvas_error_skips_the_tree(tmp_path, monkeypatch):
    gc = conftest.load_worktree_gc(tmp_path)
    order = []
    tree = tmp_path / "projects" / ".worktrees" / ("b" * 32) / "p"
    tree.mkdir(parents=True)
    (tree / ".git").write_text("gitdir: ../../../p/.git/worktrees/p\n", encoding="utf-8")        # a linked tree: `.git` is a file (`tree_healthy`)
    key = gc.worktree_key(str(tree))
    registry = {key: (str(tmp_path / "projects" / "p"), "task/x", False, str(tree))}
    monkeypatch.setattr(gc, "stop_before_remove", lambda cid, apply_, status: order.append("stop"))
    monkeypatch.setattr(gc, "conversation_status", lambda cid: "finished")
    monkeypatch.setattr(gc, "_git", lambda *a, **kw: types.SimpleNamespace(returncode=0, stdout="true\n" if "rev-parse" in a else " M f\n", stderr=""))
    row = gc.judge("b" * 32, "p", str(tree), registry, True)
    assert row["decision"] == "keep" and order == [], "a dirty tree is kept, so its room is left alone"

    def down(cid):
        raise OSError("canvas down")
    monkeypatch.setattr(gc, "conversation_status", down)
    row = gc.judge("c" * 32, "p", str(tree), registry, True)
    assert row["decision"] == "skip" and "unreachable" in row["why"] and order == []
    assert "conversation_status(cid) is None" not in _src("devtools-stacks", "host-scripts", "rig-worktree-gc"), "no second canvas read in the stop"


# ------------------------------------------------------------------------------------------ 4. fail closed
HOOK_DEAD = {"kind": "HookExecutionEvent", "hook_event_type": "PostToolUse", "success": False, "blocked": False, "exit_code": -1,
             "stdout": "", "stderr": "", "timestamp": "2026-10-14T05:21:00", "hook_input": "{\"command\": \"ls\"}",
             "error": "Hook command not found: [Errno 2] No such file or directory: '/workspace/.worktrees/d6eb44ce/kontrl/kontrl'"}


def test_a_hook_that_could_not_start_is_named_and_a_hook_that_refused_is_not():
    import rigcore.gate.tree as T
    assert "Hook command not found" in T.hook_start_failure([{"kind": "ActionEvent"}, HOOK_DEAD])
    assert T.hook_start_failure([dict(HOOK_DEAD, blocked=True)]) == ""
    assert T.hook_start_failure([dict(HOOK_DEAD, success=True)]) == "", "a hook that succeeded is not a failure"
    assert T.hook_start_failure([{"kind": "HookExecutionEvent", "blocked": True, "reason": "you have read it 3 times"}]) == ""
    assert T.hook_start_failure([]) == "" and T.hook_start_failure(None) == ""


def test_the_phrase_in_a_room_s_own_text_never_stops_it():
    import rigcore.gate.tree as T
    phrase = HOOK_DEAD["error"]
    quoting = dict(HOOK_DEAD, error="", hook_input=phrase, stdout=phrase, stderr=phrase)
    assert T.hook_start_failure([quoting]) == "", "only the event's own error field is read"
    action = {"kind": "ActionEvent", "action": {"command": "echo '%s'" % phrase}}
    observation = {"kind": "ObservationEvent", "observation": {"content": [{"text": phrase}]}}
    assert T.hook_start_failure([action, observation]) == ""
    assert T.hook_start_failure([dict(HOOK_DEAD, error="failed to spawn the hook: Cannot allocate memory")]) == "", "a transient fork failure"


def test_a_missing_hook_binary_outside_a_worktree_is_one_rig_fault_and_stops_nobody(monkeypatch):
    import rigcore.gate.tree as T
    told = []
    monkeypatch.setattr(T._notify, "say_all", lambda text: told.append(text))
    monkeypatch.setattr(T._i18n, "t", lambda key, **kw: "%s %s" % (key, kw.get("error", "")))      # the suite runs in the uk catalogue
    T._HOOK_FAULT_TOLD.clear()
    missing = dict(HOOK_DEAD, error="Hook command not found: [Errno 2] No such file or directory: '/usr/local/bin/guard-hook'")
    assert T.hook_start_failure([missing]) == ""
    assert T.hook_start_failure([missing]) == "" and len(told) == 1, "told once however often the event is read again"
    assert told[0].startswith("room.hook_missing") and "guard-hook" in told[0]


@pytest.fixture
def closed(bridge, monkeypatch):
    import rigcore.gate.tree as T
    seen = {"stopped": [], "marked": [], "said": [], "all": []}
    seen["confirmed"] = True
    monkeypatch.setattr(T._canvas, "stop_before_removal", lambda cid, wait_s=10.0: seen["stopped"].append(cid) or seen["confirmed"])
    monkeypatch.setattr(T._records, "mark_operator_stop", lambda cid, why="stop", snap_dir=None: seen["marked"].append(cid))
    monkeypatch.setattr(T._notify, "say_conv", lambda cid, text, keyboard=None: seen["said"].append(text))
    monkeypatch.setattr(T._notify, "say_all", lambda text: seen["all"].append(text))
    T._FAILED_CLOSED.clear()
    T._WD_CHECKED.clear()
    T._WD_GONE.clear()
    T._WD_MASS.update(until=0.0, told=False)
    monkeypatch.setattr(T, "working_dir_gone", lambda cid: "")
    return T, seen


def test_a_running_room_whose_hooks_could_not_start_is_stopped_at_once_with_one_urgent_notice(closed):
    T, seen = closed
    cid = "d6eb44ce" + "0" * 24
    assert T.fail_closed(cid, [HOOK_DEAD], running=True) is True
    assert seen["stopped"] == [cid] and seen["marked"] == [cid]
    assert len(seen["said"]) == 1 and "d6eb44ce" in seen["said"][0] and ("URGENT" in seen["said"][0] or "ТЕРМІНОВО" in seen["said"][0])
    assert len(seen["all"]) == 1 and "d6eb44ce" in seen["all"][0]
    assert T.fail_closed(cid, [HOOK_DEAD], running=True) is False, "the same dead events are read again every cycle: one notice"
    assert len(seen["said"]) == 1


def test_a_room_that_is_not_running_or_whose_hooks_are_fine_is_left_alone(closed):
    T, seen = closed
    assert T.fail_closed("a" * 32, [HOOK_DEAD], running=False) is False
    assert T.fail_closed("b" * 32, [{"kind": "HookExecutionEvent", "blocked": False, "success": True}], running=True) is False
    assert seen["stopped"] == []


def test_a_stop_the_canvas_does_not_confirm_is_said_as_could_not_be_stopped(closed, monkeypatch):
    T, seen = closed
    monkeypatch.setattr(T._i18n, "t", lambda key, **kw: key)
    seen["confirmed"] = False
    cid = "e" * 32
    assert T.fail_closed(cid, [HOOK_DEAD], running=True) is True
    assert seen["stopped"] == [cid] and seen["said"] == ["room.failed_closed_unstopped"]
    seen["said"].clear()
    seen["confirmed"] = True
    assert T.fail_closed("f" * 32, [HOOK_DEAD], running=True) is True and seen["said"] == ["room.failed_closed"]


def test_a_running_room_whose_working_dir_is_gone_is_stopped_the_same_way(closed, monkeypatch):
    T, seen = closed
    monkeypatch.setattr(T, "working_dir_gone", lambda cid: "Its working directory /workspace/.worktrees/x/p no longer exists.")
    assert T.fail_closed("c" * 32, [], running=True) is True
    assert seen["stopped"] == ["c" * 32] and "no longer exists" in seen["said"][0]


@pytest.fixture
def wd(bridge, monkeypatch):
    import rigcore.gate.tree as T
    clock = {"now": 1000.0}
    told = []
    monkeypatch.setattr(T.time, "time", lambda: clock["now"])
    monkeypatch.setattr(T._canvas, "oh_get", lambda path, **kw: {"workspace": {"working_dir": "/workspace/.worktrees/%s/p" % path.split("/")[2][:8]}})
    monkeypatch.setattr(T._git, "tree_missing", lambda path: True)
    monkeypatch.setattr(T._notify, "say_all", lambda text: told.append(text))
    T._WD_GONE.clear()
    T._WD_MASS.update(until=0.0, told=False)
    return T, clock, told


def test_working_dir_gone_is_said_only_for_a_rooms_own_tree(bridge, monkeypatch):
    import rigcore.gate.tree as T
    monkeypatch.setattr(T._canvas, "oh_get", lambda path, **kw: {"workspace": {"working_dir": "/workspace/kontrl"}})
    monkeypatch.setattr(T._git, "tree_missing", lambda path: False)
    assert T.working_dir_gone("c") == ""


def test_one_gone_answer_is_not_enough_two_a_pass_apart_are(wd):
    T, clock, told = wd
    assert T.working_dir_gone("a" * 32) == "", "the first GONE answer only notes it"
    clock["now"] += T.WORKING_DIR_EVERY_S - 1
    assert T.working_dir_gone("a" * 32) == "", "too soon to be a second answer"
    clock["now"] += T.WORKING_DIR_EVERY_S
    assert "no longer exists" in T.working_dir_gone("a" * 32), "two answers at least one pass apart"
    assert told == []


def test_a_live_answer_between_two_gone_ones_resets_the_count(wd, monkeypatch):
    T, clock, told = wd
    assert T.working_dir_gone("a" * 32) == ""
    clock["now"] += T.WORKING_DIR_EVERY_S
    monkeypatch.setattr(T._git, "tree_missing", lambda path: False)
    assert T.working_dir_gone("a" * 32) == ""
    monkeypatch.setattr(T._git, "tree_missing", lambda path: True)
    clock["now"] += T.WORKING_DIR_EVERY_S
    assert T.working_dir_gone("a" * 32) == "", "the first answer of a new run"


def test_more_than_one_room_gone_in_one_pass_is_the_host_nobody_is_stopped_one_notice_and_a_backoff(wd, monkeypatch):
    T, clock, told = wd
    monkeypatch.setattr(T._i18n, "t", lambda key, **kw: key)
    assert T.working_dir_gone("a" * 32) == ""
    assert T.working_dir_gone("b" * 32) == "", "the second room in the same pass: the host, not the rooms"
    assert told == ["room.tree_root_unreadable"]
    assert "tree root unreadable" in json.load(open(os.path.join(REPO, "devtools-stacks", "rig-core", "rigcore", "i18n", "en.json")))[told[0]]
    clock["now"] += T.WORKING_DIR_EVERY_S * 2
    assert T.working_dir_gone("a" * 32) == "" and T.working_dir_gone("c" * 32) == "", "backing off: no probe, no stop"
    assert len(told) == 1
    clock["now"] += T.WORKING_DIR_BACKOFF_S
    assert T.working_dir_gone("a" * 32) == "", "after the backoff a room starts over with a first answer"


def test_tree_missing_needs_the_worktrees_root_to_be_readable(bridge, monkeypatch):
    import rigcore.git as G
    path = G._config.CANON_ROOT + "/.worktrees/" + "d" * 32 + "/kontrl"
    asked = []

    def answer(text):
        def post(url, body=None, **kw):
            asked.append(body["command"])
            return {"stdout": text}
        return post
    monkeypatch.setattr(G._canvas, "oh_post", answer("RIG_TREE_GONE\n"))
    assert G.tree_missing(path) is True
    monkeypatch.setattr(G._canvas, "oh_post", answer("RIG_ROOT_UNREADABLE\nRIG_TREE_GONE\n"))
    assert G.tree_missing(path) is False, "a root the shell cannot see is a host problem: unknown, not gone"
    monkeypatch.setattr(G._canvas, "oh_post", answer("RIG_TREE_OK\n"))
    assert G.tree_missing(path) is False
    assert "[ -d %s/.worktrees ]" % G._config.CANON_ROOT in asked[0], "the probe looks at the root first"


def test_the_bridge_reads_hook_events_and_fails_closed_after_it_knows_the_status():
    src = _src("devtools-stacks", "rig-core", "rigcore", "loop.py")
    assert 'list(_canvas.INTERESTING) + ["HookExecutionEvent"]' in src
    assert src.index('p.hook_evs = [e for e in evs if e.get("kind") == "HookExecutionEvent"]') < src.index(
        'p.evs = [e for e in evs if e.get("kind") != "HookExecutionEvent"]')
    assert src.index("    _canvas.track_run(p.key, p.status)" + chr(10)) < src.index("_tree.fail_closed(p.cid, p.hook_evs")


# ------------------------------------------------------------------------------------------ 5. task files from the base commit
@pytest.fixture
def canon(tmp_path):
    """A project whose base branch `master` holds one open and one done task, and whose WORKING TREE was left on a room's branch
    with different files staged (the shape of 2026-10-14)."""
    repo = tmp_path / "projects" / "kontrl"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "master")
    for key, value in (("user.email", "t@local"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(repo, "config", key, value)
    _write(repo / "docs" / "TASKS" / "open-task.md", "---\nseverity: major\n---\nopen\n")
    _write(repo / "docs" / "TASKS" / "done" / "closed-task.md", "closed\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base", "--date", "2026-01-02T03:04:05")
    _git(repo, "checkout", "-q", "-b", "task/room")
    _git(repo, "rm", "-q", "docs/TASKS/open-task.md")
    _write(repo / "docs" / "TASKS" / "stale-task.md", "a task from the room's branch\n")
    _git(repo, "add", "-A")                                     # staged, never committed: the half-switched tree
    return repo


def test_task_files_are_read_from_the_working_tree_so_uncommitted_edits_and_new_tasks_stay_visible():
    disp = _src("devtools-stacks", "host-scripts", "rig-autodispatch")
    panel = _src("devtools-stacks", "host-scripts", "review-server")
    assert "basetasks" not in disp + panel and "base_tasks_dir" not in disp
    assert not os.path.exists(os.path.join(REPO, "devtools-stacks", "rig-core", "rigcore", "basetasks.py"))


# ------------------------------------------------------------------------------------------ 6. the watcher's staged-index hold
def _watch(tmp_path, root):
    module = conftest._load_module_from_path(WATCH_PATH, "shared_write_watch", {})
    module.ROOT = str(root)
    module.GOAL_DIR = str(tmp_path / "goals")
    os.makedirs(module.GOAL_DIR, exist_ok=True)
    told = []
    module.tell = lambda text, urgent: told.append((text, urgent)) or True
    return module, told


ROWS = [{"cid": "d6eb44ce" + "0" * 24, "project": "kontrl", "worktree": "/workspace/.worktrees/d6eb44ce/kontrl", "status": "paused",
         "created": "2026-10-14T01:00:00Z", "updated": "2026-10-14T05:20:00Z"},
        {"cid": "11111111" + "0" * 24, "project": "kontrl", "worktree": "/w", "status": "finished",
         "created": "2026-10-13T01:00:00Z", "updated": "2026-10-13T05:20:00Z"}]


def test_a_staged_canonical_index_is_an_urgent_notice_naming_the_last_room(canon, tmp_path):
    watch, told = _watch(tmp_path, canon.parent)
    state = {}
    assert watch.index_differs(str(canon)) is True
    assert watch.watch_canonical_index(ROWS, state, False) == 1
    assert len(told) == 1 and told[0][1] is True, "urgent"
    assert "d6eb44ce" in told[0][0] and "docs/TASKS/open-task.md" in told[0][0] and "Nothing was reset" in told[0][0]
    assert watch.watch_canonical_index(ROWS, state, False) == 0 and len(told) == 1, "once per episode"
    assert watch.index_differs(str(canon)) is True, "the tree is never reset by the watcher"
    assert os.path.exists(str(canon / "docs" / "TASKS" / "stale-task.md"))


def test_the_episode_closes_when_the_index_equals_head_again(canon, tmp_path):
    watch, told = _watch(tmp_path, canon.parent)
    state = {}
    watch.watch_canonical_index(ROWS, state, False)
    _git(canon, "reset", "-q", "--hard", "HEAD")
    assert watch.index_differs(str(canon)) is False
    watch.watch_canonical_index([], state, False)               # no recent room: the open episode is still looked at
    assert "kontrl" not in state["canon_dirty"]


def test_a_clean_index_and_a_dry_run_tell_nobody(canon, tmp_path):
    watch, told = _watch(tmp_path, canon.parent)
    assert watch.watch_canonical_index(ROWS, {}, True) == 0 and told == []
    _git(canon, "reset", "-q", "--hard", "HEAD")
    assert watch.watch_canonical_index(ROWS, {}, False) == 0 and told == []


def test_the_dispatcher_holds_a_project_with_a_staged_index_and_only_that(autodispatch, canon, tmp_path):
    autodispatch.PROJECTS_ROOT = str(canon.parent)
    why = autodispatch.canon_dirty_hold("kontrl")
    assert "staged changes" in why and autodispatch.hold_code(why) == "canon_dirty"
    _git(canon, "reset", "-q", "--hard", "HEAD")
    assert autodispatch.canon_dirty_hold("kontrl") == "", "the hold ends the pass after the index equals HEAD"
    _write(canon / "docs" / "TASKS" / "open-task.md", "---\nseverity: major\ncleared_on: 2026-10-14\n---\nedited, not staged\n")
    _write(canon / "docs" / "TASKS" / "new-task.md", "untracked\n")
    assert autodispatch.canon_dirty_hold("kontrl") == "", "an unstaged edit and an untracked new task are read, not held"
    fields, _text = autodispatch.front_matter(os.path.join(str(canon), "docs", "TASKS", "open-task.md"))
    assert fields and fields.get("cleared_on")
    usable = _src("devtools-stacks", "host-scripts", "rig-autodispatch")
    assert usable.index("broken_base = base_broken_hold(project)") < usable.index("dirty_canon = canon_dirty_hold(project)")


def test_a_git_error_on_the_index_check_holds_nothing(autodispatch, tmp_path, capsys):
    broken = tmp_path / "projects" / "broken"
    broken.mkdir(parents=True)
    _write(broken / ".git", "gitdir: /no/such/place\n")
    autodispatch.PROJECTS_ROOT = str(broken.parent)
    assert autodispatch.canon_dirty_hold("broken") == ""
    assert autodispatch.canon_dirty_hold("no-such-project") == ""


# ------------------------------------------------------------------------------------------ 7. the panel's own writes
def test_a_failed_commit_of_a_new_task_does_not_leave_it_staged(tmp_path, monkeypatch):
    rs = conftest.load_review_server(tmp_path)
    root = tmp_path / "projects" / "kontrl"
    (root / ".git").mkdir(parents=True)
    rs.PROJECTS_ROOT = str(root.parent)
    monkeypatch.setattr(rs, "known_projects", lambda: ["kontrl"])
    monkeypatch.setattr(rs, "project_task_prefix_and_next", lambda project: ("kontrl", 1))
    calls = []

    def fake(argv, **kw):
        verb = [a for a in argv if a in ("add", "commit", "reset")]
        calls.append(verb[0] if verb else argv[-1])
        return types.SimpleNamespace(returncode=1 if verb and verb[0] == "commit" else 0, stdout=b"", stderr="hook refused")
    monkeypatch.setattr(rs.subprocess, "run", fake)
    payload, status = rs.add_task_write({"project": "kontrl", "title": "a task", "acceptance": "it works", "severity": "minor"})
    assert status == 500 and calls[-3:] == ["add", "commit", "reset"], calls


def test_dropping_an_unguarded_room_stops_it_before_anything_is_removed(tmp_path, monkeypatch):
    rs = conftest.load_review_server(tmp_path)
    order = []
    monkeypatch.setattr(rs, "stop_room_before_removal", lambda cid, **kw: order.append("stop") or True)
    monkeypatch.setattr(rs.urllib.request, "urlopen", lambda *a, **kw: order.append("delete") or (_ for _ in ()).throw(OSError("x")))
    rs.drop_unguarded_room("c" * 32, "kontrl", "/workspace/not-a-tree", [], False)
    assert order[0] == "stop" and "delete" in order
