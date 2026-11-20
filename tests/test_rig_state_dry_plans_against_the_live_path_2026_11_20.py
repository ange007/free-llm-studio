"""The dry act plans against the live path (owner, 2026-11-20): each plan is followed in the next snapshots and judged agree / disagree / live_only, the verdicts
are rows of shadow.jsonl, a day is counted once, and shadow.jsonl keeps 14 days. Pure functions and a temp folder; nothing is run on a host."""
import json
import os

import conftest  # noqa: F401  - puts this checkout's rigcore on the path
import rigcore.state.compare as compare
import rigcore.state.producer as producer

KEY, CID, OTHER = "proj/task-a", "c" * 32, "d" * 32
DAY = 86400.0
T0 = 1_795_000_000.0


def snap(at=T0, tasks=None, rooms=None, build=1):
    return {"at": at, "build": build, "inputs_ok": True, "tasks": tasks or {}, "rooms": rooms or {}}


def task(holder=CID, rule="b", code="waiting"):
    return {"holder": holder, "holder_rule": rule, "task": "task-a", "outranked_newer": False, "reason": {"code": code}, "card": None}


def room(card=None, close=None, project="proj", task_id="task-a"):
    return {"project": project, "task": task_id, "card": card, "close": close}


def rows_of(folder, name="shadow.jsonl"):
    path = os.path.join(folder, name)
    return [json.loads(line) for line in open(path)] if os.path.exists(path) else []


def test_a_plan_the_live_path_carried_out_agrees_and_one_it_did_not_disagrees_after_the_window():
    plan = {"kind": "close_room", "key": CID, "rule": "orphan", "due_at": T0}
    before = snap(rooms={CID: room(close={"rule": "orphan"})})
    pending, rows = compare.observe_plans([], before, before, [plan], T0)
    assert rows == [] and [p["key"] for p in pending] == [CID]
    gone = snap(T0 + 60)
    pending, rows = compare.observe_plans(pending, before, gone, [], T0 + 60)
    assert pending == [] and rows == [{"cmp": "agree", "kind": "close_room", "key": CID, "after_s": 60}]
    pending, _ = compare.observe_plans([], before, before, [plan], T0)
    pending, rows = compare.observe_plans(pending, before, before, [], T0 + compare.WINDOW_S - 1)
    assert rows == [] and len(pending) == 1                                             # still inside its window
    pending, rows = compare.observe_plans(pending, before, before, [], T0 + compare.WINDOW_S)
    assert pending == [] and [(r["cmp"], r["kind"]) for r in rows] == [("disagree", "close_room")]


def test_every_kind_of_plan_has_its_own_effect():
    task_plan = {"kind": "close_task_file", "key": KEY, "cid": CID}
    assert not compare.done(task_plan, snap(tasks={KEY: task()})) and compare.done(task_plan, snap())
    card_plan = {"kind": "resolve_card", "key": KEY, "cid": OTHER, "why": "superseded", "new_holder": CID}
    assert not compare.done(card_plan, snap(rooms={OTHER: room(card={"open": 1})}))
    assert compare.done(card_plan, snap(rooms={OTHER: room()})) and compare.done(card_plan, snap())
    regate = {"kind": "regate", "key": KEY, "cid": CID}
    assert not compare.done(regate, snap(tasks={KEY: task(code="regate_on_base")})) and compare.done(regate, snap(tasks={KEY: task(code="mergeable")}))


def test_a_live_act_nobody_planned_is_live_only_and_a_planned_one_is_not_counted_twice():
    before = snap(tasks={KEY: task(rule="a")}, rooms={CID: room(close={"rule": "done"}), OTHER: room(card={"open": 1})})
    after = snap(T0 + 20, tasks={"proj/other": task()})
    _, rows = compare.observe_plans([], before, after, [], T0 + 20)
    assert sorted((r["cmp"], r["kind"]) for r in rows) == [("live_only", "close_room"), ("live_only", "close_task_file")]
    assert {r["key"] for r in rows} == {CID, KEY}
    planned = [{"kind": "close_task_file", "key": KEY, "cid": CID}, {"kind": "close_room", "key": CID}]
    _, rows = compare.observe_plans([], before, after, planned, T0 + 20)
    assert sorted((r["cmp"], r["kind"]) for r in rows) == [("agree", "close_room"), ("agree", "close_task_file")]
    superseded = snap(T0 + 20, tasks={KEY: task(holder=CID)}, rooms={CID: room(), OTHER: room()})
    _, rows = compare.observe_plans([], before, superseded, [], T0 + 20)
    assert [(r["cmp"], r["kind"], r["key"]) for r in rows] == [("live_only", "resolve_card", KEY)]
    assert compare.live_events({}, after) == [] and compare.live_events(snap(), after) == []           # no earlier snapshot: nothing to compare


def test_track_writes_a_verdict_row_and_keeps_pending_plans_over_a_restart(tmp_path):
    folder, said = str(tmp_path), []
    plan = {"kind": "close_task_file", "key": KEY, "cid": CID}
    first, memory = snap(tasks={KEY: task(rule="a")}), {}
    assert compare.track_plans(folder, first, {}, [plan], memory, said.append) == []
    assert json.load(open(os.path.join(folder, compare.PENDING_FILE)))[0]["key"] == KEY
    restarted = {}                                                                          # a new process reads the pending file
    rows = compare.track_plans(folder, snap(T0 + 40, build=2), first, [], restarted, said.append)
    assert [r["cmp"] for r in rows] == ["agree"] and rows[0]["after_s"] == 40
    written = rows_of(folder)
    assert len(written) == 1 and written[0]["cmp"] == "agree" and written[0]["at"] == T0 + 40 and written[0]["build"] == 2
    assert said == ["dry-compare: agree close_task_file %s" % KEY] and json.load(open(os.path.join(folder, compare.PENDING_FILE))) == []


def test_the_producer_compares_in_the_same_pass_that_says_the_plan(tmp_path):
    folder, said, memory = str(tmp_path), [], {}
    first = snap(tasks={KEY: task(rule="a")})
    assert producer.log_dry_acts(folder, first, {}, memory, said.append)[0]["kind"] == "close_task_file"
    assert producer.log_dry_acts(folder, snap(T0 + 20, build=2), first, memory, said.append) == []
    assert [r["cmp"] for r in rows_of(folder) if "cmp" in r] == ["agree"]
    producer.log_dry_acts(folder, dict(first, inputs_ok=False), {}, {}, said.append)
    assert len([r for r in rows_of(folder) if "cmp" in r]) == 1                              # unread inputs judge nothing


def test_a_day_is_counted_once_and_shadow_jsonl_keeps_fourteen_days(tmp_path):
    folder, said = str(tmp_path), []
    now = T0 + 20 * DAY
    old = [{"cmp": "agree", "kind": "close_room", "key": "a", "at": now - 3 * DAY}] * 3 + [
        {"cmp": "disagree", "kind": "regate", "key": "b", "at": now - 3 * DAY}, {"cmp": "live_only", "kind": "close_room", "key": "c", "at": now - 3 * DAY},
        {"cmp": "agree", "kind": "close_room", "key": "d", "at": now - 20 * DAY}, {"key": "no-time-kept", "what": ["state"]},
        {"key": "recent", "at": now - 1 * DAY, "what": ["state"]}]
    with open(os.path.join(folder, "shadow.jsonl"), "w") as handle:
        handle.write("".join(json.dumps(r) + "\n" for r in old))
    days = compare.summarize_days(old)
    assert sorted(days) == [compare.day_of(now - 20 * DAY), compare.day_of(now - 3 * DAY)]
    three = days[compare.day_of(now - 3 * DAY)]
    assert (three["agree"], three["disagree"], three["live_only"], three["total"], three["pct"]) == (3, 1, 1, 5, 60.0)
    memory = {}
    assert len(compare.daily(folder, now, memory, said.append)) == 2 and memory["compare_day"] == compare.day_of(now)
    assert compare.daily(folder, now + 600, memory, said.append) == []                       # once a day
    left = rows_of(folder)
    assert [r["at"] for r in left if "cmp" in r] == [now - 3 * DAY] * 5                      # the 20-day-old row is gone; its day stays in the summary file
    assert {r["key"] for r in left if "cmp" not in r} == {"no-time-kept", "recent"}
    assert [r["day"] for r in rows_of(folder, compare.SUMMARY_FILE)] == sorted(days)
    assert any(line.startswith("dry-compare %s: agree 3, disagree 1, live-only 1 of 5 (60.0%% agree)" % compare.day_of(now - 3 * DAY)) for line in said)
    assert compare.daily(folder, now + DAY, {}, said.append) == []                           # the days are in the summary file already: not counted twice
    assert len(rows_of(folder, compare.SUMMARY_FILE)) == 2 and "agree of" in compare.report_days(folder)


def test_summary_is_a_cli_door(tmp_path, capsys):
    assert producer.run_unit_cli(["--summary", "--folder", str(tmp_path)]) == 0
    assert "no dry-plan comparison yet" in capsys.readouterr().out
