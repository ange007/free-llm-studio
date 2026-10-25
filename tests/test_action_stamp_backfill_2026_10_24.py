"""rig-budget-2026-10-24-the-action-budget-is-inert.

On CT 109, 2026-10-24: 3 of 138 goal records carried `actions`, so `handover.action_budget()` stood at its ceiling. The stamp came with the install of
the evening before, and it was written only for rooms the bridge supervises under a room key: a task room a Telegram topic watched (2e79ccc0, ae9e1bc3)
was never stamped. Now one counting rule (`actionbudget.counted_actions`, used by `nudge_budget`) and one predicate of the rooms it is for
(`actionbudget.works_a_task`, read by the loop for a topic's room too), and `rig/action-stamp-backfill` stamps the records from before from each room's own
event files with that rule. Tier 1: fixtures shaped like the canvas writes them, no host."""
import importlib.machinery
import importlib.util
import json
import os
import time

import conftest

import rigcore.common.actionbudget as A

PATH = os.path.join(conftest.REPO_ROOT, "rig", "action-stamp-backfill")
NOW = 1_800_000_000.0


def stamp(days_ago, now=NOW):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now - days_ago * 86400)) + ".123456Z"


def act(tool="terminal"):
    return {"kind": "ActionEvent", "tool_name": tool, "source": "agent"}


# a room's events as its own files hold them: actions, a finish, observations, hooks and state updates
EVENTS = [{"kind": "SystemPromptEvent"}, {"kind": "MessageEvent", "source": "user"}] + [act("terminal")] * 18 + [act("file_editor")] * 7 \
    + [act("run_unit_spec")] * 2 + [{"kind": "ObservationEvent"}] * 27 + [{"kind": "HookExecutionEvent"}] * 30 + [act("finish")] \
    + [{"kind": "ConversationStateUpdateEvent"}] * 5 + ["not an event", None]


def _tool():
    loader = importlib.machinery.SourceFileLoader("action_stamp_backfill", PATH)
    spec = importlib.util.spec_from_loader("action_stamp_backfill", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


# ------------------------------------------------------------------------------------------------------------- the rule and the rooms
def test_an_action_is_an_action_event_that_is_not_the_finish():
    assert A.counted_actions(EVENTS) == 27
    assert A.counted_actions([act("finish"), act("finish_task")]) == 0 and A.counted_actions([]) == 0 and A.counted_actions(None) == 0


def test_nudge_budget_counts_by_the_same_rule():
    import inspect
    from rigcore.supervise import nudges
    assert "_actions.counted_actions(fresh)" in inspect.getsource(nudges.nudge_budget)


def test_the_stamp_is_for_task_rooms_whatever_watches_them_and_never_for_a_reviewer():
    assert A.works_a_task({"task": "pie-js-30-s4"})
    assert A.works_a_task({"branch": "task/components-pie-js-x-7fa123df", "inherit_of": "7fa123df"})          # an heir that carries no `task`
    assert not A.works_a_task({"task": "pie-js-30-s4", "review_of": "2e79ccc0"})
    assert not A.works_a_task({"branch": "openhands/abc"}) and not A.works_a_task({}) and not A.works_a_task(None)


def test_the_loop_stamps_a_topics_task_room_too():
    import inspect
    import rigcore.loop as loop
    source = inspect.getsource(loop._watch_run)
    assert "_nudges.nudge_budget" in source and "_actions.works_a_task(_records.peek_goal(p.cid))" in source


def test_the_backfill_picks_task_rooms_of_the_window_with_no_stamp_at_all():
    goals = [("a1", {"task": "t", "created": stamp(1)}),                                        # picked
             ("a2", {"task": "t", "created": stamp(1), "actions": 120}),                        # stamped: stands
             ("a3", {"task": "t", "created": stamp(1), "actions": 0}),                          # a stamp of 0 stands too
             ("a4", {"task": "t", "created": stamp(20)}),                                       # older than the window
             ("a5", {"task": "t", "review_of": "a1", "created": stamp(1)}),                     # a reviewer
             ("a6", {"objective": "chat", "created": stamp(1)}),                                # a chat, no task
             ("a7", {"branch": "task/x-1", "created": stamp(2)}),                               # an heir on a task branch
             ("a8", "not a record")]
    assert [cid for cid, _row in A.unstamped(goals, NOW, 14)] == ["a1", "a7"]
    assert [cid for cid, _row in A.unstamped(goals, NOW, 30)] == ["a1", "a4", "a7"]


# ------------------------------------------------------------------------------------------------------------- the host script
def _events_dir(root, cid, events):
    folder = root / cid.replace("-", "") / "events"
    folder.mkdir(parents=True)
    for i, event in enumerate(events):
        (folder / ("event-%05d-x.json" % i)).write_text(json.dumps(event) if isinstance(event, dict) else "{broken", encoding="utf-8")


def test_the_backfill_dry_runs_then_stamps_once_and_never_over_a_stamp(bridge, tmp_path, capsys):
    m, tool = bridge.module, _tool()
    now = time.time()
    rooms = {"aaaaaaaa-0000-0000-0000-000000000001": {"task": "demo-merged", "merged": True, "created": stamp(1, now)},
             "aaaaaaaa-0000-0000-0000-000000000002": {"task": "demo-open", "created": stamp(2, now)},
             "aaaaaaaa-0000-0000-0000-000000000003": {"task": "demo-stamped", "merged": True, "actions": 77, "created": stamp(1, now)},
             "aaaaaaaa-0000-0000-0000-000000000004": {"task": "demo-gone", "created": stamp(1, now)},
             "aaaaaaaa-0000-0000-0000-000000000005": {"task": "demo-no-action", "created": stamp(1, now)}}
    for cid, row in rooms.items():
        m.save_goal(cid, dict(row, objective="x", projects=["demo"]))
    conv = tmp_path / "conversations"
    _events_dir(conv, "aaaaaaaa-0000-0000-0000-000000000001", EVENTS)
    _events_dir(conv, "aaaaaaaa-0000-0000-0000-000000000002", [act()] * 40 + [act("finish")])
    _events_dir(conv, "aaaaaaaa-0000-0000-0000-000000000003", [act()] * 5)
    _events_dir(conv, "aaaaaaaa-0000-0000-0000-000000000005", [{"kind": "MessageEvent"}, "broken"])
    assert tool.main(["--conversations", str(conv)]) == 0
    out = capsys.readouterr().out
    assert "aaaaaaaa  demo-merged" in out and "actions=27" in out and "merged=yes" in out and "would stamp" in out, out
    assert "actions=40" in out and "no events - left" in out and "no action - left" in out, out
    assert "demo-stamped" in out, "its `actions` stamp stands, but it has no `test_stretch` yet"
    assert all("actions" not in m.recall_goal(cid) for cid in rooms if cid[-1] != "3") and all("test_stretch" not in m.recall_goal(cid) for cid in rooms), "a dry run writes nothing"
    assert tool.main(["--conversations", str(conv), "--apply"]) == 0
    assert "3 stamped" in capsys.readouterr().out
    got = {cid[-1]: m.recall_goal(cid).get("actions") for cid in rooms}
    assert got == {"1": 27, "2": 40, "3": 77, "4": None, "5": None}, got
    stretch = {cid[-1]: m.recall_goal(cid).get("test_stretch") for cid in rooms}
    assert stretch == {"1": 25, "2": 0, "3": 0, "4": None, "5": None}, "18 reads, then 7 edits, then a test: the longest stretch with an edit is 25 actions"
    assert tool.main(["--conversations", str(conv), "--apply"]) == 0
    assert "0 stamped" in capsys.readouterr().out and {cid[-1]: m.recall_goal(cid).get("actions") for cid in rooms} == got, "idempotent"


def test_the_stamp_function_never_overwrites_and_never_fills_an_empty_record():
    tool = _tool()
    assert tool.stamp_if_missing(9)({"task": "t"}) == {"task": "t", "actions": 9}
    assert tool.stamp_if_missing(9)({"task": "t", "actions": 3}) == {"task": "t", "actions": 3}
    assert tool.stamp_if_missing(9)({}) == {}
    assert tool.stamp_if_missing(9, 4)({"task": "t", "actions": 3}) == {"task": "t", "actions": 3, "test_stretch": 4}, "each stamp is filled on its own"
    assert tool.stamp_if_missing(9, 4)({"task": "t", "actions": 3, "test_stretch": 1}) == {"task": "t", "actions": 3, "test_stretch": 1}
