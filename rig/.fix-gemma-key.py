# -*- coding: utf-8 -*-
"""My own deny entry from an hour ago matched nothing. Replace the key with one that does.

`model-plan::denied` matches a deny key as a **substring of the model id** (`if pattern not in item["id"]`),
and the ids come from the catalogue: `google/gemma-4-26b-a4b-it:free`. I wrote `gemma-or`, which is the
*route alias* in `config.yaml` - no id contains it, so the entry read like a decision and changed nothing.
The tiers recovered for a different reason: the re-plan re-probed them.

This is exactly the failure mode `model-refusals` now guards against - it validates every key against the
catalogue before writing it.
"""
import io
import json

POLICY = "/etc/litellm/providers.yaml"
CATALOGUE = "/etc/litellm/model-catalog.json"
WANTED = "google/gemma-4-26b-a4b-it:free"

ids = []
data = json.load(io.open(CATALOGUE, encoding="utf-8"))
for group in (data.get("models") or {}).values():
    if isinstance(group, list):
        ids += [item.get("id") or "" for item in group if isinstance(item, dict)]

if not any(WANTED in model_id for model_id in ids):
    raise SystemExit("  [!!] %s matches no catalogue id either - stopping" % WANTED)

text = io.open(POLICY, encoding="utf-8").read()
OLD = "  gemma-or:\n"
NEW = "  %s:\n" % WANTED
if OLD not in text:
    raise SystemExit("  the gemma-or entry is gone already")

io.open(POLICY + ".bak-gemmakey", "w", encoding="utf-8").write(text)
io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text.replace(OLD, NEW, 1))
print("  deny key corrected: gemma-or -> %s (matches %d catalogue id(s))"
      % (WANTED, sum(1 for model_id in ids if WANTED in model_id)))
