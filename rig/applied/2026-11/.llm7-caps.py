# -*- coding: utf-8 -*-
"""Give LLM7 the limits its own documentation states, so our router paces itself instead of collecting 429s.

Measured at agent size (30k tokens, three tries, plus a tool-call check), all three of its reachable models:

    codestral-latest             2/3 passed, 2/2 exact, tool call -> HTTP 429 "Retry after 1 second"
    minimax-m2.7                 0/3, every attempt 429
    mistral-Nemo-Instruct-2407   2/3 passed, 0/2 exact, tool call -> HTTP 400 "does not support tools"

So the provider works and our bursts do not: docs.llm7.io/limits states 40 requests a minute and 1,000,000
tokens per 24 hours on a free token, and it enforces the minute with a per-second limiter. A route with no
declared rate gets whatever the router feels like sending, which against LLM7 is a stream of refusals that
look like a broken provider.

Written here rather than measured because these are the provider's own published numbers:

    provider_rpm.llm7        40      the documented rate
    provider_token_cap.llm7  1000000 the documented daily token allowance
    capacity.llm7            1200    our own ceiling on requests a day: 40/min is not 57,600/day in
                                     practice - the token cap runs out first, and 1200 requests of ~800
                                     tokens is what a million tokens actually buys

`mistral-Nemo-Instruct-2407` also gets a deny scoped to this provider: it answers at size but refuses tools
and got 0 of 2 answers exact, which is not a route for anything we run.
"""
import io

import yaml

POLICY = "/etc/litellm/providers.yaml"
data = yaml.safe_load(io.open(POLICY, encoding="utf-8").read()) or {}

before = yaml.safe_dump(data, allow_unicode=True, sort_keys=False)

data.setdefault("provider_rpm", {})["llm7"] = 40
data.setdefault("provider_token_cap", {})["llm7"] = 1000000
data.setdefault("capacity", {})["llm7"] = 1200

deny = data.setdefault("deny", {})
key = "mistral-Nemo-Instruct-2407"
if key not in deny:
    deny[key] = {
        "reason": ("answers at 30k but refuses tools (HTTP 400 'does not support tools') and got 0 of 2 "
                   "answers exact - measured 2026-09-08"),
        "providers": ["llm7"],
    }

text = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=100)
yaml.safe_load(text)                                              # never write what cannot be read back
io.open(POLICY + ".bak-llm7", "w", encoding="utf-8").write(before)
io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text)

print("  llm7: rpm 40, token cap 1,000,000/day, our ceiling 1200 requests/day")
print("  denied on llm7: %s" % key)
