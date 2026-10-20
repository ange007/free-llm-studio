# -*- coding: utf-8 -*-
"""Take the free Gemma route out of the agent tiers: it refuses our requests, one step at a time.

Measured in the hour after the subscription lane stepped off (monthly purse at 92%, above the owner's 85%
ceiling): alias `reasoning` fell through to `openrouter/google/gemma-4-26b-a4b-it:free` (route `gemma-or`)
and got **18 failures out of 19 calls**, each one carrying ~50k of context - `LLMRateLimitError`, which is
what ended two rooms. The same hour, `nemotron-3-nano` served 39 calls from the same tier without a failure.

A route that refuses nineteen requests out of twenty is not a fallback, it is a delay with a cost. It stays
allowed for `fast` and `bulk`, where the requests are small and a 429 costs nothing anyone waits for.
"""
import io

POLICY = "/etc/litellm/providers.yaml"
text = io.open(POLICY, encoding="utf-8").read()

ENTRY = """  gemma-or:
    # Measured 2026-09-07: 18 of 19 calls failed with 429 while carrying ~50k of context. The route is a
    # 26B free model with max_tokens 4096 behind OpenRouter's shared free pool - it cannot serve an agent
    # step, and every attempt costs one. Left in `fast` and `bulk`, where a request is small.
    reason: 18 of 19 calls refused with 429 at agent context size (2026-09-07)
    tiers: [code, review, reasoning, plan, plan-paid]
"""

if "  gemma-or:" in text:
    raise SystemExit("  gemma-or already has a deny entry - nothing to do")
if "\ndeny:\n" not in text:
    raise SystemExit("  [!!] no deny block in the policy")

io.open(POLICY + ".bak-denygemma", "w", encoding="utf-8").write(text)
io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text.replace("\ndeny:\n", "\ndeny:\n" + ENTRY, 1))
print("  gemma-or denied for the agent tiers")
