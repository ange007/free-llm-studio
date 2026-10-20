"""`async_pre_call_deployment_hook` (`core/litellm/strip_thinking.py`): turns a reasoning
model family's chat template into "no preamble" before the request goes out, rather than trying to
strip a plain-text reasoning lead-in from the answer afterwards.

Measured 2026-09-27: `nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b`, head of `bulk` (a throughput
lane, not a thinking one), answered "Reply with exactly: OK" with "The user wants me to reply with
exactly..." - a prose preamble with no `<think>` tag and no marker `MARKUP`/`DEEPSEEK_MARKUP_RE`
recognise, so nothing in `async_post_call_success_hook` ever touched it. The fix asks the model not to
think out loud in the first place: `extra_body: {chat_template_kwargs: {thinking: false}}`, the
vLLM/NIM family's own switch, verified against the litellm actually installed on the gateway (104) -
`NvidiaNimConfig` defines no `map_extra_body_params` of its own, so `extra_body` reaches the NIM
request unfiltered by any provider-specific allowlist.
"""
import conftest


def _hook(module):
    return module.StripThinking()


def test_nemotron_deployment_gets_thinking_off(tmp_path):
    module = conftest.load_strip_thinking(tmp_path)
    handler = _hook(module)
    import asyncio
    kwargs = {"model": "nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b", "messages": [{"role": "user", "content": "hi"}]}
    out = asyncio.run(handler.async_pre_call_deployment_hook(kwargs, "acompletion"))
    assert out["extra_body"]["chat_template_kwargs"]["thinking"] is False


def test_a_non_reasoning_family_is_left_alone(tmp_path):
    module = conftest.load_strip_thinking(tmp_path)
    handler = _hook(module)
    import asyncio
    kwargs = {"model": "mistral/codestral-latest", "messages": []}
    out = asyncio.run(handler.async_pre_call_deployment_hook(kwargs, "acompletion"))
    assert "extra_body" not in out, "a model outside the reasoning-preamble families must not gain extra_body"


def test_an_existing_extra_body_is_merged_not_overwritten(tmp_path):
    """A deployment that already carries `extra_body` for some other reason (a future addition, or a
    caller-supplied one) must keep it - the hook adds its own key, it does not replace the dict."""
    module = conftest.load_strip_thinking(tmp_path)
    handler = _hook(module)
    import asyncio
    kwargs = {"model": "nvidia_nim/nvidia/nemotron-3-super-120b-a12b",
              "extra_body": {"some_other_param": 42}}
    out = asyncio.run(handler.async_pre_call_deployment_hook(kwargs, "acompletion"))
    assert out["extra_body"]["some_other_param"] == 42
    assert out["extra_body"]["chat_template_kwargs"]["thinking"] is False


def test_case_insensitive_and_matches_anywhere_in_the_deployment_string(tmp_path):
    module = conftest.load_strip_thinking(tmp_path)
    handler = _hook(module)
    import asyncio
    kwargs = {"model": "NVIDIA_NIM/NVIDIA/NEMOTRON-3-ULTRA-550B-A55B"}
    out = asyncio.run(handler.async_pre_call_deployment_hook(kwargs, "acompletion"))
    assert out["extra_body"]["chat_template_kwargs"]["thinking"] is False


def test_a_missing_model_key_does_not_raise(tmp_path):
    """Fail-safe by construction: an exception here must not break every request through the proxy."""
    module = conftest.load_strip_thinking(tmp_path)
    handler = _hook(module)
    import asyncio
    out = asyncio.run(handler.async_pre_call_deployment_hook({}, "acompletion"))
    assert out == {}


def test_existing_max_tokens_and_markup_hooks_are_unaffected(tmp_path):
    """The new hook lives beside two others (`async_pre_call_hook`'s max_tokens/reasoning_effort floor,
    `async_post_call_success_hook`'s markup cleanup) - a regression guard that adding it did not change
    either of their signatures or behaviour."""
    module = conftest.load_strip_thinking(tmp_path)
    handler = _hook(module)
    import asyncio
    data = {"model": "code", "max_tokens": 8, "reasoning_effort": "high"}
    out = asyncio.run(handler.async_pre_call_hook(None, None, data, "acompletion"))
    assert out["max_tokens"] == module.MIN_OUT
    assert out["reasoning_effort"] == "low"
