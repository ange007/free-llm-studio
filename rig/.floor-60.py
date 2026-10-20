# -*- coding: utf-8 -*-
"""Lower the agent tiers' quality floor to 60 while the subscription is off, and say when it goes back.

The pins did not take, and the reason is the floor itself: `min_quality: 70` makes minimax-m3 (agentic 63.5)
ineligible for `code`, `review` and `reasoning`, so the planner ignored the pin and chose from what clears
70 - which today means `nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b` (84-95 s per answer, 2 of 3 tool calls)
after the faster candidates were denied for answering with non-text tokens.

Measured, one request each at 25k tokens with tools offered:

    plan (minimax-m3:free)      1.1s   tool call
    reasoning (gemma-4-31b)    70.1s   timed out
    code (gemma-4-31b)         70.1s   timed out

The floor was written when the subscription was available and glm-5.2/5.3 were free through it - the comment
in the policy says exactly that. With the purse over its ceiling until 2026-09-11, keeping 70 does not buy
quality; it buys timeouts, and the rooms run on `plan` anyway because the profiles were moved there this
afternoon.

So: 60 until the purse resets, with the number to restore written next to it. `rig-model-02` carries the
same condition for the profiles, and both are re-measured rather than restored by the calendar.
"""
import io

POLICY = "/etc/litellm/providers.yaml"
text = io.open(POLICY, encoding="utf-8").read()

NOTE = ("    # Lowered from 70 to 60 on 2026-09-07 and to be restored when the opencode purse resets\n"
        "    # (2026-09-11): at 70 the only eligible heads were a model that answers with non-text tokens\n"
        "    # (denied) and one that times out at our request size, while minimax-m3 (63.5) answers in\n"
        "    # 1.1 s with a tool call. Restore 70 and re-measure with rig/.lanebench.py - not by the date.\n"
        "    min_quality: 60\n")

count = 0
lines, out = text.splitlines(True), []
tier = ""
for line in lines:
    match = line.rstrip("\n")
    if match.startswith("  ") and match.endswith(":") and not match.startswith("    "):
        tier = match.strip().rstrip(":")
    if tier in ("code", "review", "reasoning") and match.strip() == "min_quality: 70":
        out.append(NOTE)
        count += 1
        continue
    out.append(line)

if not count:
    raise SystemExit("  [!!] no `min_quality: 70` found under the agent tiers")

io.open(POLICY + ".bak-floor", "w", encoding="utf-8").write(text)
io.open(POLICY, "w", encoding="utf-8", newline="\n").write("".join(out))
print("  floor 70 -> 60 for %d agent tiers, with the restore condition written in" % count)
