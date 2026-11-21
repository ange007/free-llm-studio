# -*- coding: utf-8 -*-
"""LLM7's request cap was 200 tokens in the policy and 30,000 in reality. That is why it was never routed.

`over_request_cap` is the first hard gate in `eligible()`: it compares a tier's step size against
`provider_request_cap[provider]` and refuses before quality, tools or capacity are even looked at. LLM7's
entry said **200**, so every tier - including `bulk` with a floor of 35 - rejected all three of its models
with "the provider's tier does not accept requests of this size", and nothing in the planner's output ever
mentioned the provider again.

Measured, paced two seconds apart to stay under its per-second limiter:

    200      200 in 0.5s  'ready'
    1k       200 in 0.4s  'ready'
    4k       200 in 1.2s  'ready'
    8k       200 in 0.7s  'ready'
    16k      200 in 0.8s  'ready'
    30k      200 in 2.5s  'ready'
    60k      HTTP 400 Context window exceeded for this model

So 30,000 is the honest cap for this basket - the limit is `codestral-latest`'s own 32k window, and the
larger `minimax-m2.7` (180k) is behind the same provider ceiling for now because a per-model cap would be a
claim we have not measured.

Where the 200 came from is worth knowing: it is what an early probe recorded when LLM7 answered 402 on a
spent allowance at size, and nothing re-measured it. A cap that says "this provider accepts nothing" needs
re-measuring, not trusting - a wrong cap is invisible, because the provider simply never appears again.
"""
import io

import yaml

POLICY = "/etc/litellm/providers.yaml"
data = yaml.safe_load(io.open(POLICY, encoding="utf-8").read()) or {}
before = yaml.safe_dump(data, allow_unicode=True, sort_keys=False)

caps = data.setdefault("provider_request_cap", {})
was = caps.get("llm7")
caps["llm7"] = 30000

text = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=100)
yaml.safe_load(text)
io.open(POLICY + ".bak-llm7cap", "w", encoding="utf-8").write(before)
io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text)
print("  provider_request_cap.llm7: %s -> 30000 (measured, 60k refused as context window exceeded)" % was)
