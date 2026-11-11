"""Phase 2 of the "smart ladder" (owner, 2026-10-22): complexity beside size, a strong plan before the first room, a second free attempt for a stage that starts on strong.

A. The scout (a task) and the splitter (a stage) write `complexity: low|medium|high` and `complexity_why:`; the route is the larger of the size route and the
   complexity's (policy `complexity_medium`, default `high`); an author's own value is never overwritten.
B. Medium or high-complexity work gets one single-shot strong completion before its first room: a `## Plan` section in the task file (`rigcore.roomplan`), again
   once per failed rung given what the previous room left; an author's own plan is never touched; no lane answering means the room starts without one.
C. A stage whose first rung is the strong one has `strong`, another free strong-class lane the gateway lists, then `last-chance`; a stage that starts on `code` is as before.
"""
import importlib
import json

import conftest
import pytest

import test_scout as ts
from test_a_room_out_of_steps_fails_its_lane_2026_10_21 import rig, room                  # noqa: F401 - the `rig` fixture and the goal-record helper

CHECK = "check: npx vitest run src/__tests__/t.test.ts\n"
STAGE = "parent-1-s1-the-first-part-s1-a"      # past the last cut: the money attempt is its (owner 2026-10-24)
STAGE_ROW = "pf-03-s2-the-step-s1-a"
TIERS_RS = [{"alias": "code", "free": True}, {"alias": "strong", "free": True}, {"alias": "reasoning", "free": True}, {"alias": "last-chance", "costs": True}]


def _stage(extra=CHECK, files="src/b.ts"):
    return ts._task(STAGE, files, extra)


def _plans():
    return importlib.import_module("rigcore.roomplan")


# ------------------------------------------------------------------------------------------------------ A: complexity

def test_the_scout_rates_the_complexity_and_a_high_one_is_medium_whatever_its_size():
    s, _sp, _l = ts._mods()
    plan = dict(ts.SMALL_PLAN, complexity="high", complexity_why="geometry shared by two modules")
    _s, norm = ts._validated(plan)
    assert norm["complexity"] == "high" and norm["complexity_why"] == "geometry shared by two modules"
    got, why = s.route(norm, "")
    assert got == "medium" and "complexity high" in why and "geometry" in why
    assert s.route(ts._validated(dict(ts.SMALL_PLAN, complexity="medium"))[1], "")[0] == "small", "medium complexity alone does not move the lane"
    assert ts._validated(dict(ts.SMALL_PLAN, complexity="extreme"))[1]["complexity"] == "", "an unreadable value is no value, never a refusal"
    assert s.route(ts._validated(dict(ts.LARGE_PLAN, complexity="high"))[1], "")[0] == "large", "large stays the splitter's"
    wide = dict(s.DEFAULT_POLICY, complexity_medium=["medium", "high"])
    assert s.route(ts._validated(dict(ts.SMALL_PLAN, complexity="medium"))[1], "", wide)[0] == "medium", "the mapping is policy data"
    assert "complexity" in s.SYSTEM and "complexity_why" in s.SYSTEM


def test_a_scouted_task_gets_complexity_in_its_file_and_an_authors_value_stands(tmp_path):
    root = ts._repo(tmp_path, {"small-1": ts.SMALL})
    res = ts._run(tmp_path, root, ts._model(dict(ts.SMALL_PLAN, complexity="high", complexity_why="a public interface")), write=True)
    meta, text = ts._front(root, "small-1")
    assert res["route"] == "medium" and res["lane"] == "strong" and meta["lane"] == "strong"
    assert meta["complexity"] == "high" and meta["complexity_why"] == "a public interface"
    assert ts._mods()[2].first_rung(text)[0] == "strong"
    _s, _sp, _l = ts._mods()
    mine = ts._task("small-2", "src/a.ts", "complexity: low\ncomplexity_why: my own reading\n")
    root2 = ts._repo(tmp_path / "second", {"small-2": mine})
    ts._run(tmp_path / "second", root2, ts._model(dict(ts.SMALL_PLAN, complexity="high", complexity_why="the model's")), task="small-2", write=True)
    meta, _text = ts._front(root2, "small-2")
    assert meta["complexity"] == "low" and meta["complexity_why"] == "my own reading"


def test_a_stage_is_routed_by_its_complexity_and_the_splitter_writes_it(tmp_path):
    root = ts._repo(tmp_path, {})
    s, sp, ladder = ts._mods()
    lane_of = s.stage_lane_for(str(root))
    stage = {"slug": "x", "title": "x", "files": ["src/b.ts"], "new_files": [], "check": "npm test", "acceptance": "a", "steps": ["do it"]}
    assert lane_of(dict(stage, complexity="high")) == "strong", "a two-line file, but high complexity"
    assert lane_of(dict(stage, complexity="medium")) == "" and lane_of(dict(stage, complexity="low")) == "" and lane_of(stage) == ""
    text = sp.render_stage("t-1", ts.PROJECT, "major", 1, dict(stage, complexity="High", complexity_why="  concurrency\n and caching "), "", [], "2026-10-22",
                           lane=lane_of(dict(stage, complexity="high")))
    assert "complexity: high" in text and "complexity_why: concurrency and caching" in text and ladder.first_rung(text)[0] == "strong"
    plain = sp.render_stage("t-1", ts.PROJECT, "major", 1, dict(stage, complexity="extreme", complexity_why="x"), "", [], "2026-10-22")
    assert "complexity" not in plain, "no value, no why"
    assert "complexity_why" in sp.SYSTEM and "complexity_why" in sp.SCHEMA
    file_text = ts._task(STAGE, "src/b.ts", CHECK + "complexity: high\ncomplexity_why: geometry\n")
    lane, why = s.text_route(str(root), file_text)
    assert lane == "strong" and "complexity high" in why and "geometry" in why
    assert s.text_route(str(root), file_text.replace("complexity: high", "lane: code\ncomplexity: high"))[0] == "", "an author's lane stands"


def test_the_complexity_is_kept_on_the_goal_record_beside_the_outcome(tmp_path):
    path = tmp_path / "t.md"
    path.write_text(ts._task("t-1", "src/a.ts", "complexity: high\ncomplexity_why: geometry\n") + "\n## Plan\n\nchange a.ts first\n", encoding="utf-8")
    conftest.load_review_server(tmp_path)
    brief = importlib.import_module("rigcore.panel.brief")
    assert brief.outcome_marks(str(path)) == {"complexity": "high", "complexity_why": "geometry"}, "a plan without the rig's stamp is not `planned`"
    path.write_text(path.read_text(encoding="utf-8").replace("complexity: high", "complexity: high\nplanned: 2026-10-22 (strong)"), encoding="utf-8")
    assert brief.outcome_marks(str(path))["planned"] is True
    assert brief.outcome_marks(str(tmp_path / "nope.md")) == {}


# ------------------------------------------------------------------------------------------------------ B: the plan

PLAN_TEXT = ("## Changes\n- src/a.ts: `renderThing` gets the new branch\n## Approach\n1. write the test first\n## Edge cases\n- empty selection\n"
             "## Proof\nthe new test is red before and green after\n## Risks\nthe neighbours of renderThing")


def _fake(answer=PLAN_TEXT, used="strong"):
    def complete(system, user):
        complete.calls.append((system, user))
        if isinstance(answer, Exception):
            raise answer
        complete.used = used
        return answer
    complete.calls, complete.used = [], ""
    return complete


def test_the_plan_section_is_read_replaced_and_added_without_touching_the_rest():
    _s, _sp, _l = ts._mods()
    tf = importlib.import_module("rigcore.common.taskfile")
    text = "---\nid: t\n---\n\n# t\n\nbody\n"
    added = tf.with_plan(text, "one\ntwo")
    assert tf.plan_section(added) == "one\ntwo" and added.startswith(text.rstrip("\n"))
    again = tf.with_plan(added + "\n## Out of scope\n\nnothing\n", "three")
    assert tf.plan_section(again) == "three" and "## Out of scope\n\nnothing" in again and "one" not in again and again.count("## Plan") == 1
    assert tf.plan_section("no plan here") == "" and tf.plan_section("---\n## Plan\nx\n---\nbody") == "", "a heading inside the front matter is not a plan"
    assert tf.plan_section(tf.with_plan("---\nid: t\n---\n", "a\n### sub\nb")) == "a\n### sub\nb", "a sub-heading stays in the plan"


def test_a_model_answer_becomes_a_plan_that_cannot_end_its_own_section():
    rp = _plans()
    got = rp.plan_text_of("```markdown\n" + PLAN_TEXT + "\n```")
    assert got.startswith("**Changes**") and "## " not in got and "`renderThing`" in got
    assert rp.plan_text_of("ok") == "" and rp.plan_text_of("") == ""
    assert len(rp.plan_text_of("line\n" * 2000, 300)) < 330 and rp.plan_text_of("line\n" * 2000, 300).endswith("(cut)")


def test_which_work_is_planned_once_per_rung_and_an_authors_plan_is_never_touched(tmp_path):
    root = ts._repo(tmp_path, {}, big=700)
    s, _sp, _l = ts._mods()
    rp = _plans()
    tf = importlib.import_module("rigcore.common.taskfile")
    small = ts._task(STAGE, "src/b.ts", CHECK).replace("`src/a.ts`", "`src/b.ts`")          # the fixture's body names src/a.ts, the 700-line file
    assert rp.wanted(str(root), small, s.DEFAULT_POLICY, 0)[0] is False, "small work of unknown complexity needs no plan"
    assert rp.wanted(str(root), small.replace("acceptance:", "complexity: low\nacceptance:"), s.DEFAULT_POLICY, 0)[0] is False
    for kind in ("medium", "high"):
        assert rp.wanted(str(root), small.replace("acceptance:", "complexity: %s\nacceptance:" % kind), s.DEFAULT_POLICY, 0)[0] is True, kind
    big = ts._task(STAGE, "src/a.ts", CHECK)
    assert rp.wanted(str(root), big, s.DEFAULT_POLICY, 0)[0] is True, "a medium route by size is planned"
    assert rp.wanted(str(root), big, dict(s.DEFAULT_POLICY, plan_enabled=False), 0)[0] is False
    mine = tf.with_plan(big, "my own plan")
    assert rp.wanted(str(root), mine, s.DEFAULT_POLICY, 3) == (False, "the task file carries its author's own plan")
    rigs = rp.plan_into(big, "the rig's plan " * 5, 0, "strong", "2026-10-22")
    assert tf.field(rigs, "planned") == "2026-10-22 (strong)" and tf.field(rigs, "plan_failed") == "0"
    assert rp.wanted(str(root), rigs, s.DEFAULT_POLICY, 0) == (False, "planned already for this rung")
    assert rp.wanted(str(root), rigs, s.DEFAULT_POLICY, 1)[0] is True, "a failed rung makes it again"
    assert rp.wanted(str(root), rp.plan_into(rigs, "again " * 20, 1, "strong", "2026-10-23"), s.DEFAULT_POLICY, 1)[0] is False


def test_the_plan_is_one_completion_over_the_scouts_context_and_writes_the_file_text(tmp_path):
    root = ts._repo(tmp_path, {STAGE: _stage(files="src/a.ts")}, big=700)
    rp = _plans()
    complete = _fake()
    res = rp.run_plan(str(root), ts.PROJECT, STAGE, complete, failed=0, date="2026-10-22")
    assert res["status"] == "planned" and res["lane"] == "strong" and len(complete.calls) == 1
    system, user = complete.calls[0]
    assert "planner" in system and "TASK FILE %s" % STAGE in user and "OUTLINE src/a.ts" in user and "PREVIOUS ATTEMPT" not in user
    tf = importlib.import_module("rigcore.common.taskfile")
    assert "**Changes**" in tf.plan_section(res["text"]) and tf.field(res["text"], "planned") == "2026-10-22 (strong)" and tf.field(res["text"], "plan_failed") == "0"
    (root / "docs" / "TASKS" / (STAGE + ".md")).write_text(res["text"], encoding="utf-8")
    assert rp.run_plan(str(root), ts.PROJECT, STAGE, complete, failed=0)["status"] == "not-wanted" and len(complete.calls) == 1, "once per rung"
    failure = rp.failure_text({"steps_out": {"lane": "strong"}, "outcome_note": "stopped re-reading tool-panel.ts"},
                              [{"where": "src/a.ts:4", "what": "the empty selection is not handled"}])
    again = rp.run_plan(str(root), ts.PROJECT, STAGE, complete, failed=1, failure=failure, date="2026-10-23")
    assert again["status"] == "planned" and len(complete.calls) == 2 and again["text"].count("## Plan") == 1 and tf.field(again["text"], "plan_failed") == "1"
    assert "THE PREVIOUS ATTEMPT AT THIS TASK FAILED" in complete.calls[1][1] and "ran out of its steps" in complete.calls[1][1]
    assert "stopped re-reading" in complete.calls[1][1] and "empty selection" in complete.calls[1][1]


def test_a_lane_that_cannot_answer_or_a_useless_answer_leaves_no_plan_and_says_so(tmp_path):
    root = ts._repo(tmp_path, {STAGE: _stage(files="src/a.ts")}, big=700)
    rp = _plans()
    down = rp.run_plan(str(root), ts.PROJECT, STAGE, _fake(RuntimeError("HTTP 503")))
    assert down["status"] == "unavailable" and "503" in down["why"] and down["text"] == ""
    assert rp.run_plan(str(root), ts.PROJECT, STAGE, _fake("ok"))["status"] == "empty"
    assert rp.run_plan(str(root), ts.PROJECT, "no-such", _fake())["status"] == "not-found"


def test_the_plan_lanes_are_policy_data_and_money_is_never_asked():
    s, _sp, _l = ts._mods()
    rp = _plans()
    assert rp.plan_lanes_of(s.DEFAULT_POLICY) == ["strong", "reasoning"] and s.DEFAULT_POLICY["plan_timeout_s"] >= 600
    assert rp.plan_lanes_of(dict(s.DEFAULT_POLICY, plan_lanes=["last-chance", "plan-paid", "lead", "strong", "../x"])) == ["strong"]


def test_the_worker_brief_carries_the_plan(tmp_path):
    root = ts._repo(tmp_path, {STAGE: _stage(files="src/a.ts")}, big=700)
    rp = _plans()
    res = rp.run_plan(str(root), ts.PROJECT, STAGE, _fake(), date="2026-10-22")
    path = root / "docs" / "TASKS" / (STAGE + ".md")
    conftest.load_review_server(tmp_path)
    brief = importlib.import_module("rigcore.panel.brief")
    before = brief.worker_brief(STAGE, ts.PROJECT, "", "", str(path))
    assert "PLAN (written for you" not in before
    path.write_text(res["text"], encoding="utf-8")
    after = brief.worker_brief(STAGE, ts.PROJECT, "", "", str(path))
    assert "PLAN (written for you" in after and "renderThing" in after and "**Changes**" in after


def test_the_dispatcher_writes_the_lane_and_the_plan_in_one_commit_and_plans_once(tmp_path):
    root = ts._repo(tmp_path, {STAGE: _stage(files="src/a.ts")}, big=700)
    ad = ts._ad(tmp_path)
    complete = _fake()
    ad.plan_complete_for = lambda task, policy: complete
    state = {}
    before = int(ts._git(root, "rev-list", "--count", "HEAD").strip())
    assert ad.pick_after_split(ts._cands(STAGE), state, True)[2]["id"] == STAGE
    meta, text = ts._front(root, STAGE)
    assert meta["lane"] == "strong" and "## Plan" in text and meta["planned"].startswith("20") and meta["plan_failed"] == 0
    assert int(ts._git(root, "rev-list", "--count", "HEAD").strip()) == before + 1, "the lane and the plan are ONE commit"
    assert ts._git(root, "log", "-1", "--format=%s").startswith("route: %s" % STAGE) and state["plan"][STAGE]["status"] == "planned"
    assert len(complete.calls) == 1
    assert ad.pick_after_split(ts._cands(STAGE), state, True)[2]["id"] == STAGE and len(complete.calls) == 1, "the same rung is not planned twice"


def test_a_room_starts_without_a_plan_when_no_lane_answers_and_the_dispatcher_does_not_ask_every_tick(tmp_path):
    root = ts._repo(tmp_path, {STAGE: _stage(files="src/a.ts")}, big=700)
    ad = ts._ad(tmp_path)
    down = _fake(RuntimeError("HTTP 503"))
    ad.plan_complete_for = lambda task, policy: down
    state = {}
    assert ad.pick_after_split(ts._cands(STAGE), state, True)[2]["id"] == STAGE
    meta, text = ts._front(root, STAGE)
    assert meta["lane"] == "strong" and "## Plan" not in text and state["plan"][STAGE]["status"] == "unavailable"
    assert ad.pick_after_split(ts._cands(STAGE), state, True)[2]["id"] == STAGE and len(down.calls) == 1


def test_a_dry_run_and_scout_skip_ask_nothing_and_write_nothing(tmp_path, capsys):
    root = ts._repo(tmp_path, {STAGE: _stage(files="src/a.ts"), "skip-1": ts._task("skip-1", "src/a.ts", "scout: skip\n")}, big=700)
    ad = ts._ad(tmp_path)

    def boom(task, policy):
        raise AssertionError("no model call expected")
    ad.plan_complete_for = boom
    before = ts._git(root, "rev-parse", "HEAD")
    assert ad.pick_after_split(ts._cands(STAGE), {}, False)[2]["id"] == STAGE
    assert "would be planned" in capsys.readouterr().out
    assert ad.pick_after_split(ts._cands("skip-1"), {}, True)[2]["id"] == "skip-1"
    assert ts._git(root, "rev-parse", "HEAD") == before and ts._git(root, "status", "--porcelain") == ""


# ------------------------------------------------------------------------------------------------------ C: the second free attempt

def _stage_on(rig, monkeypatch, lane, task=STAGE_ROW, tiers=TIERS_RS, served=None):                # noqa: F811
    H, L, store = rig
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda *a, **k: tiers)
    if served is not None:
        monkeypatch.setattr(L._gateway, "lane_served", lambda *a, **k: dict(served))
    store["model"]["s"], store["rows"]["s"] = lane, room(task)
    return L, store


def test_a_stage_that_starts_on_strong_gets_another_free_strong_class_attempt_before_the_money_one(rig, monkeypatch):    # noqa: F811
    L, store = _stage_on(rig, monkeypatch, "strong")
    assert L.rotate_worker("s", store["rows"]["s"], 0) == ("switched", "reasoning")
    assert store["rows"]["s"]["model_ladder"]["lanes"] == ["strong", "reasoning", "last-chance"]
    store["model"]["s"] = "reasoning"
    assert L.rotate_worker("s", store["rows"]["s"], 1) == ("switched", "last-chance")
    assert store["rows"]["s"]["model_failures"] == {"strong": 1, "reasoning": 1}


def test_a_stage_that_starts_on_code_and_a_whole_task_on_strong_are_as_before(rig, monkeypatch):                          # noqa: F811
    L, store = _stage_on(rig, monkeypatch, "code")
    assert L.rotate_worker("s", store["rows"]["s"], 0) == ("switched", "strong")
    assert store["rows"]["s"]["model_ladder"]["lanes"] == ["code", "strong", "last-chance"]
    L, store = _stage_on(rig, monkeypatch, "strong", task="pf-03-the-whole-task")
    assert L.rotate_worker("s", store["rows"]["s"], 0) == ("split", "") and store["rows"]["s"]["model_ladder"]["lanes"] == ["strong"]


def test_the_second_attempt_needs_a_lane_the_gateway_lists_and_a_model_that_is_not_the_one_that_failed(rig, monkeypatch):  # noqa: F811
    L, store = _stage_on(rig, monkeypatch, "strong", tiers=[{"alias": "code"}, {"alias": "strong"}, {"alias": "last-chance", "costs": True}])
    assert L.rotate_worker("s", store["rows"]["s"], 0) == ("switched", "last-chance"), "no strong-class peer on this gateway: as before"
    L, store = _stage_on(rig, monkeypatch, "strong", served={"strong": "famA", "reasoning": "famA", "last-chance": "famB"})
    assert L.rotate_worker("s", store["rows"]["s"], 0) == ("switched", "last-chance"), "a peer served by the model that failed is no second chance"
    L, store = _stage_on(rig, monkeypatch, "strong", served={"strong": "famA", "reasoning": "famB", "last-chance": "famC"})
    assert L.rotate_worker("s", store["rows"]["s"], 0) == ("switched", "reasoning")


def test_the_ladder_builder_gives_peers_to_a_strong_stage_only():
    ladder = importlib.import_module("rigcore.common.ladder")
    assert ladder.build_ladder("strong", "strong", True, ["strong", "reasoning"]) == ["strong", "reasoning", "last-chance"]
    assert ladder.build_ladder("strong", "strong", True) == ["strong", "last-chance"] and ladder.build_ladder("strong", "strong", False, ["reasoning"]) == ["strong"]
    assert ladder.build_ladder("code", "strong", True, ["reasoning"]) == ["code", "strong", "last-chance"]
    assert ladder.build_ladder("strong", "strong", True, ["code", "last-chance", "plan-paid"]) == ["strong", "last-chance"], "only the strong class, never money"
