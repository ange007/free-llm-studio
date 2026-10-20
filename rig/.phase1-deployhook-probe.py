"""Probe: does `async_pre_call_deployment_hook` actually fire in the installed litellm?

Phase 1 of the native-canvas-capabilities migration asks a factual question that the
comment in `/etc/litellm/strip_thinking.py` answers one way ("not called - measured on
1.79 and again on 1.98") and the 1.99.0 source answers the other way
(`litellm/utils.py:1681` calls the dispatcher, and the dispatcher at
`litellm/utils.py:1226` invokes `callback.async_pre_call_deployment_hook` on every
registered `CustomLogger`, with no "is it overridden" guard).

This settles it by execution rather than by reading: it registers a probe callback that
overrides both hooks, then drives one `litellm.acompletion` through the same code path
the proxy uses.

It does NOT touch the running proxy: no config change, no restart, no request through
port 4000. `api_base` points at the discard port on loopback, so the call fails at
connect time - after the pre-call hooks have already run, which is exactly the moment
under test. Nothing leaves the host.
"""
import asyncio
import sys

import litellm
from litellm.integrations.custom_logger import CustomLogger

FIRED = []


class Probe(CustomLogger):
    async def async_pre_call_deployment_hook(self, kwargs, call_type):
        FIRED.append(("async_pre_call_deployment_hook", str(call_type), kwargs.get("model")))
        print("PROBE FIRED: async_pre_call_deployment_hook  call_type=%s  model=%s  max_tokens=%s"
              % (call_type, kwargs.get("model"), kwargs.get("max_tokens")))
        # Prove it can actually MODIFY the request, which is the only reason to want it.
        out = dict(kwargs)
        out["max_tokens"] = 4242
        return out

    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        FIRED.append(("async_pre_call_hook", str(call_type), (data or {}).get("model")))
        print("PROBE FIRED: async_pre_call_hook  call_type=%s" % call_type)
        return data


async def main():
    probe = Probe()
    litellm.callbacks = [probe]
    print("litellm.callbacks = %r" % (litellm.callbacks,))
    try:
        from importlib.metadata import version
        print("litellm version under test: %s" % version("litellm"))
    except Exception as exc:                                  # noqa: BLE001
        print("could not read version: %r" % exc)

    try:
        await litellm.acompletion(
            model="openai/gpt-4o-mini",
            api_key="sk-probe-not-a-real-key",
            api_base="http://127.0.0.1:9/v1",                 # discard port: nothing leaves the host
            messages=[{"role": "user", "content": "probe"}],
            max_tokens=7,
            num_retries=0,
            timeout=5,
        )
        print("unexpected: the call succeeded")
    except Exception as exc:                                  # noqa: BLE001
        print("expected transport failure after the hooks ran: %s: %s"
              % (type(exc).__name__, str(exc)[:160].replace("\n", " ")))

    print()
    print("=== RESULT ===")
    for entry in FIRED:
        print("fired: %s" % (entry,))
    names = {name for name, _ct, _m in FIRED}
    print("async_pre_call_deployment_hook fired : %s"
          % ("YES" if "async_pre_call_deployment_hook" in names else "NO"))
    print("async_pre_call_hook fired            : %s"
          % ("YES" if "async_pre_call_hook" in names else "NO"))
    return 0 if "async_pre_call_deployment_hook" in names else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
