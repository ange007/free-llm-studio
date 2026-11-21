# -*- coding: utf-8 -*-
"""`provider_request_cap` is a request *size* in tokens, and two of its three values are something else.

The audit found the collision: the registry's `caps` spec describes this field as "requests/day (our
ceiling)", the panel pre-fills it from `limits.our_day`, and `model-plan` reads it as the number of tokens a
single request may carry:

    return request_tokens_for(tier, pol) > int(cap)

Live consequence, measured: `cerebras: 2000` denies Cerebras in **all seven tiers** - and 2000 is exactly
the registry's `cerebras.limits.our_day`, a per-day figure. Cerebras has three rated models and a free tier;
it was excluded from every lane by a unit mistake, and an excluded provider appears in no output, which is
why it went unnoticed.

So:

* **cerebras** loses the entry. Its real per-request ceiling is unmeasured, and absent means "no cap" -
  which is the honest state, not a guess. If it 413s at some size, `model-context-bench` will find it.
* **groq** goes from 6,000 to 13,000. 6,000 is Groq's documented tokens *per minute*; the per-request
  ceiling is the one this field means, and the tool's own docstring records the measurement: "Groq
  advertises 131k of context and returns 413 at 13 thousand tokens". Still below an agent step, so the
  agent lanes stay closed to it - correctly, and for the right reason.
* **llm7** keeps 30,000: measured directly, 30k accepted and 60k refused as a context window.

The field's name is left alone here because renaming it touches the planner, the panel and the registry
spec at once; what is written down instead is the unit, in the registry's own `caps` text, so the panel
stops offering a per-day number for it.
"""
import io
import json

import yaml

POLICY = "/etc/litellm/providers.yaml"
policy = yaml.safe_load(io.open(POLICY, encoding="utf-8").read()) or {}
before = yaml.safe_dump(policy, allow_unicode=True, sort_keys=False)

caps = policy.get("provider_request_cap") or {}
was = dict(caps)
caps.pop("cerebras", None)
if caps.get("groq") == 6000:
    caps["groq"] = 13000
policy["provider_request_cap"] = caps

text = yaml.safe_dump(policy, allow_unicode=True, sort_keys=False, width=100)
yaml.safe_load(text)
io.open(POLICY + ".bak-capunits", "w", encoding="utf-8").write(before)
io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text)
print("  provider_request_cap: %s -> %s" % (was, caps))

# ---- and the registry's spec says what the unit is
REGISTRY = "/etc/litellm/providers-registry.json"
try:
    data = json.load(io.open(REGISTRY, encoding="utf-8"))
except OSError:
    raise SystemExit("  the registry is not on this host")

spec = (data.get("caps") or {})
entry = spec.get("provider_request_cap")
if isinstance(entry, dict):
    entry["unit"] = "tokens in one request"
    entry["en"] = ("the largest request this provider accepts, in tokens - NOT requests per day. "
                   "`model-plan` compares a tier's request size against it, so a per-day number here "
                   "silently excludes the provider from every lane (measured: cerebras, all 7 tiers)")
    entry["uk"] = "найбільший запит, який приймає провайдер, у токенах (не запитів на добу)"
    io.open(REGISTRY, "w", encoding="utf-8", newline="\n").write(
        json.dumps(data, ensure_ascii=False, indent=1))
    print("  the registry's caps spec now states the unit")
else:
    print("  the registry has no caps spec for provider_request_cap - nothing to correct")
