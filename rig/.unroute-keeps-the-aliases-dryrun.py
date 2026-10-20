#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read-only: what would `unroute_provider()` do to the chains if it took cline out today?

Writes nothing. It replays the function's own filter rules against the live config so the defect (or its
absence) is a number rather than a reading of the source.
"""
import io
import json

import yaml

CONFIG = "/etc/litellm/config.yaml"
REGISTRY = "/etc/litellm/providers-registry.json"
PROVIDER = "cline_pass"

config = yaml.safe_load(io.open(CONFIG, encoding="utf-8").read()) or {}
registry = json.load(io.open(REGISTRY, encoding="utf-8"))
item = next(p for p in registry["providers"] if p.get("id") == PROVIDER)

keys = {"os.environ/" + str(n) for n in (item.get("env") or []) if n}
base = str(item.get("api_base") or "").rstrip("/")
print("provider %s: keys=%s api_base=%s" % (PROVIDER, sorted(keys), base))

keep, gone = [], []
for entry in config.get("model_list") or []:
    params = entry.get("litellm_params") or {}
    mine = str(params.get("api_key") or "") in keys
    if not mine and base:
        mine = str(params.get("api_base") or "").rstrip("/") == base
    (gone if mine else keep).append(entry)

print("\n== deployments it would remove: %d of %d" % (len(gone), len(config.get("model_list") or [])))
for e in gone:
    print("   %-16s %s" % (e.get("model_name"), (e.get("litellm_params") or {}).get("model")))

names = {str(e.get("model_name")) for e in keep}
settings = config.get("router_settings") or {}
alias = settings.get("model_group_alias") or {}
print("\n== groups left: %d names; alias map: %d entries" % (len(names), len(alias)))

# still-served names, the way `model-plan`'s newer gate reckons them: a deployment OR an alias onto one
resolvable = set(names) | {k for k, v in alias.items() if str(v) in names}

for kind in ("fallbacks", "content_policy_fallbacks", "context_window_fallbacks"):
    rows = settings.get(kind) or []
    old_rule, new_rule, dangling = [], [], []
    for row in rows:
        if not isinstance(row, dict):
            continue
        for a, links in row.items():
            links = list(links or [])
            # what unroute_provider() does today: deployment names only, on both sides
            if a in names:
                left = [l for l in links if l in names]
                if left:
                    old_rule.append({a: left})
            # what it should do: an alias onto a live group still resolves
            if a in resolvable:
                left2 = [l for l in links if l in resolvable]
                if left2:
                    new_rule.append({a: left2})
            dangling += [l for l in links if l not in resolvable]
    print("\n-- %s: %d row(s) now" % (kind, len(rows)))
    print("   unroute_provider() as written would leave %d row(s)" % len(old_rule))
    print("   alias-aware would leave                  %d row(s)" % len(new_rule))
    print("   links that point at nothing after removal: %d %s"
          % (len(set(dangling)), sorted(set(dangling))[:8]))
    lost = [json.dumps(r, sort_keys=True) for r in new_rule
            if json.dumps(r, sort_keys=True) not in {json.dumps(x, sort_keys=True) for x in old_rule}]
    if lost:
        print("   rows the current code would DROP but that still resolve: %d" % len(lost))
        for r in lost[:14]:
            print("      %s" % r)

print("\n== plan lane after removal")
for n in ("plan", "plan-fb1", "plan-fb2", "plan-paid", "plan-paid-fb1", "plan-paid-fb2", "lane"):
    served = [(e.get("litellm_params") or {}).get("model") for e in keep if str(e.get("model_name")) == n]
    print("   %-14s deployments=%d %-52s alias->%s"
          % (n, len(served), str(served)[:52], alias.get(n, "-")))
