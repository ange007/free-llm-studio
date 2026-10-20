# -*- coding: utf-8 -*-
"""Pin the agent tiers to the one model that answers, because the planner is out of good options.

After nemotron-nano was denied for agent work (it answers 200 with non-text tokens), the planner filled
`reasoning`, `code` and `review` with `nvidia_nim/google/gemma-4-31b-it`, and that route does not answer at
our size at all - measured just now, one request each, 25k tokens with tools offered:

    plan        1.1s  tool call        <- openrouter/minimax/minimax-m3:free
    reasoning  70.1s  timed out
    code       70.1s  timed out

`plan` is the same lane the canvas profiles were moved to this afternoon, and it is the only one that
answers. So the three agent tiers are pinned to that model until 2026-09-11, when the subscription purse
resets and the tiers get their proper heads back. `until` is a ceiling, not a plan: `model-repair` lifts a
pin as soon as what it replaced answers again.
"""
import io

POLICY = "/etc/litellm/providers.yaml"
MODEL = "minimax/minimax-m3:free"
UNTIL = "2026-09-11"
TIERS = ("reasoning", "code", "review")

text = io.open(POLICY, encoding="utf-8").read()
if "pin_head:" not in text:
    raise SystemExit("  [!!] the policy has no pin_head block")

block = ""
for tier in TIERS:
    block += ("\n  # Pinned by hand on 2026-09-07: with nemotron-nano denied for agent work the planner\n"
              "  # chose nvidia_nim/google/gemma-4-31b-it here, and that route timed out at 70 s on a\n"
              "  # 25k-token request with tools, twice. minimax-m3 answered the same request in 1.1 s with a\n"
              "  # tool call. `until` is the ceiling: the pin goes as soon as something better answers.\n"
              "  %s:\n    model: %s\n    until: '%s'\n" % (tier, MODEL, UNTIL))

# An existing entry for one of these tiers is replaced rather than duplicated - two entries for one alias
# make the winner depend on the parser.
lines = text.splitlines(True)
head = next(i for i, line in enumerate(lines) if line.startswith("pin_head:"))
end = head + 1
while end < len(lines) and (lines[end].startswith("  ") or not lines[end].strip()):
    end += 1
inside, skip = [], False
for line in lines[head + 1:end]:
    if skip:
        if line.startswith("    ") or not line.strip():
            continue
        skip = False
    if line.startswith("  ") and any(line.strip().startswith("%s:" % t) for t in TIERS):
        skip = True
        continue
    inside.append(line)

io.open(POLICY + ".bak-pinagents", "w", encoding="utf-8").write(text)
io.open(POLICY, "w", encoding="utf-8", newline="\n").write(
    "".join(lines[:head + 1]) + block + "".join(inside) + "".join(lines[end:]))
print("  pinned %s -> %s until %s" % (", ".join(TIERS), MODEL, UNTIL))
