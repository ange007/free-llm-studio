"""A Mistral deployment gets `prompt_cache_key` = the room id, so Mistral routes a room's calls to the replica
that holds its prefix.

Measured 2026-10-03: Mistral's share of prompt tokens served from cache was 31% over 3 days (28.6M prompt
tokens, a fixed 3 712-token hit = the shared system prompt, the rest random). A 10 000-token, six-call
growing-prefix test on the `fast-fb4` lane gave 0-20% without the key and 99% with it. LiteLLM drops the key
as a top-level parameter for Mistral, so it must travel in `extra_body`.
"""
import asyncio

import conftest

ROOM = "6f0a390a-5dea-4cd7-822e-541b69ef7b4e"


def _run(module, kwargs):
    return asyncio.run(module.StripThinking().async_pre_call_deployment_hook(kwargs, "acompletion"))


def test_mistral_deployment_gets_the_room_id_as_cache_key(tmp_path):
    module = conftest.load_strip_thinking(tmp_path)
    kwargs = {"model": "mistral/ministral-14b-latest",
              "metadata": {"spend_logs_metadata": {"caller": "room", "room": ROOM}}}
    assert _run(module, kwargs)["extra_body"]["prompt_cache_key"] == ROOM


def test_the_session_id_is_the_fallback(tmp_path):
    module = conftest.load_strip_thinking(tmp_path)
    assert _run(module, {"model": "mistral/codestral-2508", "litellm_session_id": ROOM})["extra_body"][
        "prompt_cache_key"] == ROOM
    out = _run(module, {"model": "mistral/codestral-2508", "litellm_metadata": {"session_id": ROOM}})
    assert out["extra_body"]["prompt_cache_key"] == ROOM


def test_other_providers_are_left_alone(tmp_path):
    module = conftest.load_strip_thinking(tmp_path)
    for model in ("openrouter/inclusionai/ling-3.0-flash-sante:free", "gemini/gemini-3.5-flash-lite",
                  "groq/openai/gpt-oss-120b"):
        out = _run(module, {"model": model, "litellm_session_id": ROOM})
        assert "extra_body" not in out, model


def test_a_request_without_a_room_gets_no_key(tmp_path):
    module = conftest.load_strip_thinking(tmp_path)
    assert "extra_body" not in _run(module, {"model": "mistral/ministral-14b-latest"})
    assert "extra_body" not in _run(module, {"model": "mistral/ministral-14b-latest", "litellm_session_id": "x y"})


def test_a_callers_own_key_and_extra_body_survive(tmp_path):
    module = conftest.load_strip_thinking(tmp_path)
    own = _run(module, {"model": "mistral/ministral-14b-latest", "litellm_session_id": ROOM,
                        "extra_body": {"prompt_cache_key": "mine-12345"}})
    assert own["extra_body"]["prompt_cache_key"] == "mine-12345"
    merged = _run(module, {"model": "mistral/ministral-14b-latest", "litellm_session_id": ROOM,
                           "extra_body": {"other": 1}})
    assert merged["extra_body"] == {"other": 1, "prompt_cache_key": ROOM}
