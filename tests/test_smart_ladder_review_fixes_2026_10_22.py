"""The independent review of the smart ladder (owner's phase 1 and 2, 2026-10-21/22): eight fixes, each with its test.

1. A room whose lane was dark when it hit the step limit is no failure of the lane (`common.infraend`: guard.json `dead_lanes`, the audit's hold, mostly LLM
   errors) - the lane is never credited, so no heir walks towards the paid rung.            (the room cases are in test_a_room_out_of_steps_fails_its_lane_2026_10_21.py)
2. `before_room` re-reads the task file after the plan call, so an edit made meanwhile is never reverted.
3. The plan refuses the model's reasoning text and a truncated answer.
4. Money by the gateway's positive word (`deployment_is_free`: `model_info.free` or zero costs), never by a lane's or a provider's name.
5. The scout's cached `text_sha` is renewed after a `route:` commit.
6. Size is read from `files:` and heavy checks from `check:` and the test paths, not from prose.
7. The plan step has one wall-time deadline, backs off after a failure and does not ask again for a plan it made and could not commit.
8. (the end of a ladder, the lane the room ran on, a re-opened task: in the out-of-steps test file)
"""
import importlib
import json
import time
import urllib.error

import conftest
import pytest

import test_scout as ts
from test_a_room_out_of_steps_fails_its_lane_2026_10_21 import rig, room                  # noqa: F401
from test_complexity_plan_and_second_strong_attempt_2026_10_22 import (CHECK, STAGE, TIERS_RS, _fake, _stage, _stage_on, PLAN_TEXT)       # noqa: F401


def _mod(name):
    return importlib.import_module(name)


# ------------------------------------------------------------------------------------------------------ 1: the one reading of an infra end

def test_the_three_questions_of_an_infra_end_are_asked_in_one_place():
    ie = _mod("rigcore.common.infraend")
    assert ie.lane_dead("code", {"dead_lanes": ["code"]}) and ie.lane_dead("code-fb3", {"dead_lanes": ["code"]}) and ie.lane_dead("litellm_proxy/code", {"dead_lanes": ["code-fb1"]})
    assert not ie.lane_dead("code", {"dead_lanes": ["strong"], "usable_lanes": []}) and not ie.lane_dead("", {"dead_lanes": [""]}) and not ie.lane_dead("code", {}), "unmeasured is not dead"
    assert ie.held_by_audit("r1", {"held": {"r1": {}}}) and not ie.held_by_audit("r2", {"held": {"r1": {}}}) and not ie.held_by_audit("r1", {}) and not ie.held_by_audit("r1", None)
    llm = [{"kind": "ConversationErrorEvent", "code": "LLMServiceUnavailableError", "detail": "503"}] * 3
    assert ie.mostly_llm_errors(llm)[0] is True
    assert ie.mostly_llm_errors(llm[:2])[0] is False, "two are a hiccup"
    tools = [{"kind": "AgentErrorEvent", "error": "Tool 'x' not found", "tool_name": "x"}] * 4
    assert ie.mostly_llm_errors(llm + tools)[0] is False, "three of seven is not most"
    assert ie.mostly_llm_errors(llm + tools[:2])[0] is True
    limit = {"kind": "ConversationErrorEvent", "code": "MaxIterationsReached", "detail": "Agent reached maximum iterations limit (300)."}
    assert ie.mostly_llm_errors(llm + [limit] * 5)[0] is True, "the room's own step limit is not one of the errors it is judged by"
    assert ie.infra_reading("r1", "code", {"dead_lanes": ["code"]}, [], {}).startswith("its lane (code) is dead")
    assert "audit holds" in ie.infra_reading("r1", "code", {}, [], {"held": {"r1": 1}})
    assert "LLM or gateway" in ie.infra_reading("r1", "code", {}, llm, {}) and ie.infra_reading("r1", "code", {}, tools, {}) == ""
    assert ie.audit_state("/nonexistent/room-audit.json") == {}


def test_the_audit_hold_reads_a_dark_lane_the_way_the_ladder_does():
    hold = _mod("rigcore.audit.hold")
    assert hold._infraend.lane_dead("code-fb1", {"dead_lanes": ["code"]}) and not hold._infraend.lane_dead("code", {"dead_lanes": []}), "one reading, shared with the ladder"


# ------------------------------------------------------------------------------------------------------ 4: money, by the gateway's word

def test_a_deployment_is_free_only_when_the_gateway_says_so():
    ladder = _mod("rigcore.common.ladder")
    free = ladder.deployment_is_free
    assert free({"free": True}) and free({"price_class": "free"}) and free({"free": True, "input_cost_per_token": 0})
    assert not free({"input_cost_per_token": 0, "output_cost_per_token": 0.0}), "zero costs alone prove nothing: an included row and a pay-as-you-go one are written at zero too"
    assert not free(None) and not free({}) and not free({"free": "yes"}) and not free({"free": 1}), "no word, no money"
    assert not free({"input_cost_per_token": 0}), "one zero is not both"
    assert not free({"free": True, "output_cost_per_token": 0.000002}) and not free({"input_cost_per_token": 1e-7, "output_cost_per_token": 0}), "a price is a price"
    rows = [{"alias": "strong", "free": True}, {"alias": "strong-fb1", "free": True}, {"alias": "reasoning", "free": True}, {"alias": "reasoning-fb1"},
            {"alias": "code", "free": True, "costs": True}]
    assert ladder.lane_is_free(rows, "strong") and ladder.lane_is_free(rows, "strong-fb1")
    assert not ladder.lane_is_free(rows, "reasoning"), "one unmarked fallback is a place to fall through to money"
    assert not ladder.lane_is_free(rows, "code") and not ladder.lane_is_free(rows, "nope") and not ladder.lane_is_free([], "strong") and not ladder.lane_is_free(None, "strong")


def test_the_gateway_rows_carry_the_positive_word_and_keep_the_old_flag(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    gw = _mod("rigcore.gateway")

    class Answer:
        def json(self):
            return {"data": [
                {"model_name": "strong", "litellm_params": {"model": "p/a"}, "model_info": {"free": True}},
                {"model_name": "strong-fb1", "litellm_params": {"model": "p/b"}, "model_info": {"input_cost_per_token": 0.000001}},
                {"model_name": "code", "litellm_params": {"model": "q/c"}},
                {"model_name": "bulk", "litellm_params": {"model": "mistral/d"}, "model_info": {"free": True}}]}
    monkeypatch.setattr(gw.requests, "get", lambda *a, **k: Answer())
    by = {r["alias"]: r for r in gw.litellm_tiers("http://gateway", "k")}
    assert by["strong"]["free"] is True and by["strong-fb1"]["free"] is False and by["code"]["free"] is False and by["code"]["price_class"] == "unknown"
    assert by["bulk"]["costs"] is False and by["strong"]["costs"] is False, "a provider name is no evidence: `mistral/` with the free word is free"
    assert by["strong-fb1"]["costs"] is True and by["code"]["costs"] is True, "priced, or no word at all: money"


def test_the_second_free_attempt_needs_a_lane_whose_every_deployment_is_free(rig, monkeypatch):                    # noqa: F811
    own = [{"alias": "code", "free": True}, {"alias": "strong", "free": True}, {"alias": "last-chance", "costs": True}]
    for tiers in (own + [{"alias": "reasoning", "free": True}, {"alias": "reasoning-fb1"}],                    # a fallback that says nothing
                  own + [{"alias": "reasoning"}],                                                              # no word at all
                  own + [{"alias": "reasoning", "free": True, "costs": True}]):                                  # flagged paid
        L, store = _stage_on(rig, monkeypatch, "strong", tiers=tiers)
        assert L.rotate_worker("s", store["rows"]["s"], 0) == ("switched", "last-chance"), tiers
        assert store["rows"]["s"]["model_ladder"]["lanes"] == ["strong", "last-chance"]


def test_the_plan_lanes_are_asked_only_when_the_router_says_every_deployment_is_free(tmp_path):
    s, _sp, _l = ts._mods()
    rp = _mod("rigcore.roomplan")
    assert rp.plan_lanes_of(s.DEFAULT_POLICY, lambda lane: lane == "reasoning") == ["reasoning"]
    assert rp.plan_lanes_of(s.DEFAULT_POLICY, lambda lane: False) == []
    assert rp.plan_lanes_of(dict(s.DEFAULT_POLICY, plan_lanes=["last-chance", "strong"]), lambda lane: True) == ["strong"], "a name that is money is refused before the router is asked"


ROUTER = """model_list:
  - model_name: strong
    litellm_params: {model: "p/m1"}
    model_info: {free: true}
  - model_name: strong-fb1
    litellm_params: {model: "p/m2", input_cost_per_token: 0, output_cost_per_token: 0}
    model_info: {price_class: free}
  - model_name: reasoning
    litellm_params: {model: "p/m3"}
    model_info: {free: true}
  - model_name: reasoning-fb1
    litellm_params: {model: "p/m4"}
  - model_name: priced
    litellm_params: {model: "p/m5", input_cost_per_token: 0.000001}
    model_info: {price_class: priced, free: true}
router_settings:
  fallbacks:
    - strong: [strong-fb1]
    - reasoning: [reasoning-fb1]
"""


def test_the_router_config_says_a_lane_is_free_only_for_its_whole_chain(tmp_path, monkeypatch):
    ts._ad(tmp_path)
    lr = _mod("rigcore.dispatcher.laneread")
    path = tmp_path / "config.yaml"
    path.write_text(ROUTER, encoding="utf-8")
    monkeypatch.setattr(lr._knobs, "ROUTER_CONFIG", str(path))
    assert lr.router_lane_is_free("strong")[0] is True, "a free flag, and the planner's free stamp, are positive words"
    ok, why = lr.router_lane_is_free("reasoning")
    assert ok is False and "p/m4" in why, "the fallback says nothing: not free"
    assert lr.router_lane_is_free("priced")[0] is False, "a priced stamp is money whatever else the row says"
    assert lr.router_lane_is_free("nope")[0] is False
    monkeypatch.setattr(lr._knobs, "ROUTER_CONFIG", str(tmp_path / "missing.yaml"))
    assert lr.router_lane_is_free("strong")[0] is False, "unreadable is not free"


# ------------------------------------------------------------------------------------------------------ 3: the plan refuses a thought process and a half answer

class _Reply:
    def __init__(self, message, finish="stop"):
        self.body = json.dumps({"choices": [{"message": message, "finish_reason": finish}]}).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.body


def test_a_prose_caller_never_gets_the_reasoning_text_of_a_model_that_answered_nothing(monkeypatch):
    s, sp, _l = ts._mods()
    thought = {"content": "", "reasoning_content": "let me think {\"a\": 1} so the plan is..."}
    monkeypatch.setattr(sp.urllib.request, "urlopen", lambda *a, **k: _Reply(thought))
    assert "let me think" in sp.gateway_complete("http://g", "k", "s", "u"), "the JSON callers still may"
    with pytest.raises(RuntimeError):
        sp.gateway_complete("http://g", "k", "s", "u", reasoning_ok=False)
    monkeypatch.setattr(sp.urllib.request, "urlopen", lambda *a, **k: _Reply({"content": "the plan", "reasoning_content": "x"}, "length"))
    got = sp.gateway_complete("http://g", "k", "s", "u", reasoning_ok=False)
    assert str(got) == "the plan" and got.finish == "length"


def test_a_plan_cut_off_by_the_token_limit_is_asked_again_shorter_and_never_kept_half(tmp_path):
    root = ts._repo(tmp_path, {STAGE: _stage(files="src/a.ts")}, big=700)
    s, sp, _l = ts._mods()
    rp = _mod("rigcore.roomplan")

    def reply(text, finish):
        out = sp.Answer(text)
        out.finish = finish
        return out
    answers = [reply("## Changes\n- src/a.ts: half a plan that was cut o", "length"), reply(PLAN_TEXT, "stop")]

    def complete(system, user):
        complete.calls.append(user)
        complete.used = "strong"
        return answers[len(complete.calls) - 1]
    complete.calls, complete.used = [], ""
    res = rp.run_plan(str(root), ts.PROJECT, STAGE, complete, date="2026-10-22")
    assert res["status"] == "planned" and len(complete.calls) == 2 and rp.SHORTER in complete.calls[1] and "half a plan" not in res["text"]
    answers[:] = [reply("half", "length"), reply("still half and cut o", "length")]
    complete.calls[:] = []
    cut = rp.run_plan(str(root), ts.PROJECT, STAGE, complete, date="2026-10-22")
    assert cut["status"] == "truncated" and cut["text"] == "" and len(complete.calls) == 2 and "truncated" in rp.FAILED_STATUSES


# ------------------------------------------------------------------------------------------------------ 2, 5, 7: the dispatcher step

def _repo_with_stage(tmp_path, big=700):
    root = ts._repo(tmp_path, {STAGE: _stage(files="src/a.ts")}, big=big)
    return root, root / "docs" / "TASKS" / (STAGE + ".md")


def _commit_all(root, message):
    ts._git(root, "add", "-A")
    ts._git(root, "commit", "-q", "-m", message)


def _planning_while(ad, during, answer=PLAN_TEXT):
    """A plan completion that runs `during()` - what somebody does to the task file while the plan call is out - before it answers."""
    complete = _fake(answer)

    def planner(task, policy):
        def wrapped(system, user):
            during()
            out = complete(system, user)
            wrapped.used = complete.used
            return out
        wrapped.used = ""
        return wrapped
    ad.plan_complete_for = planner
    return complete


def test_an_edit_made_while_the_plan_was_being_written_is_never_reverted(tmp_path):
    root, path = _repo_with_stage(tmp_path)
    ad = ts._ad(tmp_path)

    def owner_edits():
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("severity: major", "severity: major\nblocked_on: waiting for the owner's answer") + "\nAn owner note, written during the call.\n", encoding="utf-8")
        _commit_all(root, "the owner edits the stage")
    complete = _planning_while(ad, owner_edits)
    assert ad.pick_after_split(ts._cands(STAGE), {}, True)[2]["id"] == STAGE and len(complete.calls) == 1
    meta, text = ts._front(root, STAGE)
    assert meta["blocked_on"] == "waiting for the owner's answer" and "An owner note, written during the call." in text, "the owner's edit survives"
    assert meta["lane"] == "strong" and "## Plan" in text and ts._git(root, "status", "--porcelain") == ""


def test_an_author_who_wrote_a_plan_or_a_lane_meanwhile_keeps_it(tmp_path):
    root, path = _repo_with_stage(tmp_path)
    ad = ts._ad(tmp_path)

    def author_writes():
        path.write_text(path.read_text(encoding="utf-8").replace("severity: major", "severity: major\nlane: code") + "\n## Plan\n\nMy own plan, not the rig's.\n", encoding="utf-8")
        _commit_all(root, "the author plans it")
    _planning_while(ad, author_writes)
    assert ad.pick_after_split(ts._cands(STAGE), {}, True)[2]["id"] == STAGE
    meta, text = ts._front(root, STAGE)
    assert meta["lane"] == "code" and "My own plan, not the rig's." in text and "planned" not in meta and text.count("## Plan") == 1


def test_a_task_file_that_is_gone_after_the_call_is_not_written_back(tmp_path):
    root, path = _repo_with_stage(tmp_path)
    ad = ts._ad(tmp_path)

    heads = []

    def moved_to_done():
        (root / "docs" / "TASKS" / "done").mkdir()
        ts._git(root, "mv", "docs/TASKS/%s.md" % STAGE, "docs/TASKS/done/%s.md" % STAGE)
        ts._git(root, "commit", "-q", "-m", "done")
        heads.append(ts._git(root, "rev-parse", "HEAD"))
    _planning_while(ad, moved_to_done)
    assert ad.pick_after_split(ts._cands(STAGE), {}, True)[2]["id"] == STAGE
    assert ts._git(root, "rev-parse", "HEAD") == heads[0] and not path.exists(), "the file stays where it was moved: nothing is re-created"


def test_a_plan_whose_commit_was_refused_is_committed_next_tick_without_asking_again(tmp_path):
    root, path = _repo_with_stage(tmp_path)
    ad = ts._ad(tmp_path)
    complete = _planning_while(ad, lambda: path.write_text(path.read_text(encoding="utf-8") + "\nan uncommitted jot\n", encoding="utf-8"))      # a dirty file: the commit refuses
    state = {}
    assert ad.pick_after_split(ts._cands(STAGE), state, True)[2]["id"] == STAGE
    assert state["plan"][STAGE]["status"] == "uncommitted" and state["plan"][STAGE]["plan"] and len(complete.calls) == 1
    ts._git(root, "checkout", "--", "docs")                                                                      # the owner's jot is gone
    ad.plan_complete_for = lambda task, policy: (_ for _ in ()).throw(AssertionError("a plan that was made is not asked for again"))
    assert ad.pick_after_split(ts._cands(STAGE), state, True)[2]["id"] == STAGE
    meta, text = ts._front(root, STAGE)
    assert "## Plan" in text and "**Changes**" in text and state["plan"][STAGE]["status"] == "planned"


@pytest.mark.parametrize("answer, status", [("ok", "empty"), (RuntimeError("HTTP 503"), "unavailable")])
def test_a_plan_step_that_made_no_plan_is_not_repeated_every_tick(tmp_path, answer, status):
    root, path = _repo_with_stage(tmp_path)
    ad = ts._ad(tmp_path)
    complete = _planning_while(ad, lambda: None, answer)
    state = {}
    for _tick in range(3):
        assert ad.pick_after_split(ts._cands(STAGE), state, True)[2]["id"] == STAGE
    assert len(complete.calls) == 1 and state["plan"][STAGE]["status"] == status and "## Plan" not in path.read_text(encoding="utf-8")


def test_the_scouts_cached_hash_follows_the_task_file_through_a_route_commit(tmp_path):
    root = ts._repo(tmp_path, {"direct-1": ts._task("direct-1", "src/a.ts", CHECK)}, big=700)
    ad = ts._ad(tmp_path)
    s, _sp, _l = ts._mods()
    ad.plan_complete_for = lambda task, policy: _fake()
    path = root / "docs" / "TASKS" / "direct-1.md"
    entry = {"status": "scouted", "route": "medium", "text_sha": s.text_sha(path.read_text(encoding="utf-8")), "base": ts._git(root, "rev-parse", "HEAD").strip(),
             "files": [], "at": time.time(), "project": ts.PROJECT}
    state = {"scout": {"direct-1": entry}}
    assert ad.pick_after_split(ts._cands("direct-1"), state, True)[2]["id"] == "direct-1"
    text = path.read_text(encoding="utf-8")
    assert "lane: strong" in text, "the lane was written"
    assert entry["text_sha"] == s.text_sha(text) and s.still_valid(entry, str(root), text), "the scout is not asked again for a file it planned"


def test_the_whole_plan_step_has_one_deadline_over_lanes_and_retries(tmp_path, monkeypatch):
    ad = ts._ad(tmp_path)
    g = ad.plan_complete_for.__globals__
    plans, split = g["_optional"].rig_plan, g["_optional"].rig_split

    class Clock:
        now = 1000.0

        def time(self):
            return self.now
    clock, seen = Clock(), []

    def gateway(url, key, system, user, **kw):
        seen.append(kw)
        clock.now += 400
        raise urllib.error.HTTPError("http://g", 503, "busy", {}, None)
    monkeypatch.setitem(g, "time", clock)
    monkeypatch.setattr(g["_laneread"], "router_lane_is_free", lambda lane: (True, ""))
    monkeypatch.setattr(split, "gateway_complete", gateway)
    monkeypatch.setattr(split, "read_key", lambda *a, **k: "k")
    policy = g["_optional"].rig_scout.DEFAULT_POLICY
    complete = ad.plan_complete_for("t-1", policy)
    with pytest.raises(urllib.error.HTTPError):
        complete("s", "u")
    assert [kw["timeout"] for kw in seen] == [600, 500, 100] and all(kw["attempts"] == 1 and kw["reasoning_ok"] is False for kw in seen), seen
    assert [kw["lane"] for kw in seen] == ["strong", "strong", "reasoning"] and policy["plan_deadline_s"] == 900
    assert plans.PLAN_CALLER == seen[0]["caller"]


def test_a_plan_lane_the_router_does_not_call_free_is_never_asked(tmp_path, monkeypatch):
    ad = ts._ad(tmp_path)
    g = ad.plan_complete_for.__globals__
    split = g["_optional"].rig_split
    seen = []
    monkeypatch.setattr(g["_laneread"], "router_lane_is_free", lambda lane: (lane == "reasoning", "x"))
    monkeypatch.setattr(split, "gateway_complete", lambda url, key, system, user, **kw: seen.append(kw["lane"]) or "answer")
    monkeypatch.setattr(split, "read_key", lambda *a, **k: "k")
    complete = ad.plan_complete_for("t-1", g["_optional"].rig_scout.DEFAULT_POLICY)
    assert complete("s", "u") == "answer" and seen == ["reasoning"] and complete.used == "reasoning"
    monkeypatch.setattr(g["_laneread"], "router_lane_is_free", lambda lane: (False, "x"))
    with pytest.raises(RuntimeError, match="free by the router config"):
        ad.plan_complete_for("t-1", g["_optional"].rig_scout.DEFAULT_POLICY)("s", "u")
