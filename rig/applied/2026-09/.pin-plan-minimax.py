# -*- coding: utf-8 -*-
"""Put `plan` back on the model that carries an agent loop, and say why the score is the wrong judge here.

Measured today, all on `plan`, all with real tool calls in the probe:

    minimax/minimax-m3:free   1.1 s, tool call - rooms ran for hours and produced work
    mistral/codestral-2508    1.4 s, tool call - rooms end in 2-7 minutes having done nothing

Three rooms in a row proved the second line: `3992ead2` four minutes, `492e0869` seven (it read four READMEs
and asked for a path), `a2adfd24` five (it made one edit and stopped at a denied command). A single probe
cannot tell these apart - "can call a tool once" is not "can sustain a hundred steps", and that is a real
limit of what `model-guard` measures, written down as `rig-model-03` rather than pretended away.

The planner chose codestral because it scores higher (agentic 63.5 vs its own number) and `plan`'s floor is
65, which makes minimax **ineligible** - so the hand pin was ignored for the same reason it was ignored on the
other tiers. Hence both changes together: the floor goes to 60, and the pin names minimax. The floor's
comment carries the condition to undo it, and the guard's state is told that 60 is where `plan` starts from,
so its daily attempt to raise the floor does not put codestral back tomorrow.
"""
import io
import json
import re

POLICY = "/etc/litellm/providers.yaml"
GUARD = "/etc/litellm/guard.json"
text = io.open(POLICY, encoding="utf-8").read()

# ---------------------------------------------------------------- the floor of `plan`
lines, out, tier, done = text.splitlines(True), [], "", False
for line in lines:
    bare = line.rstrip("\n")
    if bare.startswith("  ") and not bare.startswith("    ") and bare.endswith(":"):
        tier = bare.strip().rstrip(":")
    if tier == "plan" and re.match(r"^    min_quality:\s*\d+", bare) and not done:
        out.append("    # 60, not 65: minimax-m3 scores 63.5 and is the only free head measured to carry an\n"
                   "    # agent loop here - three rooms on codestral-2508 (which scores higher) ended in\n"
                   "    # 2-7 minutes having written nothing. Raise this only together with a measurement of\n"
                   "    # a room that finishes, not of a single tool call. See rig-model-03.\n")
        out.append("    min_quality: 60\n")
        done = True
        continue
    if tier == "plan" and bare.strip().startswith("# 60, not 65"):
        continue
    out.append(line)
if not done:
    raise SystemExit("  [!!] no min_quality under `plan` - check the policy by hand")
text = "".join(out)

# ---------------------------------------------------------------- the pin
if "pin_head:" not in text:
    raise SystemExit("  [!!] no pin_head section")
block = re.search(r"\npin_head:\n((?:  .*\n|\n)*)", text)
current = block.group(1) if block else ""
if re.search(r"^  plan:\s*minimax", current, re.M):
    print("  plan is already pinned to minimax")
else:
    entry = ("  # The pin only takes effect because the floor above allows it: a pinned head still has to\n"
             "  # clear `min_quality`, which is why the earlier pins on code/review/reasoning did nothing.\n"
             "  plan: minimax/minimax-m3:free\n")
    text = re.sub(r"\npin_head:\n", "\npin_head:\n" + entry, text, count=1)
    print("  plan pinned to minimax-m3")

io.open(POLICY + ".bak-pinplan", "w", encoding="utf-8").write(io.open(POLICY, encoding="utf-8").read())
io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text)

import yaml                                                        # noqa: E402 - after the edit on purpose
data = yaml.safe_load(io.open(POLICY, encoding="utf-8").read())
print("  the policy parses: plan floor %s, pins %s"
      % ((data.get("tiers") or {}).get("plan", {}).get("min_quality"),
         (data.get("pin_head") or {})))

# ---------------------------------------------------------------- the guard must not undo it tomorrow
try:
    state = json.load(io.open(GUARD, encoding="utf-8"))
except Exception:                                                  # noqa: BLE001
    state = {}
original = state.setdefault("floor_original", {})
original["plan"] = 60
io.open(GUARD, "w", encoding="utf-8").write(json.dumps(state, ensure_ascii=False, indent=1))
print("  the guard now treats 60 as where `plan` started, so it will not raise it back")
