"""rig-host-2026-09-28-a-gateway-restart-kills-the-rooms-it-was-serving.

Measured 2026-09-28: room 40b95573 (vicus-web-50) ended `error` at 18:35:26 UTC on a
`ConversationErrorEvent LLMServiceUnavailableError` - "Litellm_proxyException - Connection error"; room
0f9df87c (poster-gen-01) ended `error` at 17:18:03 UTC on `LLMServiceUnavailableError` (a Gemini 503,
"high demand") after 3.7 h/859 events. Both then held their whole project in `rig-autodispatch` until a
person resumed them by hand via `/api/dash/room` `action: run` - nothing on the canvas side ever noticed
an infra-caused `error` room and resumed it on its own; `resume_held_rooms()` only ever runs when a
systemic lane pause file existed and was just lifted, which never happened for these two.

`resume_infra_error_rooms()` (new) auto-resumes an `error` room whose last event is infra-classified
(shared `infra_fault` module, not copied - see rig-autodispatch's own use of it), gated on the guard
saying a lane actually answers, capped at `INFRA_RESUME_LIMIT` resumes per room per
`INFRA_RESUME_WINDOW`, through the same `/api/dash/room` path a person's panel click takes.
"""
import types

import conftest

PRE_FIX_SHA = "b606103111ee28af85a1ee94620a8494a7ec9c32"


def _guard(usable=("code",), unfit=False, paused_until=0):
    return {"usable_lanes": list(usable), "recommended_unfit": unfit, "paused_until": paused_until}


def _room(cid, status="error", task="t1"):
    return {"id": cid, "execution_status": status, "tags": {"task": task}}


def _wire_req(module, rooms):
    module.req = lambda path, method="GET", body=None: {"items": rooms}


def _wire_infra_fault(module, verdicts):
    """`verdicts`: {cid: (is_fault, code)}. Any cid not present answers (False, "")."""
    module.infra_fault = types.SimpleNamespace(
        infra_fault=lambda cid: verdicts.get(cid, (False, "")))


def test_resumes_a_room_whose_last_error_is_infra_classified(canvas_lane_follow):
    module = canvas_lane_follow
    _wire_req(module, [_room("40b95573xxxx", task="vicus-web-50")])
    _wire_infra_fault(module, {"40b95573xxxx": (True, "LLMServiceUnavailableError")})
    run_calls = []
    module._run_room = lambda cid: run_calls.append(cid) or {"ok": True}
    module.tell = lambda text, room="": None

    started = module.resume_infra_error_rooms(_guard(), {})

    assert run_calls == ["40b95573xxxx"]
    assert started == [("40b95573", "vicus-web-50", "LLMServiceUnavailableError")]


def test_does_not_resume_a_project_caused_error(canvas_lane_follow):
    module = canvas_lane_follow
    _wire_req(module, [_room("proj0001xxxx", task="pie-js-13")])
    _wire_infra_fault(module, {"proj0001xxxx": (False, "MaxIterationsReached")})
    run_calls = []
    module._run_room = lambda cid: run_calls.append(cid) or {"ok": True}
    module.tell = lambda text, room="": None

    started = module.resume_infra_error_rooms(_guard(), {})

    assert run_calls == []
    assert started == []


def test_gated_on_no_usable_lane(canvas_lane_follow):
    module = canvas_lane_follow
    called = []
    module.req = lambda path, method="GET", body=None: called.append(path) or {"items": []}
    _wire_infra_fault(module, {})
    module.tell = lambda text, room="": None

    started = module.resume_infra_error_rooms(_guard(usable=()), {})

    assert started == []
    assert called == [], "must not even list rooms when the guard says no lane is usable"


def test_gated_on_active_pause(canvas_lane_follow):
    module = canvas_lane_follow
    called = []
    module.req = lambda path, method="GET", body=None: called.append(path) or {"items": []}
    _wire_infra_fault(module, {})
    module.tell = lambda text, room="": None
    import time
    started = module.resume_infra_error_rooms(_guard(paused_until=int(time.time()) + 3600), {})

    assert started == []
    assert called == []


def test_caps_at_infra_resume_limit_per_24h(canvas_lane_follow):
    module = canvas_lane_follow
    cid = "poster01xxxx"
    _wire_req(module, [_room(cid, task="poster-gen-01")])
    _wire_infra_fault(module, {cid: (True, "LLMServiceUnavailableError")})
    run_calls = []
    module._run_room = lambda c: run_calls.append(c) or {"ok": True}
    module.tell = lambda text, room="": None
    import time
    now = time.time()
    known = {"infra_resumes": {cid: [now - 100, now - 200, now - 300]}}   # already 3 in the last 24h

    started = module.resume_infra_error_rooms(_guard(), known)

    assert run_calls == []
    assert started == []


def test_pre_fix_canvas_lane_follow_has_no_infra_auto_resume(tmp_path):
    """Proof (fail-before): the pre-fix file at PRE_FIX_SHA has no per-room infra-fault auto-resume at
    all - `resume_held_rooms()` only ever fires from the "a systemic pause just lifted" branch, which
    never happened for either of the two measured rooms; they were only ever resumed by hand."""
    old_src = conftest.git_show("%s:devtools-stacks/host-scripts/canvas-lane-follow" % PRE_FIX_SHA)
    path = tmp_path / "canvas-lane-follow-prefix"
    path.write_text(old_src, encoding="utf-8")
    module = conftest._load_module_from_path(str(path), "canvas_lane_follow_prefix", {})

    assert not hasattr(module, "resume_infra_error_rooms"), (
        "the pre-fix file should have no infra-fault auto-resume function at all - if this fails, the "
        "SHA no longer names the pre-fix commit")
