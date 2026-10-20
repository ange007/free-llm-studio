"""`strip_thinking.py` repairs an empty assistant turn before Mistral sees it
(rig-model-2026-10-03-gateway-chains-overrun-and-strong-repeats-the-room-model, item 4).

Room d5b300de (pf-03) died after 29 calls on Mistral 400 "Assistant message must have either content or
tool_calls, but not none." Measured against api.mistral.ai from LXC 104 on 2026-10-03 with a user, assistant,
user history: content "" -> 400, content null -> 400, content "" with tool_calls [] -> 400, content " " -> 200,
content "." -> 200, dropping the message -> 200. Other providers accept the empty turn, so only Mistral rows
are touched."""
import asyncio

import conftest

MISTRAL = "mistral/ministral-14b-latest"


def _hook(tmp_path):
    return conftest.load_strip_thinking(tmp_path).StripThinking()


def _run(handler, model, messages):
    kwargs = {"model": model, "messages": messages}
    return asyncio.run(handler.async_pre_call_deployment_hook(kwargs, "acompletion"))


U = {"role": "user", "content": "go on"}


def test_an_empty_assistant_turn_gets_a_space_for_mistral(tmp_path):
    for empty in ("", None, [], ):
        out = _run(_hook(tmp_path), MISTRAL, [U, {"role": "assistant", "content": empty}, U])
        assert out["messages"][1]["content"] == " ", empty
        assert out["messages"][0] == U and out["messages"][2] == U


def test_an_empty_tool_calls_list_is_dropped_and_the_turn_filled(tmp_path):
    out = _run(_hook(tmp_path), MISTRAL, [U, {"role": "assistant", "content": "", "tool_calls": []}, U])
    turn = out["messages"][1]
    assert turn["content"] == " " and "tool_calls" not in turn


def test_a_turn_with_text_or_with_a_tool_call_is_left_exactly_alone(tmp_path):
    call = {"id": "abcdefghi", "type": "function", "function": {"name": "t", "arguments": "{}"}}
    messages = [U, {"role": "assistant", "content": "done"}, U,
                {"role": "assistant", "content": None, "tool_calls": [call]},
                {"role": "tool", "tool_call_id": "abcdefghi", "content": ""}]
    out = _run(_hook(tmp_path), MISTRAL, [dict(m) for m in messages])
    assert out["messages"] == messages


def test_text_with_an_empty_tool_calls_list_only_loses_the_list(tmp_path):
    out = _run(_hook(tmp_path), MISTRAL, [U, {"role": "assistant", "content": "hello", "tool_calls": []}, U])
    assert out["messages"][1] == {"role": "assistant", "content": "hello"}


def test_other_providers_keep_their_history_untouched(tmp_path):
    messages = [U, {"role": "assistant", "content": ""}, U]
    for model in ("nvidia_nim/moonshotai/kimi-k3", "openrouter/openrouter/free", "gemini/gemini-3.5-flash-lite"):
        out = _run(_hook(tmp_path), model, [dict(m) for m in messages])
        assert out["messages"] == messages, model


def test_a_request_with_no_messages_is_not_a_reason_to_fail(tmp_path):
    handler = _hook(tmp_path)
    for kwargs in ({"model": MISTRAL}, {"model": MISTRAL, "messages": None}, {"model": MISTRAL, "messages": "x"}):
        assert asyncio.run(handler.async_pre_call_deployment_hook(dict(kwargs), "acompletion"))["model"] == MISTRAL
