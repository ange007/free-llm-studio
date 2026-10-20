"""`strip_thinking.py`: a deployment that answered 400 "Function call is missing a thought_signature" gets the documented placeholder
on every unsigned tool call of the history; nothing else does (rig-model-2026-10-04-gemini-thought-signature-400).

Measured 2026-10-04 on LXC 104: LiteLLM 1.99.0 sends the placeholder only where `"gemini-3" in model`; `gemini/gemini-flash-lite-latest`
and `gemini/gemini-robotics-er-2-preview` answered 400 37 times in a day (room 461f2e75), and answered normally once the placeholder was
in the first tool call's `provider_specific_fields`. The rule here is evidence, not a name: no model name appears in the code.
"""
import asyncio
import json

import conftest


def _module(tmp_path):
    module = conftest.load_strip_thinking(tmp_path)
    module.SIGNATURE_FILE = str(tmp_path / "continuation-signatures.json")
    return module


def _call(call_id="call_1", **extra):
    return dict({"id": call_id, "type": "function", "function": {"name": "terminal", "arguments": "{}"}}, **extra)


def _history(*calls):
    return [{"role": "user", "content": "go"}, {"role": "assistant", "content": None, "tool_calls": list(calls)},
            {"role": "tool", "tool_call_id": calls[0]["id"], "content": "ok"}]


def _hook(module, model, messages):
    kwargs = {"model": model, "messages": messages}
    return asyncio.run(module.StripThinking().async_pre_call_deployment_hook(kwargs, "acompletion"))["messages"]


def _learn(module, model, error="litellm.BadRequestError: Function call is missing a thought_signature in functionCall parts.",
           messages=None):
    asyncio.run(module.StripThinking().async_log_failure_event(
        {"model": model, "exception": Exception(error), "messages": messages or []}, None, 0, 1))


def test_a_deployment_nobody_has_seen_fail_is_left_alone(tmp_path):
    module = _module(tmp_path)
    messages = _history(_call())
    assert _hook(module, "gemini/anything-at-all", messages) == messages


def test_the_400_is_the_evidence_and_the_next_request_is_signed(tmp_path):
    module = _module(tmp_path)
    _learn(module, "gemini/stub-thinker")
    out = _hook(module, "gemini/stub-thinker", _history(_call()))
    assert out[1]["tool_calls"][0]["provider_specific_fields"] == {"thought_signature": module.PLACEHOLDER_SIGNATURE}
    row = json.load(open(module.SIGNATURE_FILE))["models"]["stub-thinker"]
    assert row["count"] == 1 and "thought_signature" in row["error"]


def test_the_row_is_per_deployment_and_survives_a_new_process(tmp_path):
    module = _module(tmp_path)
    _learn(module, "gemini/stub-thinker")
    messages = _history(_call())
    assert _hook(module, "mistral/other", messages) == messages, "another deployment is not touched"
    again = _module(tmp_path)                                      # a restarted proxy reads the file
    assert _hook(again, "gemini/stub-thinker", messages)[1]["tool_calls"][0]["provider_specific_fields"]


def test_a_real_signature_is_never_replaced(tmp_path):
    module = _module(tmp_path)
    _learn(module, "x/m")
    for calls in ([_call(provider_specific_fields={"thought_signature": "REAL"})],
                  [dict(_call(), function={"name": "t", "arguments": "{}", "provider_specific_fields": {"thought_signature": "REAL"}})],
                  [_call("call_1__thought__REAL")]):
        messages = _history(*calls)
        assert _hook(module, "x/m", messages) == messages


def test_only_the_first_call_of_a_parallel_batch_is_signed(tmp_path):
    module = _module(tmp_path)
    _learn(module, "x/m")
    out = _hook(module, "x/m", _history(_call("a"), _call("b")))
    calls = out[1]["tool_calls"]
    assert calls[0]["provider_specific_fields"]["thought_signature"] == module.PLACEHOLDER_SIGNATURE
    assert "provider_specific_fields" not in calls[1]


def test_every_unsigned_turn_of_a_long_history_is_signed_and_the_input_is_not_mutated(tmp_path):
    module = _module(tmp_path)
    _learn(module, "x/m")
    messages = _history(_call("a")) + _history(_call("b"))[1:] + [{"role": "assistant", "content": "plain"}]
    snapshot = json.dumps(messages)
    out = _hook(module, "x/m", messages)
    assert [m["tool_calls"][0].get("provider_specific_fields") is not None for m in out if m.get("tool_calls")] == [True, True]
    assert out[-1] == {"role": "assistant", "content": "plain"}
    assert json.dumps(messages) == snapshot


def test_another_error_is_not_evidence(tmp_path):
    module = _module(tmp_path)
    _learn(module, "x/m", error="litellm.RateLimitError: quota exceeded")
    _learn(module, "x/m", error="400: tool_call_id is not found")
    assert not (tmp_path / "continuation-signatures.json").exists()


def test_a_placeholder_that_is_refused_too_marks_the_row_and_stops_the_signing(tmp_path):
    module = _module(tmp_path)
    _learn(module, "x/m")
    sent = _hook(module, "x/m", _history(_call()))
    _learn(module, "x/m", messages=sent)
    row = json.load(open(module.SIGNATURE_FILE))["models"]["m"]
    assert row["placeholder_rejected"] is True and row["count"] == 2
    messages = _history(_call())
    assert _hook(module, "x/m", messages) == messages, "a placeholder the deployment refuses is not sent again"


def test_the_failure_hook_and_the_request_hook_never_raise(tmp_path):
    module = _module(tmp_path)
    module.SIGNATURE_FILE = str(tmp_path / "no" / "such" / "dir" / "f.json")
    asyncio.run(module.StripThinking().async_log_failure_event({}, None, 0, 1))
    asyncio.run(module.StripThinking().async_log_failure_event({"model": "m", "exception": "missing a thought_signature"}, None, 0, 1))
    out = asyncio.run(module.StripThinking().async_pre_call_deployment_hook({"model": "m", "messages": "not a list"}, "acompletion"))
    assert out["messages"] == "not a list"


def test_the_failure_hook_waits_for_its_file_lock_off_the_event_loop(tmp_path, monkeypatch):
    import threading
    module = _module(tmp_path)
    seen = {}
    real = module.gs.update_json

    def spy(*args, **kwargs):
        seen["writer"] = threading.get_ident()
        return real(*args, **kwargs)

    monkeypatch.setattr(module.gs, "update_json", spy)

    async def run():
        seen["loop"] = threading.get_ident()
        await module.StripThinking().async_log_failure_event(
            {"model": "x/m", "exception": Exception("missing a thought_signature in functionCall parts"), "messages": []},
            None, 0, 1)

    asyncio.run(run())
    assert seen["writer"] != seen["loop"], "the lock wait and the fsync are in a worker thread, not the request loop"


def test_the_placeholder_is_the_one_google_documents(tmp_path):
    import base64
    module = _module(tmp_path)
    assert base64.b64decode(module.PLACEHOLDER_SIGNATURE) == b"skip_thought_signature_validator"
