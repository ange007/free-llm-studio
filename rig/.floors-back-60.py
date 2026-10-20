# -*- coding: utf-8 -*-
"""Put the four agent floors back to 60, where the measurement says they belong.

The forced pass dropped them to 55 for the wrong reason - it read a 429 as "nothing above the floor answers".
That is fixed in the guard now; this repairs what it did. 60 is not arbitrary: minimax-m3, the only free head
measured to carry an agent loop here, scores 61, and 55 would let models below it lead the tiers tomorrow.

The guard's state is told that 60 is the origin for all four, so its once-a-day attempt to raise a floor stops
there instead of climbing back to 70 and putting a code-completion model at the head of the agents again.
"""
import io
import json
import re

POLICY = "/etc/litellm/providers.yaml"
GUARD = "/etc/litellm/guard.json"
LANES = ("plan", "code", "review", "reasoning")
NOTE = ("    # 60: minimax-m3 (61) is the only free head measured to carry an agent loop here, and below 60\n"
        "    # the pool starts with models that answer a probe and give up on a task. Raise this only with a\n"
        "    # measurement of a room that finishes - see rig-model-03.\n")

text = io.open(POLICY, encoding="utf-8").read()
lines, out, tier, fixed = text.splitlines(True), [], "", []
for line in lines:
    bare = line.rstrip("\n")
    if bare.startswith("  ") and not bare.startswith("    ") and bare.endswith(":"):
        tier = bare.strip().rstrip(":")
    if tier in LANES and re.match(r"^    min_quality:\s*\d+", bare):
        had = int(bare.split(":")[1].strip())
        if had != 60:
            out.append(NOTE)
            out.append("    min_quality: 60\n")
            fixed.append((tier, had))
            continue
    # drop the notes an earlier pass left, so they do not stack up
    if tier in LANES and bare.strip().startswith("# 60") or (tier in LANES and bare.strip().startswith(
            "# the pool starts")) or (tier in LANES and bare.strip().startswith("# measurement of a room")):
        continue
    out.append(line)

if fixed:
    io.open(POLICY + ".bak-floors60", "w", encoding="utf-8").write(text)
    io.open(POLICY, "w", encoding="utf-8", newline="\n").write("".join(out))
print("  floors restored: %s" % (", ".join("%s %d->60" % row for row in fixed) or "none needed"))

import yaml                                                        # noqa: E402 - after the edit on purpose
data = yaml.safe_load(io.open(POLICY, encoding="utf-8").read())
print("  the policy parses; floors now %s"
      % {lane: (data.get("tiers") or {}).get(lane, {}).get("min_quality") for lane in LANES})

try:
    state = json.load(io.open(GUARD, encoding="utf-8"))
except Exception:                                                  # noqa: BLE001
    state = {}
state.setdefault("floor_original", {}).update({lane: 60 for lane in LANES})
state["floor_window"] = {}                                         # the window closed with the wrong reason
io.open(GUARD, "w", encoding="utf-8").write(json.dumps(state, ensure_ascii=False, indent=1))
print("  the guard treats 60 as the origin for all four lanes")
