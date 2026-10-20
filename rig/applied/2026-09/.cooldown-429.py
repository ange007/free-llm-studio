# -*- coding: utf-8 -*-
"""One 429 should park a deployment, not cost four more attempts a minute.

The post-mortem of today, from the spend log:

    hour   calls  failed  prompt tokens
    10:00     59      58   2.82M
    11:00    328     326  14.56M      <- one hour
    12:00     71      70   2.81M
    14:00     26      26   1.33M
    15:00      3       3   0.00M
    total    489     483  ~21.5M tokens sent and thrown away

`openrouter/google/gemma-4-26b-a4b-it:free` was the **primary** deployment of the `reasoning` tier (478 of
those calls came through that alias), so every agent step tried it first. The gaps between failed attempts
say why it kept getting tried: 23 of them were 0.1-40.7 s apart. `cooldown_time: 45` with `allowed_fails: 4`
means four failures inside the window before a deployment is parked, and with two rooms running in parallel
the counter kept being reset by fresh attempts faster than it filled.

This version of the router supports a per-error policy (`allowed_fails_policy` with
`RateLimitErrorAllowedFails`), so a rate limit now parks the deployment on the **first** occurrence, and the
park lasts three minutes instead of forty-five seconds - a free pool that says "too many requests" does not
change its mind in a minute.

Expected effect on the same incident: at most one attempt per three minutes per deployment (~20/hour instead
of 328), and `model-refusals` denies it outright within ten minutes. Two or three wasted calls instead of
four hundred and eighty-nine.
"""
import io

PATH = "/etc/litellm/config.yaml"
text = io.open(PATH, encoding="utf-8").read()

OLD = """  cooldown_time: 45
  allowed_fails: 4"""

NEW = """  # A rate limit is not a blip: a free pool that refuses a request refuses the next one too. So it parks the
  # deployment at once (`RateLimitErrorAllowedFails: 1`) and for three minutes rather than forty-five
  # seconds. Measured 2026-09-07: with the old numbers one route took 489 calls and 21.5M prompt tokens in
  # five hours while failing 99% of them, because two rooms in parallel kept resetting the four-failure
  # counter faster than it filled.
  cooldown_time: 180
  allowed_fails: 4
  allowed_fails_policy:
    RateLimitErrorAllowedFails: 1
    ServiceUnavailableErrorAllowedFails: 2
    InternalServerErrorAllowedFails: 2
    TimeoutErrorAllowedFails: 2"""

if "allowed_fails_policy" in text:
    raise SystemExit("  already patched")
if OLD not in text:
    raise SystemExit("  [!!] the cooldown block is not what this patch expects")

io.open(PATH + ".bak-cooldown", "w", encoding="utf-8").write(text)
io.open(PATH, "w", encoding="utf-8", newline="\n").write(text.replace(OLD, NEW, 1))
print("  cooldown 45s -> 180s, and one 429 is enough to park a deployment")
