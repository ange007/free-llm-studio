# -*- coding: utf-8 -*-
"""Fill in the base URLs, or discovery has nothing to ask.

`provider-discover --all` reached three of seventeen: llm7, nim and ollama. The rest failed on
`no api_base in the registry` - which is not a provider problem, it is a blank field. Each of these is the
documented OpenAI-compatible endpoint from the provider's own quickstart; LiteLLM knows most of them
internally, but the registry needs them explicitly because discovery asks the endpoint directly rather than
through the proxy.

Where a provider has no key yet, discovery will now say `no key in the environment` - which is the honest
state and the one the settings page is there to change.
"""
import io
import json

REGISTRY = "/mnt/mega/free-llm/docs/providers-registry.json"

BASE = {
    "openrouter": "https://openrouter.ai/api/v1",
    "cerebras": "https://api.cerebras.ai/v1",
    "sambanova": "https://api.sambanova.ai/v1",
    "together": "https://api.together.xyz/v1",
    "wandb": "https://api.inference.wandb.ai/v1",
    "nebius": "https://api.studio.nebius.com/v1",
    "deepinfra": "https://api.deepinfra.com/v1/openai",
    "mistral": "https://api.mistral.ai/v1",
    "groq": "https://api.groq.com/openai/v1",
    "opencode": "https://opencode.ai/zen/v1",
}

data = json.load(io.open(REGISTRY, encoding="utf-8"))
filled = []
for item in data.get("providers") or []:
    want = BASE.get(item["id"])
    if want and not item.get("api_base"):
        item["api_base"] = want
        filled.append(item["id"])

io.open(REGISTRY, "w", encoding="utf-8", newline="\n").write(json.dumps(data, ensure_ascii=False, indent=1))
print("  base URL filled in for: %s" % (", ".join(filled) or "nothing was missing"))
missing = [item["id"] for item in data["providers"]
           if not item.get("api_base") and item.get("class") in ("openai_compatible", "aggregator")]
print("  still without one: %s" % (", ".join(missing) or "none"))
