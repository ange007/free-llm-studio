# -*- coding: utf-8 -*-
"""Drop `pin_head: reasoning -> auto`: it was decided while the policy could not be read.

The pin's own note says the tier "answered neither before nor after a re-plan". That is true and it is not
evidence: at the time `providers.yaml` was unparseable (`model-repair` had written a pin under
`pin_head: {}`), so **no** re-plan could run - `model-plan` died on the first line of the file. The pin
therefore records the corruption, not the model.

What it costs to keep: `auto` is `gemini/gemini-3.5-flash`, and Google's account allowance divided by
measured demand gives that deployment 10 requests a minute. It sat at the head of the heaviest lane -
`reasoning` carries 11,213 of the 13,547 agent requests of the week - and the lane returned
`RateLimitError 429` to `llm-verify` in 0.4 s.

What the measurements say the head should be: `nvidia_nim/nvidia/nemotron-3-super-120b-a12b`, which
answered `llm-verify` in 4.0 s in the same minute, passed `model-guard` at 46k tokens with a tool call, and
holds 28 of NIM's 40 a minute by measured demand.

The removal is scoped to the `pin_head` block and the result is parsed before it is written - the two
lessons from the file it is repairing.
"""
import io
import re

import yaml

POLICY = "/etc/litellm/providers.yaml"
TIER = "reasoning"

text = io.open(POLICY, encoding="utf-8").read()
before = yaml.safe_load(text) or {}
if TIER not in (before.get("pin_head") or {}):
    raise SystemExit("  there is no pin for `%s` - nothing to drop" % TIER)

lines = text.splitlines(True)
head = next((i for i, line in enumerate(lines) if line.startswith("pin_head:")), -1)
if head < 0:
    raise SystemExit("  no pin_head block")
end = head + 1
while end < len(lines) and (lines[end].startswith("  ") or not lines[end].strip()):
    end += 1

kept, dropping = [], False
for line in lines[head + 1:end]:
    if dropping:
        # The pin's own body, and the comment block that belongs to it, are indented deeper or blank.
        if line.startswith("    ") or not line.strip():
            continue
        dropping = False
    if line.startswith("  ") and line.strip().startswith("%s:" % TIER):
        dropping = True
        continue
    kept.append(line)

# The comment written above the pin describes the pin, so it goes with it.
trimmed = []
for line in kept:
    if re.match(r"^\s*#\s*Pin written by model-repair", line):
        trimmed = [row for row in trimmed]
        continue
    if line.strip().startswith("#") and "answers again" in line:
        continue
    if line.strip().startswith("#") and ("passed the same tool-call probe" in line
                                         or "being forgotten" in line):
        continue
    trimmed.append(line)

fresh = "".join(lines[:head + 1] + trimmed + lines[end:])
loaded = yaml.safe_load(fresh) or {}
assert TIER not in (loaded.get("pin_head") or {}), "the pin survived the edit"
io.open(POLICY + ".bak-dropbadpin", "w", encoding="utf-8").write(text)
io.open(POLICY, "w", encoding="utf-8", newline="\n").write(fresh)
print("  dropped the pin for `%s`; pin_head now holds: %s"
      % (TIER, ", ".join(sorted((loaded.get("pin_head") or {}))) or "nothing"))
