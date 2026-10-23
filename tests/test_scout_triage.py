"""rig-bridge-2026-10-06: the dispatcher prefers staged tasks with a check; a task without one, or too big, is scouted first.

Measured 2026-10-05: a task of at most 3 files WITH a `check:` finishes in 10-60 calls on whatever model answers; big
unstaged tasks burn hundreds of millions of tokens. `rigcore.scout.triage` classes a task by rules (no model),
`rig-autodispatch.triage_order` puts staged/direct tasks before those that need the scout, the scout's lane is
configurable, and `scout: skip` in a task file dispatches it as written.
"""
import json
import urllib.error

import test_scout as ts

CHECK = "check: npx vitest run src/__tests__/t.test.ts\n"
DIRECT = ts._task("direct-1", "src/a.ts", CHECK)
NOCHECK = ts._task("nocheck-1", "src/a.ts")
BIGCHECKED = ts._task("bigchecked-1", "src/a.ts, src/b.ts, src/c.ts, src/d.ts, src/e.ts", CHECK)
SIZED = ts._task("sized-1", "src/a.ts", CHECK + "size: L\n")
LONG = ts._task("long-1", "src/a.ts", CHECK).replace('acceptance: "it works"', 'acceptance: "%s"' % ("word " * 200))
STAGE = ts._task("parent-1-s1-the-first-part", "src/a.ts", CHECK)
BYPASS = ts._task("bypass-1", "src/a.ts", "scout: skip\n")
NOSUCHRUNNER = ts._task("badcheck-1", "src/a.ts", "check: make all\n")
OVERESTIMATE = ts._task("estimate-1", "src/a.ts", CHECK + "estimate_h: 24\n")        # the readiness check's `needs_split` (taskready): the scout plans it first
SMALLESTIMATE = ts._task("estimate-2", "src/a.ts", CHECK + "estimate_h: 2\n")
ALL = {"direct-1": DIRECT, "nocheck-1": NOCHECK, "bigchecked-1": BIGCHECKED, "sized-1": SIZED, "long-1": LONG,
       "parent-1-s1-the-first-part": STAGE, "bypass-1": BYPASS, "badcheck-1": NOSUCHRUNNER, "estimate-1": OVERESTIMATE, "estimate-2": SMALLESTIMATE}


def _kind(tmp_path, root, name, **kw):
    s, _sp, _l = ts._mods()
    got = s.triage(ts.PROJECT, str(root), name, ALL[name], **kw)
    return got["kind"]


def test_triage_sends_direct_only_what_is_already_small_and_measurable(tmp_path):
    root = ts._repo(tmp_path, ALL)
    assert _kind(tmp_path, root, "direct-1") == "direct"
    assert _kind(tmp_path, root, "parent-1-s1-the-first-part") == "staged"
    assert _kind(tmp_path, root, "bypass-1") == "bypass" and _kind(tmp_path, root, "estimate-2") == "direct"
    for name in ("nocheck-1", "bigchecked-1", "sized-1", "long-1", "badcheck-1", "estimate-1"):
        assert _kind(tmp_path, root, name) == "scout", name


def test_a_bad_earlier_room_or_a_valid_scout_plan_changes_the_class(tmp_path):
    root = ts._repo(tmp_path, ALL)
    records = [{"task": "direct-1", "classes": ["context-exhausted"], "cid8": "abcd1234"}]
    assert _kind(tmp_path, root, "direct-1", records=records) == "scout"
    assert _kind(tmp_path, root, "nocheck-1", cached="small") == "direct"
    assert _kind(tmp_path, root, "nocheck-1", cached="medium") == "direct"


def test_the_pool_puts_staged_and_checked_tasks_before_tasks_that_need_the_scout(tmp_path, capsys):
    ts._repo(tmp_path, ALL)
    ad = ts._ad(tmp_path)
    cands = ts._cands("nocheck-1", "bigchecked-1", "direct-1", "parent-1-s1-the-first-part", "long-1")
    order = [c[2]["id"] for c in ad.triage_order(cands, {}, False)]
    assert order == ["parent-1-s1-the-first-part", "direct-1", "nocheck-1", "bigchecked-1", "long-1"], order
    assert "triage:" in capsys.readouterr().out


def test_a_dry_run_dispatches_the_direct_task_that_ranked_behind_a_task_needing_the_scout(tmp_path):
    ts._repo(tmp_path, ALL)
    ad = ts._ad(tmp_path)
    picked = ad.pick_after_split(ts._cands("nocheck-1", "direct-1"), {}, False)
    assert picked[2]["id"] == "direct-1"


def test_a_staged_or_directly_small_task_with_a_check_is_dispatched_with_no_model_call(tmp_path):
    ts._repo(tmp_path, ALL)
    ad = ts._ad(tmp_path)

    def boom(task):
        raise AssertionError("a task a room can start on as it is must not be scouted or split")
    ad.scout_complete_for = boom
    ad.split_complete_for = boom
    for name in ("direct-1", "parent-1-s1-the-first-part"):
        assert ad.pick_after_split(ts._cands(name), {}, True)[2]["id"] == name


def test_a_live_tick_scouts_the_best_task_that_needs_it_first_so_a_queue_of_direct_ones_never_starves_it(tmp_path):
    root = ts._repo(tmp_path, ALL)
    ad = ts._ad(tmp_path)
    model = ts._model(ts.SMALL_PLAN)
    ad.scout_complete_for = lambda task: model
    state = {}
    picked = ad.pick_after_split(ts._cands("direct-1", "nocheck-1"), state, True)
    assert len(model.calls) == 1 and state["scout"]["nocheck-1"]["route"] == "small"
    assert picked[2]["id"] == "nocheck-1"
    # planned, it is a direct task now: the next tick asks nothing and keeps the pool's order
    again = ad.pick_after_split(ts._cands("direct-1", "nocheck-1"), state, True)
    assert again[2]["id"] == "direct-1" and len(model.calls) == 1


def test_a_task_whose_scout_failed_is_not_asked_first_every_tick(tmp_path):
    ts._repo(tmp_path, ALL)
    ad = ts._ad(tmp_path)
    down = ts._model(RuntimeError("503"))
    ad.scout_complete_for = lambda task: down
    ad.split_complete_for = lambda task: ts._model(ts.STAGES)
    state = {}
    first = ad.pick_after_split(ts._cands("direct-1", "nocheck-1"), state, True)
    assert first[2]["id"] == "direct-1", "a scout that could not answer does not let the task jump the queue"
    assert state["scout"]["nocheck-1"]["status"] == "unavailable"
    n = len(down.calls)
    assert ad.pick_after_split(ts._cands("direct-1", "nocheck-1"), state, True)[2]["id"] == "direct-1"
    assert len(down.calls) == n


def test_scout_skip_in_the_task_file_dispatches_it_as_written_without_the_model(tmp_path):
    ts._repo(tmp_path, ALL)
    ad = ts._ad(tmp_path)

    def boom(task):
        raise AssertionError("a bypassed task must not be scouted or split")
    ad.scout_complete_for = boom
    ad.split_complete_for = boom
    assert ad.pick_after_split(ts._cands("bypass-1"), {}, True)[2]["id"] == "bypass-1"


def test_prefer_direct_off_in_the_policy_or_environment_keeps_the_pools_order(tmp_path):
    ts._repo(tmp_path, ALL)
    ad = ts._ad(tmp_path)
    (tmp_path / "panel-state" / "scout-policy.json").write_text(json.dumps({"scout": {"prefer_direct": False}}),
                                                                encoding="utf-8")
    cands = ts._cands("nocheck-1", "direct-1")
    assert [c[2]["id"] for c in ad.triage_order(cands, {}, False)] == ["nocheck-1", "direct-1"]
    (tmp_path / "panel-state" / "scout-policy.json").unlink()
    ad.PREFER_DIRECT = "off"
    assert [c[2]["id"] for c in ad.triage_order(cands, {}, False)] == ["nocheck-1", "direct-1"]


def test_the_scouts_lane_is_configurable_and_a_lane_the_gateway_lacks_falls_back_to_the_default(tmp_path):
    ad = ts._ad(tmp_path)
    s = ad.rig_scout
    assert s.scout_lane({"lane": ""}, env={}) == "" and s.scout_lane({"lane": "tiny"}, env={}) == "tiny"
    assert s.scout_lane({"lane": "tiny"}, env={"AUTODISPATCH_SCOUT_LANE": "quick"}) == "quick"
    (tmp_path / "panel-state" / "scout-policy.json").write_text(json.dumps({"scout": {"lane": "tiny"}}),
                                                                encoding="utf-8")
    seen = []

    def fake(url, key, system, user, **kw):
        seen.append(dict(kw))
        if kw.get("lane") == "tiny":
            raise urllib.error.HTTPError("u", 404, "no such lane", {}, None)
        return "{}"
    ad.rig_split.gateway_complete = fake
    assert ad.scout_complete_for("t-1")("sys", "usr") == "{}"
    assert seen[0]["lane"] == "tiny" and "lane" not in seen[1] and seen[1]["caller"] == "lead-scout"
