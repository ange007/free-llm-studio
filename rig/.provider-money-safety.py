# -*- coding: utf-8 -*-
"""Register every provider as free or paid in the policy, or a paid one routes as if it cost nothing.

`provider-audit` asked the question that matters: eight providers are marked `free: false` in the registry and
appear nowhere under `paid` in the policy - so the planner would treat Together, Nebius, DeepInfra, Novita,
SiliconFlow, Featherless and W&B as free capacity and route agent work to them. Six free ones are missing
from `free_providers`, which is the harmless direction of the same gap (they get no free-model relief).

This is the one mistake in the provider machinery that costs money, so it is closed by construction: the
policy learns every provider in the registry, on the side its `free` flag says.

Also fixed here, from the same audit:

* **LLM7 needs a key.** Its `/models` answers without one, which is what made it a good first test of
  discovery - but completions want a token, so the registry stops claiming otherwise.
* **W&B's prefix.** `wandb/` is not a LiteLLM provider; the endpoint is OpenAI-shaped, so the route is
  `openai/` with `api_base`, the same as every other compatible provider.
"""
import io
import json
import re

REGISTRY = "/mnt/mega/free-llm/docs/providers-registry.json"
POLICY = "/etc/litellm/providers.yaml"

# ---------------------------------------------------------------- the registry corrections
data = json.load(io.open(REGISTRY, encoding="utf-8"))
for item in data.get("providers") or []:
    if item["id"] == "llm7" and item.get("secret") is False:
        item.pop("secret")
        item["why"] = ("free, with a token: `/models` answers without one - which is what made it the first "
                       "test of discovery - but completions want a key. Expect nothing of it beyond `bulk`")
        print("  llm7 now declares that it needs a key")
    if item["id"] == "wandb" and item.get("prefix") != "openai/":
        item["prefix"] = "openai/"
        print("  wandb routes through openai/ with an api_base, because `wandb/` is not a LiteLLM provider")
io.open(REGISTRY, "w", encoding="utf-8", newline="\n").write(json.dumps(data, ensure_ascii=False, indent=1))

free_ids = sorted({(item.get("allowance") or item["id"]) for item in data["providers"] if item.get("free")})
paid_ids = sorted({(item.get("allowance") or item["id"]) for item in data["providers"]
                   if not item.get("free")})
print("  registry says free: %s" % ", ".join(free_ids))
print("  registry says paid: %s" % ", ".join(paid_ids))

# ---------------------------------------------------------------- the policy
text = io.open(POLICY, encoding="utf-8").read()
import yaml                                                        # noqa: E402 - after the read
policy = yaml.safe_load(text) or {}
have_free = list(policy.get("free_providers") or [])
have_paid = dict(policy.get("paid") or {})

add_free = [name for name in free_ids if name not in have_free]
add_paid = [name for name in paid_ids if name not in have_paid]

if not add_free and not add_paid:
    print("  the policy already knows every provider")
else:
    io.open(POLICY + ".bak-money", "w", encoding="utf-8").write(text)

    if add_free:
        block = re.search(r"^free_providers:\n((?:  - .*\n|\n)*)", text, re.M)
        entry = "".join("  - %s\n" % name for name in add_free)
        note = ("# Registered from docs/providers-registry.json on 2026-09-08: a provider missing from this\n"
                "# list gets no free-model relief, which only costs it opportunities.\n")
        if block:
            text = text.replace(block.group(0), block.group(0).rstrip("\n") + "\n" + entry, 1)
        else:
            text = text.rstrip("\n") + "\n\n" + note + "free_providers:\n" + entry
        print("  free_providers += %s" % ", ".join(add_free))

    if add_paid:
        block = re.search(r"^paid:\n((?:  .*\n|\n)*)", text, re.M)
        # `false` deliberately: known to cost money, and switched **off** until somebody decides otherwise.
        # A provider that is unknown here is the dangerous case - it would be spent as if free.
        entry = "".join("  %s: false\n" % name for name in add_paid)
        note = ("# Everything here costs money. Registered from the registry on 2026-09-08 and switched off:\n"
                "# a paid provider that is absent from this map is treated as free capacity, which is the one\n"
                "# mistake in the provider machinery that arrives as an invoice.\n")
        if block:
            text = text.replace(block.group(0), block.group(0).rstrip("\n") + "\n" + entry, 1)
        else:
            text = text.rstrip("\n") + "\n\n" + note + "paid:\n" + entry
        print("  paid += %s (all off)" % ", ".join(add_paid))

    io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text)
    check = yaml.safe_load(io.open(POLICY, encoding="utf-8").read())
    print("  the policy parses: %d free providers, %d paid (%d enabled)"
          % (len(check.get("free_providers") or []), len(check.get("paid") or {}),
             len([1 for on in (check.get("paid") or {}).values() if on])))
