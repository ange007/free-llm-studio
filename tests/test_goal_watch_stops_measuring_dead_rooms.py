"""goal-watch kept measuring dead rooms (2026-10-03).

Measured on 109 over 6 h: 2,975 goal-watch journal lines; ~58 finished or dead rooms were re-supervised every
pass, each re-running sk-run (1099 pie-js and 1043 @foundation runs) against a tree that was gone or was only the
`git init` skeleton the agent server makes of a released path. The refusals ("worktree ... does not exist",
"declares no toolchain ...") were recorded as `test_unmeasured` on the room, which blocks its merge.

Tests, per acceptance point:
  (1) a room whose tree is gone is not measured (no sk-run) and a settled ending is not walked again;
  (2) the sk-run patch is installable and says "room retired";
  (4) a room paused by our own message + InterruptEvent is run again once, with a notice.
Point (3), poster-gen's npm in a PHP container, is the fourth sk-run edit (same install script).
"""
import os
import re
import subprocess
import sys
import time

import pytest

import conftest
import skrun_src

GOAL_WATCH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "studio-bridge", "goal-watch.py")
SK_RUN = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "sk-run")
PATCH = os.path.join(conftest.REPO_ROOT, "rig", ".goal-watch-keeps-measuring-dead-rooms-skrun.py")


def _helpers(module):
    src = open(GOAL_WATCH, encoding="utf-8").read()
    head = src[:src.index("def start_next_queued")]
    head = re.sub(r"loader = .*?loader\.exec_module\(b\)\n", "", head, flags=re.S)
    ns = {"b": module}
    exec(compile(head, GOAL_WATCH, "exec"), ns)
    return ns


# ------------------------------------------------------------------------------------------ (1)

def test_a_room_whose_tree_is_gone_is_not_measured_and_says_room_retired(bridge):
    m = bridge.module
    m.save_goal("retired-1", {"objective": "x", "projects": ["components/pie-js"], "branch": "task/x",
                              "worktree": "/workspace/.worktrees/retired-1"})
    m.branch_head = lambda cid, project: "h1"
    m.task_home = lambda cid, row=None: "/workspace/.worktrees/retired-1/pie-js"
    m.tree_missing = lambda path: True
    calls = []
    m.sk_call = lambda tool, args, timeout=1000: calls.append(tool) or {}
    green, said = m.gate_run("retired-1")
    assert green is None
    assert said.startswith(m.ROOM_RETIRED_MARK)
    assert calls == [], "sk-run must not be asked about a tree that is gone"
    row = m.recall_goal("retired-1")
    assert row["test_unmeasured"].startswith("room retired")
    # a second pass costs no sk-run either, and does not rewrite the record
    assert m.gate_run("retired-1")[0] is None and calls == []


def test_room_tree_retired_asks_only_rooms_with_their_own_tree(bridge):
    m = bridge.module
    m.tree_missing = lambda path: True
    m.task_home = lambda cid, row=None: "/workspace/.worktrees/x/p"
    assert m.room_tree_retired("c", {"branch": "task/x"}) == ""                 # no recorded worktree
    assert m.room_tree_retired("c", {"worktree": "/workspace/.worktrees/x", "branch": "task/x"}).startswith(
        "room retired")
    m.tree_missing = lambda path: False
    assert m.room_tree_retired("c", {"worktree": "/workspace/.worktrees/x"}) == ""


def test_a_settled_ending_is_not_walked_again_until_the_branch_or_the_record_moves(bridge):
    m = bridge.module
    m.save_goal("settle-1", {"objective": "x", "projects": ["kontrl"], "branch": "task/x",
                             "merge_asked": True, "merge_asked_key": "k1", "review_ok": True})
    ns = _helpers(m)
    row = m.recall_goal("settle-1")
    assert ns["is_settled"](row, "h1") is False
    ns["settle"]("settle-1", row, "h1")
    row = m.recall_goal("settle-1")
    assert ns["is_settled"](row, "h1") is True
    assert ns["is_settled"](row, "h2") is False, "a new head ends it at once"
    row["review_ok"] = False                                  # the record changed (owner overrule, new verdict)
    assert ns["is_settled"](row, "h1") is False
    row["review_ok"] = True
    row["settled_at"] = time.time() - ns["SETTLE_SECONDS"] - 1
    assert ns["is_settled"](row, "h1") is False, "one full pass re-checks after the window"


def test_goal_watch_skips_a_settled_room_before_it_measures_anything():
    src = open(GOAL_WATCH, encoding="utf-8").read()
    settled_at = src.index("if is_settled(row, head0):")
    assert settled_at < src.index("b.gate_run(cid)")
    assert src.count("settle(cid, row, head)") >= 3, "the three waiting states record the settle"
    # the measuring chain and the commit are skipped for a room with no tree
    assert "if not retired:" in src and "room_tree_retired" in src


# ------------------------------------------------------------------------------------------ (2)

def test_the_sk_run_patch_edits_are_each_carried_once_by_the_installed_source():
    """The one-off patch (rig/.goal-watch-keeps-...-skrun.py) edited the single-file sk-run. That file is now sk-run plus
    its sk-run-*.sh helpers, so a byte-for-byte round trip of the patch is no longer possible; what stays checkable is
    that every edit it made is in the source exactly once, wherever the code now lives."""
    text = open(PATCH, encoding="utf-8").read()
    # the EDITS table is plain data: take it from the patch itself rather than restating it here
    ns = {}
    start = text.index("EDITS = [")
    end = text.index("\nif MARKER not in src:")
    exec(text[start:end], ns)
    source = skrun_src.text()
    for _before, after in ns["EDITS"]:
        assert source.count(after) == 1, "the sk-run source must carry each edit exactly once"
    assert "room retired" in source


def test_sk_run_names_the_retired_room_and_the_missing_npm_suite():
    text = skrun_src.text()
    assert 'deny "room retired: worktree $WT_DIR does not exist' in text
    assert 'deny "room retired: $WT_DIR holds no project files' in text
    assert 'verb" != tree-rm' in text, "tree-rm must still remove a skeleton"
    assert 'npm error Missing script' in text
    for path in [SK_RUN] + [os.path.join(os.path.dirname(SK_RUN), "sk-run-%s.sh" % p) for p in skrun_src.parts()]:
        r = subprocess.run(["bash", "-n", path], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr


# ------------------------------------------------------------------------------------------ (4)

def _wire_room(monkeypatch, status, events, ran):
    import rigcore.canvas as canvas
    monkeypatch.setattr(canvas, "conversation_status", lambda cid: status)
    monkeypatch.setattr(canvas, "fetch_events", lambda cid, since=None, kinds=None, limit=100: events)
    monkeypatch.setattr(canvas, "canvas_run", lambda cid: ran.append(cid))


def _ev(kind, source="agent", ts="2026-09-30T10:00:00"):
    return {"kind": kind, "source": source, "timestamp": ts}


OWN = [_ev("ActionEvent"), _ev("ObservationEvent"), _ev("MessageEvent", "user", "2026-09-30T10:00:01"),
       _ev("InterruptEvent", "user", "2026-09-30T10:00:02")]


def test_a_room_paused_by_our_own_message_and_interrupt_is_run_again_once(bridge, monkeypatch):
    import rigcore.room as room
    m = bridge.module
    m.save_goal("paused-1", {"objective": "x", "projects": ["kontrl"], "branch": "task/x"})
    ran, said = [], []
    _wire_room(monkeypatch, "paused", OWN, ran)
    monkeypatch.setattr(room._notify, "room_say", lambda cid, text, quiet=False: said.append(text))
    assert room.sweep_interrupted_pause("paused-1") is True
    assert ran == ["paused-1"] and said, "run once, with a notice"
    assert m.recall_goal("paused-1")["interrupt_rerun"] == "2026-09-30T10:00:02"
    # the same interrupt is never answered twice (no loop if the room is paused again at once)
    assert room.sweep_interrupted_pause("paused-1") is False
    assert ran == ["paused-1"]


def test_bookkeeping_after_the_interrupt_does_not_hide_it(bridge, monkeypatch):
    import rigcore.room as room
    bridge.module.save_goal("paused-2", {"objective": "x", "projects": ["kontrl"], "branch": "task/x"})
    ran = []
    _wire_room(monkeypatch, "paused", OWN + [_ev("ConversationStateUpdateEvent", "environment")], ran)
    monkeypatch.setattr(room._notify, "room_say", lambda *a, **k: None)
    assert room.sweep_interrupted_pause("paused-2") is True


@pytest.mark.parametrize("status,events", [
    ("running", OWN),                                                                    # not paused
    ("paused", [_ev("ActionEvent"), _ev("PauseEvent", "user")]),                         # a pause button
    ("paused", [_ev("ActionEvent"), _ev("ObservationEvent"), _ev("PauseEvent", "user"),
                _ev("InterruptEvent", "user")]),                                         # a server restart
    ("paused", [_ev("MessageEvent", "user"), _ev("ActionEvent"), _ev("InterruptEvent", "user")]),
    ("paused", [_ev("MessageEvent", "agent"), _ev("InterruptEvent", "user")]),           # agent said, not user
])
def test_other_pauses_have_their_own_owner(bridge, monkeypatch, status, events):
    import rigcore.room as room
    bridge.module.save_goal("paused-3", {"objective": "x", "projects": ["kontrl"], "branch": "task/x"})
    ran = []
    _wire_room(monkeypatch, status, events, ran)
    assert room.sweep_interrupted_pause("paused-3") is False
    assert ran == []


def test_a_fresh_interrupt_is_left_to_the_inject_that_made_it(bridge, monkeypatch):
    import rigcore.room as room
    from datetime import datetime, timezone
    bridge.module.save_goal("paused-4", {"objective": "x", "projects": ["kontrl"], "branch": "task/x"})
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    ran = []
    _wire_room(monkeypatch, "paused", [_ev("MessageEvent", "user", now), _ev("InterruptEvent", "user", now)], ran)
    assert room.sweep_interrupted_pause("paused-4") is False
    assert ran == []


def test_goal_watch_calls_the_sweeper_for_a_paused_room():
    src = open(GOAL_WATCH, encoding="utf-8").read()
    assert 'status == "paused"' in src and "b.sweep_interrupted_pause(cid)" in src


# ------------------------------------------------------------------------ the whole pass, end to end

def _run_pass(module):
    """Execute the real goal-watch.py once against `module` (the test's bridge, every network call stubbed)."""
    src = open(GOAL_WATCH, encoding="utf-8").read()
    src = re.sub(r"loader = .*?loader\.exec_module\(b\)\n", "", src, flags=re.S)
    ns = {"b": module, "__name__": "goal_watch_under_test"}
    exec(compile(src, GOAL_WATCH, "exec"), ns)
    lock = ns.get("_lock")
    if lock is not None:
        lock.close()                    # the script holds a process-wide flock; release it for the next pass
    return ns


def test_a_finished_room_with_no_tree_is_walked_once_and_then_left_alone(bridge, capsys):
    m = bridge.module
    cid = "deadroom-1"
    m.save_goal(cid, {"objective": "do the thing", "projects": ["components/pie-js"], "branch": "task/x",
                      "worktree": "/workspace/.worktrees/deadroom-1", "review_ok": True, "merge_asked": True,
                      "merge_asked_key": "k1", "title": "x"})
    bridge.router.routes["oh_get:/conversations/%s" % cid] = {"execution_status": "finished"}
    m.tree_dirty = lambda c, projects: {}
    m.branch_head = lambda c, project: "h1"
    m.branch_is_empty = lambda c, projects=None, branch=None, **k: False
    m.merge_ask_key = lambda c, projects, branch: "k1"
    m.task_home = lambda c, row=None: "/workspace/.worktrees/deadroom-1/pie-js"
    m.tree_missing = lambda path: True
    m.say_conv = lambda *a, **k: None
    sk_calls, gate_calls = [], []
    m.sk_call = lambda tool, args, timeout=1000: sk_calls.append(tool) or {}
    real_gate = m.gate_run
    m.gate_run = lambda c, project=None: gate_calls.append(c) or real_gate(c, project)

    _run_pass(m)
    first = capsys.readouterr().out
    assert sk_calls == [], "no sk-run for a room whose tree is gone"
    assert gate_calls == [cid]                      # measured once: it answers "room retired", no sk-run
    row = m.recall_goal(cid)
    assert row["test_unmeasured"].startswith("room retired")
    assert row["settled_head"] == "h1"
    assert "про злиття вже питали" in first

    _run_pass(m)
    second = capsys.readouterr().out
    assert gate_calls == [cid], "the settled room is not measured again"
    assert sk_calls == []
    assert "план закритий" not in second and "прогін власним виміром" not in second

    # a new commit on the branch ends the settle at once
    m.branch_head = lambda c, project: "h2"
    _run_pass(m)
    assert gate_calls == [cid, cid]


def test_a_validate_result_saved_mid_pass_survives_the_whole_pass(bridge, capsys):
    """The stale write-back, whole pass: validate_gate_run saves validate_ok mid-pass, goal-watch later
    writes its own fields - validate_ok and the fix-round count must still be on disk."""
    m = bridge.module
    cid = "wb-1"
    m.save_goal(cid, {"objective": "do the thing", "projects": ["kontrl"], "branch": "task/x", "title": "x",
                      "auto_fix_rounds": 1})
    bridge.router.routes["oh_get:/conversations/%s" % cid] = {"execution_status": "finished"}
    m.tree_dirty = lambda c, projects: {}
    m.branch_head = lambda c, project: "h1"
    m.branch_is_empty = lambda c, projects=None, branch=None, **k: False
    m.task_home = lambda c, row=None: ""
    m.git_commit_task = lambda *a, **k: []
    m.say_conv = lambda *a, **k: None
    m.gate_run = lambda c, project=None: (True, "ok")
    m.round_regression_check = lambda c: False
    m.hygiene_check = lambda c: ([], "")
    m.autofix_gate_run = lambda c: ("", False)
    m.lint_gate_run = lambda c: ("", [])
    m.pre_review_gate = lambda c: False
    m.reviewer_alive = lambda c: None

    def validate(c):
        fresh = m.recall_goal(c)
        fresh.update({"validate_ok": False, "validate_line": "2 errors", "auto_fix_rounds": 2})
        m.save_goal(c, fresh)
        return False, "2 errors"
    m.validate_gate_run = validate
    m.start_reviewer = lambda c, projects, branch, title: "reviewer-1"
    _run_pass(m)
    row = m.recall_goal(cid)
    assert row["review_cid"] == "reviewer-1"
    assert row["validate_ok"] is False and row["auto_fix_rounds"] == 2
