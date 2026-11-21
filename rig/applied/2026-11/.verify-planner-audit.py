# -*- coding: utf-8 -*-
"""Check the planner audit's three claims that decide what to fix first.

F10: `io` is not imported in model-plan, so the registry read inside `baskets_of_entry` always fails and the
     paused/denied removal only works through its prefix fallback - which cannot see an `openai/` + api_base
     deployment. If true, llm7 could be paused tomorrow and none of its six chain positions would go.
F2:  auto-written deny keys carry the routed name (`nvidia_nim/moonshotai/kimi-k3`) while `denied()` matches
     against the catalogue id (`moonshotai/kimi-k3`), so the pattern binds to nothing.
F4:  `model-health` writes `nim|kimi-k3`; the planner looks up `PROVIDER_ALIAS[provider]` = `nvidia_nim|…`,
     so the factor resolves only for providers whose two names coincide.
"""
import io
import json
import re

import yaml

print("== F10: the imports of model-plan")
text = io.open("/usr/local/bin/model-plan", encoding="utf-8").read()
imports = sorted(set(re.findall(r"^import (\w+)", text, re.M)))
print("   %s" % ", ".join(imports))
print("   io imported: %s | io.open used %d time(s)"
      % ("io" in imports, text.count("io.open(")))

print()
print("== F2: do the deny patterns bind?")
policy = yaml.safe_load(io.open("/etc/litellm/providers.yaml", encoding="utf-8").read()) or {}
catalogue = json.load(io.open("/etc/litellm/model-catalog.json", encoding="utf-8"))
ids = [str(row.get("id")) for rows in (catalogue.get("models") or {}).values() for row in rows or []]
config = yaml.safe_load(io.open("/etc/litellm/config.yaml", encoding="utf-8")) or {}
names = [str(item.get("model_name")) for item in config.get("model_list") or []]
routed = [str((item.get("litellm_params") or {}).get("model") or "")
          for item in config.get("model_list") or []]

denies = policy.get("deny") or {}
inert_catalogue, inert_config, bad_reason = [], [], []
for pattern, rule in denies.items():
    pattern = str(pattern)
    if not any(pattern in name for name in ids):
        inert_catalogue.append(pattern)
    if not any(pattern in name for name in names + routed):
        inert_config.append(pattern)
    if isinstance(rule, dict) and rule.get("reason") is None:
        bad_reason.append(pattern)
print("   %d deny rules | %d match no catalogue id | %d match no deployment | %d have reason: null"
      % (len(denies), len(inert_catalogue), len(inert_config), len(bad_reason)))
for pattern in inert_catalogue[:6]:
    print("     inert: %s" % pattern)

# duplicated keys survive as one in yaml - count them in the raw text instead
raw = io.open("/etc/litellm/providers.yaml", encoding="utf-8").read()
inside, keys = False, []
for line in raw.split("\n"):
    if line.startswith("deny:"):
        inside = True
        continue
    if inside:
        if line and not line.startswith(" "):
            break
        match = re.match(r"^  ([^\s#][^:]*):\s*$", line)
        if match:
            keys.append(match.group(1))
duplicates = sorted({key for key in keys if keys.count(key) > 1})
print("   duplicated deny keys in the file: %d %s" % (len(duplicates), duplicates[:4]))

print()
print("== F4: does the planner find what model-health writes?")
health = json.load(io.open("/etc/litellm/health.json", encoding="utf-8"))
written = list((health.get("routes") or {}).keys())
print("   health.json keys, first five: %s" % written[:5])
alias = re.search(r"PROVIDER_ALIAS = \{(.*?)\}", text, re.S)
print("   PROVIDER_ALIAS in model-plan: %s" % (alias.group(1).strip()[:140] if alias else "not found"))
resolved = 0
for row in (catalogue.get("models") or {}).values():
    for item in row or []:
        provider = str(item.get("provider") or "")
        model = str(item.get("id") or "")
        for key in ("%s|%s" % (provider, model), "%s|%s" % (provider, model.split("/")[-1])):
            if key in (health.get("routes") or {}):
                resolved += 1
                break
print("   catalogue models whose health record resolves by the catalogue's own provider name: %d of %d"
      % (resolved, len(ids)))
