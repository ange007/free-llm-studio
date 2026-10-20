# -*- coding: utf-8 -*-
"""Stop retrying a 429: against a shared allowance a retry cannot succeed and doubles the burn.

Measured over a day of failures:

    attempted_retries | failures
                   -1 |     277
                    0 |     526
                    1 |   5,374          <- 87% of all failures
                    2 |      28

With `retry_policy.RateLimitErrorRetries: 1`, every client request into a spent allowance becomes two
upstream refusals. That is also why `cooldown_time: 180` visibly fails to contain the burst -
`gemma-4-26b-a4b-it:free` took 563 refusals across 103 separate minutes in six hours, about 5.6 a minute,
where a working three-minute cooldown would cap it near 120.

A retry is worth it when the failure is transient and unrelated to the caller: a 500, a timeout, a
connection reset. It is worthless when the provider is telling us we are over our allowance - the second
attempt is refused by the same counter as the first. So `RateLimitErrorRetries` goes to 0 and the others
stay.

The planner writes this block, so the change goes there rather than into `config.yaml` - a hand edit would
be overwritten by the next re-plan and the lesson would be lost with it.
"""
import ast
import io

TOOL = "/usr/local/bin/model-plan"
text = io.open(TOOL, encoding="utf-8").read().replace("\r\n", "\n")

pairs = [
    ('"RateLimitErrorRetries": 1', '"RateLimitErrorRetries": 0'),
    ("'RateLimitErrorRetries': 1", "'RateLimitErrorRetries': 0"),
]
changed = 0
for old, new in pairs:
    if old in text:
        text = text.replace(old, new)
        changed += 1

if not changed:
    print("  the planner does not write RateLimitErrorRetries: 1 - check by hand")
else:
    # Say why, next to the number, because the next person to read it will assume a retry is free.
    anchor = '"retry_policy"'
    index = text.find(anchor)
    if index > 0 and "cannot succeed against the same counter" not in text:
        line_start = text.rfind("\n", 0, index) + 1
        indent = " " * (len(text[line_start:index]) - len(text[line_start:index].lstrip()))
        note = (indent + "# `RateLimitErrorRetries: 0`: a retry cannot succeed against the same counter\n"
                + indent + "# that refused the first attempt, and 87% of a measured day's failures were\n"
                + indent + "# this retry doubling a refusal (5,374 of 6,205 rows carried "
                "attempted_retries=1).\n")
        text = text[:line_start] + note + text[line_start:]
    ast.parse(text)
    io.open(TOOL + ".bak-retry", "w", encoding="utf-8").write(io.open(TOOL, encoding="utf-8").read())
    io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
    print("  a rate limit is no longer retried (%d place(s))" % changed)
