# -*- coding: utf-8 -*-
"""`async_pre_call_deployment_hook` (`litellm/strip_thinking.py`): turns a reasoning model family's chat
template into "no preamble" before the request goes out, rather than trying to strip a plain-text
reasoning lead-in from the answer afterwards.

Ported from the rig's `tests/test_strip_thinking_reasoning_family.py`:
`nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b`, head of `bulk` (a throughput lane, not a thinking one),
answered "Reply with exactly: OK" with "The user wants me to reply with exactly..." - a prose preamble
with no `<think>` tag and no marker `MARKUP`/`DEEPSEEK_MARKUP_RE` recognise, so nothing in
`async_post_call_success_hook` ever touched it. The fix asks the model not to think out loud in the
first place: `extra_body: {chat_template_kwargs: {thinking: false}}`, the vLLM/NIM family's own switch.

Follows this repository's own test style (`tests/guard-state-machine.py`): plain assertions, no
pytest, `python3 tests/strip-thinking-reasoning-family.py` runs it directly. `strip_thinking.py` is a
LiteLLM proxy callback file (`import litellm` at module scope, to subclass `CustomLogger`) - a bare stub
of the two symbols it actually needs is enough to import it anywhere, including a fresh clone with no
`litellm` package installed.
"""
import asyncio
import importlib.machinery
import importlib.util
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
STRIP_THINKING_PATH = os.path.join(HERE, "..", "litellm", "strip_thinking.py")

try:
    import litellm  # noqa: F401 - present on the gateway host, where the real package is installed
except ImportError:
    _fake_litellm = types.ModuleType("litellm")
    _fake_integrations = types.ModuleType("litellm.integrations")
    _fake_custom_logger = types.ModuleType("litellm.integrations.custom_logger")

    class _FakeCustomLogger:
        pass

    _fake_custom_logger.CustomLogger = _FakeCustomLogger
    _fake_litellm.integrations = _fake_integrations
    sys.modules["litellm"] = _fake_litellm
    sys.modules["litellm.integrations"] = _fake_integrations
    sys.modules["litellm.integrations.custom_logger"] = _fake_custom_logger


def load_strip_thinking():
    name = "strip_thinking_test"
    loader = importlib.machinery.SourceFileLoader(name, STRIP_THINKING_PATH)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


failed = []


def check(claim, ok, detail=""):
    if ok:
        print("  ok    %s" % claim)
    else:
        failed.append(claim)
        print("  FAIL  %s%s" % (claim, "  " + detail if detail else ""))


module = load_strip_thinking()
handler = module.StripThinking()

kwargs = {"model": "nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b",
          "messages": [{"role": "user", "content": "hi"}]}
out = asyncio.run(handler.async_pre_call_deployment_hook(kwargs, "acompletion"))
check("a reasoning-family deployment gets chat_template_kwargs.thinking = False",
      out.get("extra_body", {}).get("chat_template_kwargs", {}).get("thinking") is False, str(out))

kwargs = {"model": "mistral/codestral-latest", "messages": []}
out = asyncio.run(handler.async_pre_call_deployment_hook(kwargs, "acompletion"))
check("a non-reasoning family is left alone", "extra_body" not in out, str(out))

kwargs = {"model": "nvidia_nim/nvidia/nemotron-3-super-120b-a12b",
          "extra_body": {"some_other_param": 42}}
out = asyncio.run(handler.async_pre_call_deployment_hook(kwargs, "acompletion"))
check("an existing extra_body is merged, not overwritten",
      out["extra_body"].get("some_other_param") == 42
      and out["extra_body"].get("chat_template_kwargs", {}).get("thinking") is False, str(out))

kwargs = {"model": "NVIDIA_NIM/NVIDIA/NEMOTRON-3-ULTRA-550B-A55B"}
out = asyncio.run(handler.async_pre_call_deployment_hook(kwargs, "acompletion"))
check("the match is case-insensitive and matches anywhere in the deployment string",
      out.get("extra_body", {}).get("chat_template_kwargs", {}).get("thinking") is False, str(out))

out = asyncio.run(handler.async_pre_call_deployment_hook({}, "acompletion"))
check("a missing model key does not raise (fail-safe by construction)", out == {}, str(out))

data = {"model": "code", "max_tokens": 8, "reasoning_effort": "high"}
out = asyncio.run(handler.async_pre_call_hook(None, None, data, "acompletion"))
check("the existing max_tokens/reasoning_effort floor is unaffected by the new hook",
      out["max_tokens"] == module.MIN_OUT and out["reasoning_effort"] == "low", str(out))

print("")
if failed:
    print("%d check(s) failed" % len(failed))
    sys.exit(1)
print("all strip_thinking reasoning-family checks hold")
sys.exit(0)
