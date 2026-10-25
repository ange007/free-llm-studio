# -*- coding: utf-8 -*-
"""Group the providers by trait, so the fifteenth costs a line instead of a paragraph.

Fourteen providers described in prose was right for the first fourteen: NIM, OpenRouter and the subscription
lanes behave differently, and those differences are why the routing works. The rest of the list is the same
provider several times over - an OpenAI-shaped endpoint, one key, a `/models` that will list what it serves.

So every provider names a **class**, and the class carries the behaviour:

* `openai_compatible` - base URL + key, models discoverable from the endpoint;
* `native` - LiteLLM has its own integration and its own parameter quirks;
* `local` - a base URL, no key, no allowance to spend;
* `subscription` - a purse with a window rather than a rate limit, watched by `opencode-usage`;
* `aggregator` - routes to other providers, so a 429 from it says nothing about the model behind it.

That last distinction is not decoration: `model-refusals` spent tonight learning that a rate limit is not a
refusal, and an aggregator's rate limit is not even about the model. The class is where that knowledge goes.

Adds the classes, tags every provider, and appends the ones that only needed a line - the OpenAI-shaped
ones, including `llm7` which needs no key at all and is therefore the honest first test of discovery.
"""
import io
import json

REGISTRY = "/mnt/mega/free-llm-studio/docs/providers-registry.json"

CLASSES = {
    "openai_compatible": {
        "uk": "OpenAI-сумісний",
        "en": "OpenAI-compatible",
        "needs_key": True,
        "discoverable": True,
        "models_path": "/models",
        "limits": "rate",
        "note": "one base URL and one key; the model list comes from the endpoint, so adding one is a form "
                "rather than a paragraph"
    },
    "native": {
        "uk": "власна інтеграція",
        "en": "native integration",
        "needs_key": True,
        "discoverable": False,
        "limits": "rate",
        "note": "LiteLLM speaks to it in its own dialect and its own parameters; the models are named by "
                "hand because the endpoint does not list them usefully"
    },
    "local": {
        "uk": "локальний",
        "en": "local",
        "needs_key": False,
        "discoverable": True,
        "models_path": "/api/tags",
        "limits": "none",
        "note": "no allowance to spend and nothing to exhaust: the floor under everything, and the only "
                "provider that answers when every remote one is out"
    },
    "subscription": {
        "uk": "підписка",
        "en": "subscription",
        "needs_key": True,
        "discoverable": False,
        "limits": "purse",
        "note": "a window with money in it, not a rate limit; `opencode-usage` disables the lane at 85% of "
                "the window rather than waiting for a refusal"
    },
    "aggregator": {
        "uk": "агрегатор",
        "en": "aggregator",
        "needs_key": True,
        "discoverable": True,
        "models_path": "/models",
        "limits": "rate",
        "note": "routes to other providers, so its limits are somebody else's and its 429 says nothing "
                "about the model behind it - which is why a refusal from here must never deny a model"
    },
}

# provider id -> class
CLASS_OF = {
    "nvidia_nim": "openai_compatible",
    "openrouter": "aggregator",
    "google": "native",
    "mistral": "openai_compatible",
    "groq": "openai_compatible",
    "ollama": "local",
    "opencode": "subscription",
    "cerebras": "openai_compatible",
    "sambanova": "openai_compatible",
    "cloudflare": "native",
    "nebius": "openai_compatible",
    "wandb": "openai_compatible",
    "together": "openai_compatible",
    "deepinfra": "openai_compatible",
}

# The ones that only needed a line each. Base URLs from each provider's own documentation.
MORE = [
    {"id": "llm7", "name": "LLM7.io", "class": "openai_compatible", "env": ["LLM7_API_KEY"],
     "prefix": "openai/", "api_base": "https://api.llm7.io/v1", "free": True, "installed": False,
     "secret": False, "allowance": "llm7", "limits_doc": "https://llm7.io/",
     "why": "free and keyless, which makes it the honest first test of discovery: if a basket can be built "
            "with no credential, the mechanism works. Expect nothing of it beyond `bulk`"},
    {"id": "chutes", "name": "Chutes", "class": "openai_compatible", "env": ["CHUTES_API_KEY"],
     "prefix": "openai/", "api_base": "https://llm.chutes.ai/v1", "free": True, "installed": False,
     "allowance": "chutes", "limits_doc": "https://chutes.ai/",
     "why": "a small free allowance on decentralised capacity; independent of everything else we use"},
    {"id": "novita", "name": "Novita AI", "class": "openai_compatible", "env": ["NOVITA_API_KEY"],
     "prefix": "openai/", "api_base": "https://api.novita.ai/v3/openai", "free": False,
     "installed": False, "allowance": "novita", "limits_doc": "https://novita.ai/pricing",
     "why": "credits rather than a free tier; a reserve behind the free ones"},
    {"id": "siliconflow", "name": "SiliconFlow", "class": "openai_compatible",
     "env": ["SILICONFLOW_API_KEY"], "prefix": "openai/", "api_base": "https://api.siliconflow.com/v1",
     "free": False, "installed": False, "allowance": "siliconflow",
     "limits_doc": "https://docs.siliconflow.com/", "why": "credits; worth measuring once the free tiers are"},
    {"id": "featherless", "name": "Featherless AI", "class": "openai_compatible",
     "env": ["FEATHERLESS_API_KEY"], "prefix": "openai/", "api_base": "https://api.featherless.ai/v1",
     "free": False, "installed": False, "allowance": "featherless",
     "limits_doc": "https://featherless.ai/", "why": "a flat subscription over a very wide model list; "
                                                     "interesting only if the flat rate holds under a room"},
    {"id": "lmstudio", "name": "LM Studio (local)", "class": "local", "env": ["LM_STUDIO_BASE_URL"],
     "prefix": "openai/", "api_base": "http://127.0.0.1:1234/v1", "free": True, "installed": False,
     "secret": False, "allowance": "lmstudio", "limits_doc": None,
     "why": "a second local option for a workstation that already runs it; same role as ollama"},
]

data = json.load(io.open(REGISTRY, encoding="utf-8"))
data["version"] = 2
data["classes"] = CLASSES

by_id = {item["id"]: item for item in data.get("providers") or []}
tagged = 0
for item in data["providers"]:
    want = CLASS_OF.get(item["id"])
    if want and item.get("class") != want:
        item["class"] = want
        tagged += 1

added = 0
for item in MORE:
    if item["id"] in by_id:
        continue
    data["providers"].append(item)
    added += 1

data["note"] = (data.get("note", "").split(" `class`")[0] +
                " `class` groups providers by what they behave like - see `classes` - so a new "
                "OpenAI-compatible endpoint is a base URL and a key rather than a paragraph, and its models "
                "are discovered with `provider-discover` instead of typed.")

io.open(REGISTRY, "w", encoding="utf-8", newline="\n").write(json.dumps(data, ensure_ascii=False, indent=1))

counts = {}
for item in data["providers"]:
    counts[item.get("class") or "?"] = counts.get(item.get("class") or "?", 0) + 1
print("  registry v2: %d providers (%d tagged, %d added)" % (len(data["providers"]), tagged, added))
for name in sorted(counts):
    print("    %-20s %d" % (name, counts[name]))
missing = [item["id"] for item in data["providers"] if not item.get("class")]
if missing:
    print("  [!!] no class: %s" % ", ".join(missing))
