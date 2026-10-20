# -*- coding: utf-8 -*-
"""Copy the documented rate of every enabled provider into the policy, so the router paces itself.

The router already has the mechanism: one 429 takes a deployment out of rotation for three minutes
(`cooldown_time: 180`, `RateLimitErrorAllowedFails: 1`), and `rpm`/`tpm` on a deployment stop the request
being sent at all. What is missing is the numbers - `rpm` is set on 53 of 86 deployments, and the three
gaps are among the busiest baskets we have:

    basket           policy rpm   registry rpm   source
    openrouter-free  -            20             documented: 1000 free requests a day with credits
    google           -            15             documented per model on the free tier; 250k tokens/min
    mistral          -            30             documented free experimentation tier

OpenRouter is the one that cost us today: 4,818 attempts, 4,196 refusals. Twenty a minute is 1,200 an hour,
so no amount of pacing would have kept a whole day inside a 1,000-request allowance - but a paced client
collects a handful of 429s at the boundary instead of three thousand inside it, and the daily park (already
in place) is what handles the boundary itself.

Nothing is invented here: every number comes from the registry entry's own `limits`, which carries the
documentation it came from in `limits.source`. A basket whose registry entry documents no rate is left
alone - a guessed rate is worse than none, because it looks like knowledge.
"""
import io

import yaml
import json

POLICY = "/etc/litellm/providers.yaml"
REGISTRY = "/etc/litellm/providers-registry.json"

policy = yaml.safe_load(io.open(POLICY, encoding="utf-8").read()) or {}
registry = json.load(io.open(REGISTRY, encoding="utf-8"))
before = yaml.safe_dump(policy, allow_unicode=True, sort_keys=False)

enabled = set(policy.get("enabled") or [])
rpm = policy.setdefault("provider_rpm", {}) or {}
policy["provider_rpm"] = rpm
tpm = policy.setdefault("provider_tpm", {}) or {}
policy["provider_tpm"] = tpm

filled = []
for item in registry.get("providers") or []:
    basket = item.get("allowance") or item["id"]
    if basket not in enabled:
        continue
    limits = item.get("limits") or {}
    if basket not in rpm and isinstance(limits.get("rpm"), (int, float)):
        rpm[basket] = int(limits["rpm"])
        filled.append("%s rpm=%d" % (basket, rpm[basket]))
    if basket not in tpm and isinstance(limits.get("tpm"), (int, float)):
        tpm[basket] = int(limits["tpm"])
        filled.append("%s tpm=%d" % (basket, tpm[basket]))

if not filled:
    print("  every enabled basket already carries the rate its registry entry documents")
else:
    text = yaml.safe_dump(policy, allow_unicode=True, sort_keys=False, width=100)
    yaml.safe_load(text)                                          # never write what cannot be read back
    io.open(POLICY + ".bak-rates", "w", encoding="utf-8").write(before)
    io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text)
    print("  filled from the registry: %s" % "; ".join(filled))
    print("  it reaches the deployments at the next `model-plan --apply --write`, which is also the next")
    print("  proxy restart - not forced here, because four rooms are running")
