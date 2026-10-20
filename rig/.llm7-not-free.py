# -*- coding: utf-8 -*-
"""LLM7 answers `402 Insufficient balance`, so it is not free capacity - record that and stop routing to it.

The key works: `/models` lists 44 models and 33 of them claim tools. But a completion with that key returns

    402 {"error":{"message":"Insufficient balance."}}

on every model tried. So the free tier is a listing, not an allowance - which is exactly the kind of thing
that looks like capacity in a catalogue and produces failures in a room.

Two changes, both about not lying to the planner:

* the registry says `free: false`, with the measurement and the date in `why`;
* the policy moves `llm7` out of `free_providers` and into `paid` (switched **off**), because a provider that
  needs a balance is a paid provider whatever its marketing says. The 44 discovered models stay in the
  catalogue - they are real, they are just not reachable without money.
"""
import io
import json
import re

REGISTRY = "/mnt/mega/free-llm/docs/providers-registry.json"
POLICY = "/etc/litellm/providers.yaml"

# ---------------------------------------------------------------- the registry
data = json.load(io.open(REGISTRY, encoding="utf-8"))
for item in data.get("providers") or []:
    if item["id"] != "llm7":
        continue
    item["free"] = False
    item["why"] = ("needs a balance: the key lists 44 models and every completion answers `402 Insufficient "
                   "balance` (measured 2026-09-08). Discovery works without a key, which made it a good "
                   "first test of that mechanism - but it is not free capacity")
    item["limits"] = dict(item.get("limits") or {}, usd_day=0.5,
                          source="a balance is required; 402 on every model without one (2026-09-08)")
    print("  registry: llm7 is now paid, with the measurement in `why`")
io.open(REGISTRY, "w", encoding="utf-8", newline="\n").write(json.dumps(data, ensure_ascii=False, indent=1))

# ---------------------------------------------------------------- the policy
text = io.open(POLICY, encoding="utf-8").read()
before = text

# out of free_providers
text = re.sub(r"^  - llm7\n", "", text, count=1, flags=re.M)

# into paid, off
block = re.search(r"^paid:\n((?:  .*\n|\n)*)", text, re.M)
entry = "  llm7: false   # needs a balance: 402 on every completion without one (2026-09-08)\n"
if block and not re.search(r"^  llm7:", block.group(1), re.M):
    text = text.replace(block.group(0), block.group(0).rstrip("\n") + "\n" + entry, 1)

if text == before:
    print("  the policy already says so")
else:
    io.open(POLICY + ".bak-llm7", "w", encoding="utf-8").write(before)
    io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text)
    import yaml
    check = yaml.safe_load(io.open(POLICY, encoding="utf-8").read())
    print("  policy: free providers %d, paid %d (llm7 paid: %s)"
          % (len(check.get("free_providers") or []), len(check.get("paid") or {}),
             (check.get("paid") or {}).get("llm7")))
