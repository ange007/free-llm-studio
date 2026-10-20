"""rig-host-2026-10-11-a-room-keeps-ending-on-a-lane-fault-nothing-moves.

Measured 2026-10-11 on 109:
 * room daa18ab8 (on `strong`) ended `error` on `LLMRateLimitError: 429 "You exceeded your current quota, please check your plan
   and billing details"`; canvas-lane-follow resumed it onto the same exhausted head, and the bridge logged "chain ended, nowhere
   to go" 75 times in 14 h because `next_tier_link` knew no way off a lane that is not a peer lane.
 * room c951260b ended `error` on `litellm.NotFoundError 404 "Received Model Group=reasoning ... Nvidia_nimException 404"`:
   no INFRA marker named it, so it was never resumed.
"""
import asyncio
import importlib.util
import types

import conftest
from test_quota_gate import CF, NOW, _gate

QUOTA = {"kind": "ConversationErrorEvent", "code": "LLMRateLimitError",
         "detail": 'litellm.RateLimitError: 429 "You exceeded your current quota, please check your plan and billing details."'}
MINUTE = {"kind": "ConversationErrorEvent", "code": "LLMRateLimitError",
          "detail": "429 You exceeded your current quota ... quotaId: GenerateRequestsPerMinutePerProject, retryDelay: 20s"}
GONE = {"kind": "ConversationErrorEvent", "code": "LLMNotFoundError",
        "detail": 'litellm.NotFoundError: Received Model Group=reasoning\nNvidia_nimException - 404 page not found'}
CONVERSATION = {"kind": "ConversationErrorEvent", "code": "NotFound", "detail": "404 conversation 1234 not found"}


def _infra():
    spec = importlib.util.spec_from_file_location("infra_fault_lane", conftest.INFRA_FAULT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_spent_quota_and_a_removed_model_are_lane_faults_and_a_minute_limit_or_a_missing_conversation_are_not():
    module = _infra()
    assert module.lane_fault(QUOTA) == "spent"
    assert module.lane_fault(GONE) == "gone"
    assert module.lane_fault(MINUTE) == ""
    assert module.lane_fault(CONVERSATION) == ""
    assert module.lane_of_fault(GONE) == "reasoning"


def test_a_removed_model_is_infra_so_the_room_resumes_after_the_repair_and_a_missing_conversation_stays_the_projects():
    module = _infra()
    assert module.classify(GONE)[0] is True
    assert module.classify(QUOTA)[0] is True
    assert module.classify(CONVERSATION)[0] is False


def test_quota_gate_reads_a_spent_quota_429_as_the_account_and_a_per_minute_one_as_a_wait(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    params = CF["litellm_params"]
    assert module.learn_balance(params, QUOTA["detail"], NOW)
    assert module.learn_balance(params, MINUTE["detail"], NOW) is None
    assert module.learn_balance(params, "429 Too Many Requests", NOW) is None


def test_quota_gate_asks_model_repair_once_for_a_lane_whose_model_was_removed(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    module.REPAIR_ASKED.clear()
    assert module.gone_lane(GONE["detail"]) == "reasoning"
    assert module.gone_lane(CONVERSATION["detail"]) is None
    asked = []
    runner = lambda command, **kw: asked.append(command)
    assert module.ask_lane_repair("reasoning", NOW, runner) is True
    assert module.ask_lane_repair("reasoning", NOW + 60, runner) is False          # throttled
    assert module.ask_lane_repair("code", NOW + 60, runner) is True
    assert asked[0][1:3] == ["--assume-bad", "reasoning"]


def _follow_room(cid="daa18ab8xxxx", lane="strong"):
    return {"id": cid, "execution_status": "error", "tags": {"task": "t1"}, "agent": {"llm": {"model": "litellm_proxy/" + lane}}}


def _wire(module, event):
    real = _infra()
    module.infra_fault = types.SimpleNamespace(
        infra_fault=lambda cid: (True, "LLMRateLimitError"), recent_events=lambda cid: [event],
        lane_fault=real.lane_fault, lane_of_fault=real.lane_of_fault)
    module.req = lambda path, method="GET", body=None: {"items": [_follow_room()]}
    module.save = lambda data: None
    module.tell = lambda text, room="": None
    module.say = lambda text: None
    ran = []
    module._run_room = lambda cid: ran.append(cid) or {"ok": True}
    return ran


def _guard(head):
    return {"usable_lanes": ["strong"], "lanes": {"strong": {"served": head}}}


def test_a_room_on_a_spent_lane_waits_for_the_head_to_change_then_resumes(canvas_lane_follow):
    module, known = canvas_lane_follow, {}
    ran = _wire(module, QUOTA)
    module.resume_infra_error_rooms(_guard("openai/spent-model"), known)
    module.resume_infra_error_rooms(_guard("openai/spent-model"), known)
    assert ran == [], "the same exhausted head: a resume repeats the fault"
    module.resume_infra_error_rooms(_guard("nvidia_nim/other-model"), known)
    assert ran == ["daa18ab8xxxx"]


def test_next_tier_link_moves_a_room_off_a_ladder_lane_to_a_peer(monkeypatch):
    from rigcore import lanes
    monkeypatch.setattr(lanes._room, "conversation_model", lambda cid: "litellm_proxy/strong")
    monkeypatch.setattr(lanes._gateway, "litellm_tiers", lambda: [])
    assert lanes.next_tier_link("daa18ab8") == lanes.PEER_LANES[0]
