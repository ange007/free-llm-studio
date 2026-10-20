# -*- coding: utf-8 -*-
"""One 429 should not end a room's work.

`retry_policy.RateLimitErrorRetries` was 0, so a rate-limited call was passed straight to the agent as
`LLMRateLimitError`. Measured today: that killed `kontrl-tariff-34` twice (90 steps in, 4.1M tokens of
context already paid for) and `pie-js` once. Meanwhile the agent tiers have exactly **one** fallback each -
`code -> code-fb1` and `reasoning -> reasoning-fb1`, both `poolside/laguna-s-2.1:free`, i.e. the same model -
because the tiers' quality floor of 70 was set when the subscription lane was available and glm-5.2/5.3 were
free through it. With the purse at 92% the subscription is off until 2026-09-11, and the eligible pool for
those tiers is two models.

Retrying once is the cheap half of the fix: LiteLLM re-picks a deployment from the group, and a 429 that was
a burst rather than a wall costs a retry instead of a run. The other half is a policy decision - lower the
floor for the agent tiers while the subscription is off, or run one room at a time - and that is the owner's,
so it is written into the log rather than applied here.
"""
import io

PATH = "/etc/litellm/config.yaml"
text = io.open(PATH, encoding="utf-8").read()

OLD = "    RateLimitErrorRetries: 0"
NEW = ("    # A 429 is retried once: the router then re-picks inside the group, and a burst costs a retry\n"
       "    # rather than the whole run. Measured 2026-09-07: with 0, two rooms died with LLMRateLimitError\n"
       "    # after 90 and 300 steps.\n"
       "    RateLimitErrorRetries: 1")

if "RateLimitErrorRetries: 1" in text:
    raise SystemExit("  already 1")
if OLD not in text:
    raise SystemExit("  [!!] the retry policy is not where this patch expects it")

io.open(PATH + ".bak-retry429", "w", encoding="utf-8").write(text)
io.open(PATH, "w", encoding="utf-8", newline="\n").write(text.replace(OLD, NEW, 1))
print("  RateLimitErrorRetries: 0 -> 1")
