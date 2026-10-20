# -*- coding: utf-8 -*-
"""The config told the router to tolerate a hundred rate limits per deployment. That is the whole bug.

Post-mortem of today, from the spend log:

    hour   calls  failed  prompt tokens
    10:00     59      58   2.82M
    11:00    328     326  14.56M      <- one hour
    12:00     71      70   2.81M
    14:00     26      26   1.33M
    15:00      3       3   0.00M
    total    489     483  ~21.5M tokens sent and thrown away

`openrouter/google/gemma-4-26b-a4b-it:free` was the primary deployment of `reasoning` (478 of those calls came
through that alias), and it refused 99% of them. The reason it kept being asked is one line, hand-written and
uncommented:

    allowed_fails_policy:
      RateLimitErrorAllowedFails: 100

A hundred rate-limit failures per deployment before the router parks it, with a park of forty-five seconds
after that. The measured gaps between failures agree: 23 attempts were 0.1-40.7 s apart.

A 429 is not a blip - a free pool that refuses a request refuses the next one too. So: one is enough to park
the deployment, and the park is three minutes. The other error types keep their tolerance, because a single
500 or timeout really can be a blip.

Expected on the same incident: at most ~20 attempts an hour instead of 328, and `model-refusals` denying the
route within ten minutes of the first burst.
"""
import io

PATH = "/etc/litellm/config.yaml"
text = io.open(PATH, encoding="utf-8").read()

OLD = """  cooldown_time: 45
  allowed_fails: 4"""
NEW = """  # Measured 2026-09-07: one route took 489 calls and 21.5M prompt tokens in five hours while failing 99% of
  # them, because a rate limit was allowed a hundred times per deployment (see below) and the park that
  # followed lasted forty-five seconds. A refusing free pool does not change its mind in a minute.
  cooldown_time: 180
  allowed_fails: 4"""

OLD_POLICY = "    RateLimitErrorAllowedFails: 100"
NEW_POLICY = ("    # One is enough: the next request to a pool that just said \"too many\" is not going to be\n"
              "    # the lucky one. This is the line that cost 21.5M tokens on 2026-09-07 while set to 100.\n"
              "    RateLimitErrorAllowedFails: 1")

if "cost 21.5M tokens" in text:
    raise SystemExit("  already patched")
for old, what in ((OLD, "the cooldown block"), (OLD_POLICY, "the rate-limit tolerance")):
    if old not in text:
        raise SystemExit("  [!!] %s is not what this patch expects" % what)

io.open(PATH + ".bak-cooldown", "w", encoding="utf-8").write(text)
text = text.replace(OLD, NEW, 1).replace(OLD_POLICY, NEW_POLICY, 1)
io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("  cooldown 45s -> 180s; RateLimitErrorAllowedFails 100 -> 1")
