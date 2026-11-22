"""Owner, 2026-11-20: the task-splitting and budget rules after the independent review of the split rules (14 days to 2026-11-20).

1. The action budget, the commit guard's no-change limit and the test-stretch nudge are read from the merged rooms of the room's own CLASS - a whole
   task, a first-level stage, a deeper stage (`actionbudget.goal_row_class`, `handover.room_class`) - each at its ceiling while its class has fewer than
   `ACTION_BUDGET_MIN_ROOMS`; `lifecycle.budget_by_class` off pools them as before.
2. One cut (`lifecycle.cut_depth_max`, default 1): a first-level stage whose ladder ends parks, it is not cut again and it re-cuts no parent; a stage is
   never large for the source files its text names (`tasks.stage_skips_file_count`).
3. Whole first: a task large ONLY for 4..6 named source files and/or an `estimate_h` in (6, 12] gets one room on the strong lane first
   (`split.whole_first_why`, the scout's `route`).
4. The shadow partition rule is written into the plan record and a log line; it gates nothing.
5. Sub-agents explore and run tests, the room edits (the brief); their runs and tokens are stamped apart from the room's own action count.
6. `rig/rig-split-report` computes the per-class numbers from goal records, task files and the gateway's token CSV.
Tier 1: fixtures, no host."""
import json
import os
import time

import pytest

import conftest

import rigcore.common.actionbudget as A
import rigcore.common.ladder as L
import rigcore.common.settings as settings

NOW = 1_800_000_000.0


def _stamp(days_ago, now=None):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime((now or time.time()) - days_ago * 86400))


def _merged(task, actions, **extra):
    return dict({"merged": True, "created": _stamp(1), "task": task, "actions": actions}, **extra)


def _with_settings(monkeypatch, **values):
    import rigcore.common.settings as settings          # at call time: the module the code under test reads
    real = settings.get
    wanted = {key.replace("__", "."): value for key, value in values.items()}
    monkeypatch.setattr(settings, "get", lambda key, project=None: wanted[key] if key in wanted else real(key, project))


# ------------------------------------------------------------------------------------------------------------- 1. per-class samples
def test_a_room_class_is_its_stamped_depth_else_the_marks_of_its_id():
    assert [A.class_of_depth(d) for d in (0, 1, 2, 3)] == ["whole", "stage", "deeper", "deeper"]
    assert A.goal_row_class({"task": "t-7-fix"}) == "whole"
    assert A.goal_row_class({"task": "t-7-fix-s2-panel"}) == "stage"
    assert A.goal_row_class({"task": "t-7-fix-s2-panel-s1-css"}) == "deeper"
    assert A.goal_row_class({"task": "t-7-fix-s2-panel-s1-css", A.DEPTH_KEY: 1}) == "stage", "the stamp (the files' parent chain) wins over the id"
    assert A.goal_row_class({"task": "t-7-fix", A.DEPTH_KEY: True}) == "whole", "a bool is no depth"


def test_samples_keep_only_the_rooms_of_the_class_asked_for():
    goals = [("w%d" % i, _merged("t-%d" % i, 300 + i)) for i in range(3)] + [("s%d" % i, _merged("t-1-s%d-x" % i, 100)) for i in range(4)] \
        + [("d0", _merged("t-1-s1-x-s1-y", 50)), ("h0", _merged("t-9", 999, inherit_of="w0"))]
    assert sorted(A.samples(goals, time.time(), 14, cls="whole")) == [301, 302], "w0 was continued by an heir: heir-assisted"
    assert A.samples(goals, time.time(), 14, cls="stage") == [100] * 4
    assert A.samples(goals, time.time(), 14, cls="deeper") == [50]
    assert len(A.samples(goals, time.time(), 14)) == 7, "no class: pooled, as before"


@pytest.fixture
def H(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.handover as handover
    import rigcore.handover_limits as handover_limits
    goals, saved = {}, {}
    monkeypatch.setattr(handover._records, "iter_goals", lambda *a, **k: iter(list(goals.items())))
    monkeypatch.setattr(handover._records, "update_goal", lambda cid, fn, light=False: saved.__setitem__(cid, fn(dict(saved.get(cid) or {}))))
    monkeypatch.setattr(handover._common, "cached", lambda name, ttl, fn: fn())
    monkeypatch.setattr(handover_limits, "_setting_int", lambda key: {"lifecycle.no_change_floor_calls": 40, "lifecycle.no_change_ceiling_calls": 100,
                                                               "lifecycle.switch_fresh_percent": 40, "lifecycle.switch_fresh_floor_calls": 20,
                                                               "lifecycle.switch_fresh_ceiling_calls": 60}[key])
    handover._test_goals, handover._test_saved = goals, saved
    return handover


def test_each_class_reads_its_own_budget_and_falls_back_to_the_step_limit(H):
    ceiling = H._config.TASK_ITERATIONS
    H._test_goals.update({"w%d" % i: _merged("t-%d" % i, 200 + 10 * i) for i in range(9)})                  # nine whole rooms: enough (MIN_ROOMS 8)
    H._test_goals.update({"s%d" % i: _merged("t-1-s%d-x" % i, 60 + i, first_change_at_call=30, test_stretch=20) for i in range(10)})
    H._test_goals.update({"d%d" % i: _merged("t-1-s1-x-s%d-y" % i, 40) for i in range(3)})                  # three deeper rooms: too few
    assert H._config.ACTION_BUDGET_MIN_ROOMS == 8 and H._config.ACTION_BUDGET_PERCENT == 90
    stage = H.action_budget("stage")
    assert stage == min(ceiling, max(H._config.ACTION_BUDGET_FLOOR, -(-68 * (100 + H._config.ACTION_BUDGET_MARGIN) // 100))), "the stages' own 90th rank"
    assert H.action_budget("whole") == min(ceiling, max(H._config.ACTION_BUDGET_FLOOR, -(-280 * (100 + H._config.ACTION_BUDGET_MARGIN) // 100)))
    assert H.action_budget("deeper") == ceiling, "three rooms of its class say nothing: the step limit"
    assert H.action_budget() != H.action_budget("stage"), "pooled reads every class"
    assert H.no_change_limit("stage") == 40 and H.no_change_limit("whole") == 100, "the whole rooms carry no first-change stamp: the ceiling"
    assert H.stretch_limit("stage") == 20 and H.stretch_limit("deeper") == ceiling
    assert H.no_change_rungs("whole") == (50, 100) and H.no_change_first_rung_min() == 20
    assert H.switch_fresh_calls("stage") == 20 and H.switch_fresh_calls("whole") == 40


def test_the_room_class_is_stamped_once_from_the_task_files_and_the_setting_pools(H, monkeypatch):
    depths = []
    monkeypatch.setattr(H._lanes, "task_cut_depth", lambda row: depths.append(row.get("task")) or 1)
    assert H.room_class("c1", {"task": "t-1-s2-panel-s1-css"}) == "stage", "the files' parent chain, not the id's marks"
    assert H._test_saved["c1"] == {A.DEPTH_KEY: 1} and depths == ["t-1-s2-panel-s1-css"]
    assert H.room_class("c1", {"task": "t-1-s2-panel-s1-css", A.DEPTH_KEY: 1}) == "stage" and len(depths) == 1, "stamped: no file read again"
    monkeypatch.setattr(H._lanes, "task_cut_depth", lambda row: (_ for _ in ()).throw(OSError("no tree")))
    assert H.room_class("c2", {"task": "t-1-s2-panel"}) == "stage" and "c2" not in H._test_saved, "unread: the id says it, nothing stamped"
    _with_settings(monkeypatch, lifecycle__budget_by_class=False)
    assert H.room_class("c3", {"task": "t-1-s2-panel"}) is None, "the owner's off: pooled"


def test_the_budget_cut_and_the_guard_read_the_rooms_class(H, monkeypatch):
    asked = []
    monkeypatch.setattr(H, "room_class", lambda cid, row: "stage")
    monkeypatch.setattr(H, "action_budget", lambda cls=None: asked.append(cls) or H._config.TASK_ITERATIONS)
    monkeypatch.setattr(H._ceiling, "skip", lambda row: False)
    monkeypatch.setattr(H._parked, "waits_for_merge", lambda row: False)
    assert H.end_over_action_budget("c1", {"task": "t-1-s1-x"}, 5) is False and asked == ["stage"]
    import inspect
    import rigcore.supervise.stall as S
    source = inspect.getsource(S.commit_progress_recover)
    assert "_handover.no_change_rungs(cls)" in source and "_handover.switch_fresh_calls(cls)" in source and "no_change_first_rung_min()" in source


# ------------------------------------------------------------------------------------------------------------- 2. one cut
def _task_file(root, task, parent="", text="", where=""):
    folder = root / "p" / "docs" / "TASKS" / where
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (task + ".md")).write_text("---\n%s%s---\n# %s\n" % (("parent: %s\n" % parent) if parent else "", text, task), encoding="utf-8")


def test_a_first_level_stage_is_not_cut_again_it_parks_and_reaches_the_money_rung():
    assert settings.BY_KEY["lifecycle.cut_depth_max"].default == 1 and L.CUT_DEPTH_MAX == 1 and L.cut_depth_max() == 1
    assert L.cuttable("t-1") and not L.cuttable("t-1-s2-a")
    assert [L.end_rung(t) for t in ("t-1", "t-1-s2-a", "t-1-s2-a-s1-b")] == ["split", "park", "park"]
    assert not L.money_rung("t-1") and not L.money_rung("t-1-s2-a") and L.money_rung("t-1-s2-a", consent=True),         "past the last cut the one money rung of the ladder, as a stage of a stage had - with the owner's yes (tests/test_stage_paid_consent_2026_11_20.py)"


def test_the_old_bound_is_one_setting_away(monkeypatch):
    _with_settings(monkeypatch, lifecycle__cut_depth_max=2)
    assert L.cut_depth_max() == 2 and [L.end_rung(t) for t in ("t-1", "t-1-s2-a", "t-1-s2-a-s1-b")] == ["split", "split", "park"]


def test_a_burned_first_level_stage_re_cuts_no_parent_but_a_legacy_stage_of_a_stage_still_does(tmp_path):
    import rigcore.common.parked as P
    _task_file(tmp_path, "t-1", text="blocked_on: split into t-1-s1-a\n")
    _task_file(tmp_path, "t-1-s1-a", parent="t-1")
    _task_file(tmp_path, "t-1-s1-a-s1-b", parent="t-1-s1-a")
    assert P.stage_depth(str(tmp_path), "p", "t-1-s1-a") == 1 and P.cut_state(str(tmp_path), "p", "t-1-s1-a") == "no"
    assert P.stage_parent(str(tmp_path), "p", "t-1-s1-a") == "", "one cut: the whole task is never re-cut for a burned stage"
    assert P.stage_parent(str(tmp_path), "p", "t-1-s1-a-s1-b") == "t-1-s1-a"


SIX_FILES = "files: [src/a.ts, src/b.ts, src/c.ts, src/d.ts, src/e.ts]\n"


def test_a_stage_is_never_large_for_the_files_its_text_names(monkeypatch):
    import rigcore.split as S
    text = "---\n%s---\n# x\n" % SIX_FILES
    assert S.estimate(text, task="t-1")["kinds"] == ["files"]
    assert S.estimate(text, task="t-1-s2-panel")["large"] is False, "a stage touches at most 3 files by its plan"
    _with_settings(monkeypatch, tasks__stage_skips_file_count=False)
    assert S.estimate(text, task="t-1-s2-panel")["kinds"] == ["files"], "the owner's off: as before"


# ------------------------------------------------------------------------------------------------------------- 3. whole first
def _est(text, task="t-1", records=None):
    import rigcore.split as S
    return S, S.estimate(text, records, task)


def test_whole_first_only_when_every_reason_is_mid_size():
    S, est = _est("---\n%s---\n" % SIX_FILES)
    assert "whole first" in S.whole_first_why(est, "---\n%s---\n" % SIX_FILES, "t-1") and "5 named source files" in S.whole_first_why(est, "", "t-1")
    hours = "---\nestimate_h: 8\n---\n"
    S, est = _est(hours)
    assert est["kinds"] == ["hours"] and "estimate_h 8 h" in S.whole_first_why(est, hours, "t-1")
    both = "---\n%sestimate_h: 12\n---\n" % SIX_FILES
    S, est = _est(both)
    assert S.whole_first_why(est, both, "t-1"), "4-6 files AND estimate_h in (6, 12]"
    for text, why in (("---\nfiles: [a.ts, b.ts, c.ts, d.ts, e.ts, f.ts, g.ts]\n---\n", "seven files"),
                      ("---\nestimate_h: 16\n---\n", "16 hours"),
                      ("---\n%ssize: L\n---\n" % SIX_FILES, "the owner's size word"),
                      ("---\n%ssplit: needed\n---\n" % SIX_FILES, "the owner's split mark")):
        S, est = _est(text)
        assert est["large"] and not S.whole_first_why(est, text, "t-1"), why
    S, est = _est("---\n%s---\n" % SIX_FILES, records=[{"task": "t-1", "classes": ["context-exhausted"], "cid8": "abcd1234"}])
    assert est["kinds"] == ["files", "prior"] and not S.whole_first_why(est, "", "t-1"), "an earlier room that ended badly: cut"
    S, est = _est("---\n---\n")
    assert not est["large"] and not S.whole_first_why(est, "", "t-1"), "not large: nothing to decide"


def test_whole_first_is_never_for_a_stage_and_the_owner_can_switch_it_off(monkeypatch):
    S, est = _est("---\nestimate_h: 8\n---\n", task="t-1-s2-a")
    assert not S.whole_first_why(est, "---\nestimate_h: 8\n---\n", "t-1-s2-a")
    _with_settings(monkeypatch, tasks__whole_first=False)
    S, est = _est("---\n%s---\n" % SIX_FILES)
    assert est["large"] and not S.whole_first_why(est, "", "t-1")
    _with_settings(monkeypatch, tasks__whole_first=True, tasks__whole_first_max_files=4)
    assert not S.whole_first_why(est, "", "t-1"), "five files over the owner's four"


def _plan(files, new=(), lines=300, size="m"):
    return {"summary": "do it", "files": list(files), "new_files": list(new), "size": size, "est_lines": lines, "check": "npx vitest run src/t.test.ts",
            "contradiction": "", "complexity": "", "complexity_why": ""}


def test_the_scouts_file_count_route_keeps_a_mid_size_task_whole_on_the_strong_lane():
    import rigcore.scout as SC
    text = "---\nacceptance: works\n---\n# x\n"
    four_plus_tests = _plan(["src/a.ts", "src/b.ts", "src/c.ts", "src/d.ts"], ["src/t.test.ts", "src/u.test.ts", "src/v.test.ts"])
    got = SC.route(four_plus_tests, "", text=text, task="t-1")
    assert got[0] == "medium" and "whole first" in got[1] and SC.lane_for(got[0]) == "strong"
    assert SC.route(four_plus_tests, "", text=text, task="t-1-s2-a")[0] == "large", "a stage: no whole first"
    assert SC.route(_plan(["src/%s.ts" % c for c in "abcdefg"]), "", text=text, task="t-1")[0] == "large", "seven files to change"
    assert SC.route(_plan(["src/a.ts", "src/b.ts"], lines=1500), "", text=text, task="t-1")[0] == "large", "too many lines"
    assert SC.route(dict(four_plus_tests, size="l"), "", text=text, task="t-1")[0] == "large", "size l"
    marked = "---\nacceptance: works\nsize: L\n---\n# x\n"
    assert SC.route(four_plus_tests, "", text=marked, task="t-1")[0] == "large", "the owner's size word"


def test_a_small_scout_route_with_a_mid_size_estimate_starts_on_the_strong_lane():
    import rigcore.scout as SC
    small = _plan(["src/a.ts"], ["src/t.test.ts"], lines=60, size="s")
    assert SC.route(small, "", text="---\nestimate_h: 8\n---\n", task="t-1")[0] == "medium"
    assert SC.route(small, "", text="---\nestimate_h: 4\n---\n", task="t-1")[0] == "small"


def test_the_dispatcher_routes_whole_first_through_the_rooms_own_lane_writer():
    import inspect
    import rigcore.dispatcher.picking as PK
    import rigcore.dispatcher.scouting as SG
    source = inspect.getsource(PK.pick_after_split)
    assert "whole_first_why(est, text, task)" in source and "lane=_optional.rig_split.WHOLE_FIRST_LANE" in source
    assert source.index("whole_first_why") < source.index("run_split("), "decided before any split is asked for"
    assert "if forced else" in source.split("whole_first_why")[0][-80:], "a forced split (the ladder ended, the scout said large) is never whole first"
    assert "lane=\"\"" in inspect.getsource(SG.before_room).split("\n")[0]


# ------------------------------------------------------------------------------------------------------------- 4. the shadow partition rule
STAGES = [{"files": ["src/a.ts"], "new_files": ["src/a.test.ts"], "check": "npx vitest run src/a.test.ts"},
          {"files": ["src/b.ts"], "new_files": ["src/b.test.ts"], "check": "npx vitest run src/b.test.ts"},
          {"files": ["src/c.ts"], "new_files": ["src/c.test.ts"], "check": "npx vitest run src/c.test.ts"}]


def test_a_fair_partition_is_split_ok_and_an_entangled_one_would_keep_whole():
    import rigcore.split as S
    got = S.partition_stats(STAGES)
    assert got == {"stages": 3, "pairs": 3, "pairs_sharing": 0, "pair_share": 0.0, "hot_files": [], "red_on_base": 3, "would_keep_whole": False,
                   "why": "a fair partition: the split stands"}
    tangled = [dict(s, files=s["files"] + ["src/core.ts"]) for s in STAGES]
    got = S.partition_stats(tangled)
    assert got["pairs_sharing"] == 3 and got["pair_share"] == 100.0 and got["hot_files"] == ["src/core.ts"] and got["would_keep_whole"]
    assert "100.0% of stage pairs share a file" in got["why"] and "1 file(s) in 3 or more stages" in got["why"]
    no_red = [STAGES[0], STAGES[1], dict(STAGES[2], check="npx vitest run src/old.test.ts", new_files=[])]
    got = S.partition_stats(no_red)
    assert got["red_on_base"] == 2 and got["would_keep_whole"] and "1 of 3 stages have no check red on the base" in got["why"]
    assert S.stage_red_on_base(dict(STAGES[2], check="npx vitest run src/old.test.ts", new_files=[], check_expect="red"))


def test_the_plan_record_carries_the_shadow_rule_and_the_log_line_says_it(monkeypatch):
    import rigcore.split as S
    plan = {"stages": [dict(s, slug="s%d" % n, steps=["x"], acceptance="y") for n, s in enumerate(STAGES, 1)]}
    res = {"task": "t-1", "project": "p", "status": "split", "stages": ["t-1-s1-a", "t-1-s2-b", "t-1-s3-c"], "plan": plan}
    record = S.plan_record(res)
    assert record["partition"]["would_keep_whole"] is False and record["partition"]["stages"] == 3
    line = S.partition_line(record)
    assert line == "partition (shadow): 3 stages, 0 of 3 pairs share a file (0.0%), 0 file(s) in 3+ stages, 3 of 3 red on the base - split OK"
    assert "partition" not in S.plan_record(dict(res, status="person")), "no stages written: nothing to judge"
    _with_settings(monkeypatch, tasks__partition_shadow=False)
    assert "partition" not in S.plan_record(res) and S.partition_line(S.plan_record(res)) == ""


# ------------------------------------------------------------------------------------------------------------- 5. sub-agents
def test_the_brief_keeps_sub_agents_to_exploring_and_running_tests():
    import importlib
    brief = importlib.import_module("rigcore.panel.brief").WORKER_BRIEF
    assert "Sub-agents (`task` tool) read, search and run tests; you make every edit." in brief
    assert "Bulk reading" not in brief


def test_a_sub_agent_run_is_one_action_and_its_runs_and_tokens_are_stamped_apart(tmp_path, monkeypatch):
    events = [{"kind": "ActionEvent", "tool_name": "task"}, {"kind": "ActionEvent", "tool_name": "terminal"},
              {"kind": "ObservationEvent", "tool_name": "task"}]
    assert A.counted_actions(events) == 2 and A.subagent_actions(events) == 1 and A.subagent_event_in(events)
    rows = [{"who": "condenser", "prompt": 10, "completion": 5}, {"who": "task:task_00000001", "prompt": 1000, "completion": 50},
            {"who": "task:task_00000002", "prompt": 200, "completion": None}]
    assert A.subagent_tokens(rows) == 1250 and A.subagent_tokens(None) is None
    conftest.load_bridge(tmp_path)
    import rigcore.supervise.nudges as N
    stage, said = {"subagent_calls": 2}, []
    monkeypatch.setattr(N, "stage_set", lambda key, cid, role=None, **kw: said.append(kw) or stage.update(kw))
    monkeypatch.setattr(N._canvas, "conversation_cost", lambda cid: rows)
    assert N._subagent_stamp("k", "c1", None, stage, events) == {A.SUBAGENT_CALLS_KEY: 3, A.SUBAGENT_TOKENS_KEY: 1250}
    assert said == [{"subagent_calls": 3}]
    assert N._subagent_stamp("k", "c1", None, stage, [{"kind": "ObservationEvent", "tool_name": "task"}]) == {A.SUBAGENT_TOKENS_KEY: 1250}, \
        "a sub-agent's answer: its tokens read again, no new run"
    monkeypatch.setattr(N._canvas, "conversation_cost", lambda cid: (_ for _ in ()).throw(RuntimeError("down")))
    assert N._subagent_stamp("k", "c1", None, stage, events) == {A.SUBAGENT_CALLS_KEY: 4}, "an unread usage stamps no tokens"
    assert N._subagent_stamp("k", "c1", None, stage, [{"kind": "ActionEvent", "tool_name": "terminal"}]) == {}


# ------------------------------------------------------------------------------------------------------------- 6. the report
def _report():
    return conftest._load_module_from_path(os.path.join(conftest.REPO_ROOT, "rig", "rig-split-report"), "rig_split_report", {})


def _goal(folder, cid, **row):
    with open(os.path.join(folder, cid + ".goal.json"), "w", encoding="utf-8") as fh:
        json.dump(row, fh)


def test_the_split_report_counts_rooms_and_parents_per_class(tmp_path):
    R = _report()
    goals, projects, conversations = tmp_path / "goals", tmp_path / "projects", tmp_path / "conv"
    goals.mkdir()
    conversations.mkdir()
    _task_file(projects, "w-1", where="done")                                           # a whole task, done
    _task_file(projects, "w-2")                                                         # a whole task, open
    _task_file(projects, "t-3", text="blocked_on: split into t-3-s1-a\n", where="done")  # a split task, done
    _task_file(projects, "t-3-s1-a", parent="t-3", where="done")
    _task_file(projects, "t-3-s2-b", parent="t-3", where="done")
    _task_file(projects, "t-3-s2-b-s1-c", parent="t-3-s2-b", where="done")
    created, hour = NOW - 6 * 86400, 3600
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".5Z"      # noqa: E731
    _goal(str(goals), "aaaaaaaa-0000-0000-0000-000000000001", task="w-1", projects=["p"], created=iso(created), merged=True, actions=100,
          merge_records=[{"at": created + 4 * hour}], review_rounds=2)
    _goal(str(goals), "aaaaaaaa-0000-0000-0000-000000000002", task="w-2", projects=["p"], created=iso(created), actions=200,
          action_budget_cut={"steps": 200, "budget": 180, "stalled": True}, review_rounds=0)
    _goal(str(goals), "aaaaaaaa-0000-0000-0000-000000000003", task="t-3-s1-a", projects=["p"], created=iso(created + hour), merged=True, actions=60,
          merge_records=[{"at": created + 3 * hour}], review_rounds=1, subagent_calls=2)
    _goal(str(goals), "aaaaaaaa-0000-0000-0000-000000000004", task="t-3-s2-b-s1-c", projects=["p"], created=iso(created + 2 * hour), merged=True,
          actions=80, merge_records=[{"at": created + 10 * hour}], review_rounds=3, action_budget_cut={"steps": 90, "no_change": True, "stalled": True})
    _goal(str(goals), "aaaaaaaa-0000-0000-0000-000000000005", task="w-9", projects=["p"], created=iso(NOW - 30 * 86400), merged=True)    # out of the window
    _goal(str(goals), "aaaaaaaa-0000-0000-0000-000000000006", review_of="x", task="w-1", projects=["p"], created=iso(created))           # a reviewer
    os.makedirs(str(conversations / "aaaaaaaa000000000000000000000003"))
    with open(str(conversations / "aaaaaaaa000000000000000000000003" / "base_state.json"), "w", encoding="utf-8") as fh:
        json.dump({"stats": {"usage_to_metrics": {"task:task_00000001": {"accumulated_token_usage": {"prompt_tokens": 900, "completion_tokens": 100}}}}}, fh)
    csv = tmp_path / "tokens.csv"
    csv.write_text("\x1b[1mOpen WebUI LXC Container\x1b[m\n"
                   "aaaaaaaa-0000-0000-0000-000000000001,room,9000,1000,10\n"
                   "aaaaaaaa-0000-0000-0000-000000000001,lead-review,5000,0,1\n"
                   "aaaaaaaa-0000-0000-0000-000000000002,room,30000,0,40\n"
                   "aaaaaaaa-0000-0000-0000-000000000003,room,4000,0,5\n"
                   "aaaaaaaa-0000-0000-0000-000000000003,subagent,1000,0,2\n"
                   "aaaaaaaa-0000-0000-0000-000000000004,room,7000,0,9\n", encoding="utf-8")
    got = R.report(str(goals), str(projects), str(conversations), 14, NOW, tokens_file=str(csv))
    rooms, parents = got["periods"]["all"]["rooms"], got["periods"]["all"]["parents"]
    assert got["tokens_from"] == "the gateway (4 of 4 rooms)"
    assert rooms["whole"]["rooms"] == 2 and rooms["whole"]["merged"] == 1 and rooms["whole"]["merged_share"] == 0.5
    assert rooms["whole"]["cuts"] == {"stall": 1} and rooms["whole"]["review_rounds_mean"] == 1.0 and rooms["whole"]["hours_to_merge_median"] == 4.0
    assert rooms["whole"]["tokens_per_room_median"] == 20000.0, "the room's own rows; its review is not its work"
    assert rooms["stage"]["rooms"] == 1 and rooms["stage"]["subagent_runs"] == 2 and rooms["stage"]["subagent_token_share"] == 0.2
    assert rooms["deeper"]["rooms"] == 1 and rooms["deeper"]["cuts"] == {"no_change": 1} and rooms["deeper"]["hours_to_merge_median"] == 8.0
    assert rooms["all"]["rooms"] == 4
    assert parents["whole"] == {"parents": 2, "aged": 2, "done": 1, "done_rate": 0.5, "rooms_per_done_median": 1, "rooms_per_done_mean": 1.0,
                                "tokens_per_done_median": 10000, "tokens_per_done_mean": 10000.0, "hours_to_done_median": 4.0}
    assert parents["deeper"]["parents"] == 1 and parents["deeper"]["done"] == 1 and parents["deeper"]["rooms_per_done_median"] == 2
    assert parents["deeper"]["tokens_per_done_median"] == 12000 and parents["deeper"]["hours_to_done_median"] == 9.0, "t-3: first room -> last merge"
    assert parents["stage"]["parents"] == 0
    young = R.report(str(goals), str(projects), str(conversations), 14, NOW, age_days=7)
    assert young["periods"]["all"]["parents"]["all"]["aged"] == 0 and young["periods"]["all"]["parents"]["all"]["done_rate"] is None
    assert young["tokens_from"] == "none (no --tokens)" and young["periods"]["all"]["rooms"]["stage"]["subagent_token_share"] is None
    split = R.report(str(goals), str(projects), str(conversations), 14, NOW, date=time.strftime("%Y-%m-%d", time.gmtime(created + 86400)))
    assert split["periods"]["before"]["rooms"]["all"]["rooms"] == 4 and split["periods"]["after"]["rooms"]["all"]["rooms"] == 0
    text = R.text(got)
    assert "== all" in text and "rooms   class" in text and "parents class" in text and "tokens from the gateway (4 of 4 rooms)" in text
    assert got["periods"]["all"]["tasks"]["all"]["tasks"] == 4, "the same four rooms are four tasks here"


def test_the_split_report_counts_tasks_as_well_as_rooms(tmp_path):
    """A task re-run in 3 rooms that finally merges is one merged task (the room table says 1/3 merged); the task table counts it once and says what it cost."""
    R = _report()
    goals, projects, conversations = tmp_path / "goals", tmp_path / "projects", tmp_path / "conv"
    goals.mkdir()
    conversations.mkdir()
    created, hour = NOW - 2 * 86400, 3600
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".5Z"      # noqa: E731
    cid = lambda n: "bbbbbbbb-0000-0000-0000-%012d" % n                              # noqa: E731
    _goal(str(goals), cid(1), task="w-1", projects=["p"], created=iso(created), actions=190, action_budget_cut={"steps": 190, "budget": 180})
    _goal(str(goals), cid(2), task="w-1", projects=["p"], created=iso(created + hour), actions=20)
    _goal(str(goals), cid(3), task="w-1", projects=["p"], created=iso(created + 2 * hour), merged=True, merge_records=[{"at": created + 3 * hour}])
    _goal(str(goals), cid(4), task="w-2", projects=["p"], created=iso(created), merged=True, merge_records=[{"at": created + hour}])
    for n in (5, 6, 7, 8):                                                                                   # four rooms, none merged
        _goal(str(goals), cid(n), task="w-3", projects=["p"], created=iso(created + (n - 5) * hour), actions=10)
    _goal(str(goals), cid(9), task="s-4-s1-x", projects=["p"], created=iso(created), cut_depth=1, merged=True, merge_records=[{"at": created + hour}])
    _goal(str(goals), cid(10), task="w-1", projects=["other"], created=iso(created))                       # the same task id in another project is another task
    _goal(str(goals), cid(11), task="w-1", projects=["p"], review_of="x", created=iso(created))            # a reviewer is no room
    got = R.report(str(goals), str(projects), str(conversations), 14, NOW)
    rooms, tasks = got["periods"]["all"]["rooms"]["whole"], got["periods"]["all"]["tasks"]
    assert rooms["rooms"] == 9 and rooms["merged"] == 2, "the room table is unchanged: only the two merged rooms count there"
    assert tasks["whole"] == {"tasks": 4, "tasks_merged": 2, "tasks_merged_share": 0.5, "rooms_per_task_mean": 2.2, "rooms_per_task_max": 4,
                              "rooms_per_merged_task_mean": 2.0, "extra_rooms": 5}
    assert tasks["stage"]["tasks"] == 1 and tasks["stage"]["tasks_merged_share"] == 1.0 and tasks["stage"]["rooms_per_task_max"] == 1
    assert tasks["deeper"]["tasks"] == 0 and tasks["deeper"]["tasks_merged_share"] is None and tasks["deeper"]["rooms_per_task_max"] is None
    assert tasks["all"]["tasks"] == 5 and tasks["all"]["tasks_merged"] == 3 and tasks["all"]["extra_rooms"] == 5
    split = R.report(str(goals), str(projects), str(conversations), 14, NOW, date=time.strftime("%Y-%m-%d", time.gmtime(created + 90 * 60)))
    both = split["periods"]["before"]["tasks"]["all"], split["periods"]["after"]["tasks"]["all"]
    assert both[0]["tasks"] + both[1]["tasks"] >= 5, "a task is seen through the rooms of each period"
    text = R.text(got)
    assert "tasks   class" in text and "rooms/merged" in text
    assert json.loads(json.dumps(got, sort_keys=True))["periods"]["all"]["tasks"]["whole"]["tasks"] == 4
