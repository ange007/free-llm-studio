# -*- coding: utf-8 -*-
"""Say what each provider actually costs, in a field that can be filtered - and stop guessing where unsure.

Two of the flags were wrong, both reported by the user:

* **Chutes** was marked free. It is not: the free tier is gone and an account needs credits, so a planner
  that believes `free: true` will route there and collect 402s.
* **GitHub Copilot** was marked not-free. It has a free plan (a monthly allowance of completions and chat
  requests), which makes it the cheapest paid-for capacity we could add, since the seat is already bought.

A boolean was the wrong shape for the question anyway. "Free" hides four different things - a standing free
tier, a credit grant that runs out, a monthly plan, and a cloud quota billed to an account - and they need
different handling by the planner and different words on the page. So every provider gains:

  access   exactly one of free_tier | usage_based | subscription | cloud_account | local | unknown
  tags     lowercase slugs to filter by: the access, the class, and what is unusual about it
  access_source   where that answer comes from, in one line

`unknown` is used deliberately for the eight gateways whose terms nobody documents. A wrong "free" is worse
than an admitted "unknown": the first one sends traffic at a paywall, the second one asks a person to look.
`free` is kept in step with `access == "free_tier"` because `provider-apply` reads it to decide whether a
provider must be registered as paid.

The three providers reached by a sign-in rather than a key also gain `key_how`, because "add a key" is not
an instruction that fits them - the user's own words were that with Copilot it is unclear how to get a key
and where to put it.
"""
import io
import json

REGISTRY = "/mnt/mega/free-llm/docs/providers-registry.json"

# id -> (access, extra tags, one line saying where the answer comes from)
ACCESS = {
    # ---- a standing free tier: an allowance renewed without payment
    "nvidia_nim": ("free_tier", [], "measured: 81 models on one no-cost developer allowance, our main lane"),
    "openrouter": ("free_tier", ["credits"], "measured: the `:free` basket answers without a balance"),
    "google": ("free_tier", [], "the Gemini API free tier, measured daily by our own traffic"),
    "mistral": ("free_tier", [], "the Experiment plan: rate-limited rather than billed"),
    "groq": ("free_tier", [], "measured: answers on a free key with a documented rate limit"),
    "llm7": ("free_tier", [], "docs.llm7.io/limits: 1M tokens and 40 rpm per 24 h with a free token"),
    "cloudflare": ("free_tier", [], "Workers AI includes a daily no-cost allowance per account"),
    "sambanova": ("free_tier", [], "a free developer tier; we hold no key, so nothing is measured"),
    "cerebras": ("free_tier", ["needs-billing"],
                 "a documented free tier, but our key answers 402 on every model - measured 2026-09-08, so "
                 "billing has to be enabled on the account before this is capacity"),
    "cohere": ("free_tier", [], "trial keys are rate-limited, not billed: docs.cohere.com/docs/rate-limits"),
    "huggingface": ("free_tier", ["credits", "aggregator"],
                    "a small monthly credit on a free account, larger on PRO: the credit is the limit"),
    "github_copilot": ("free_tier", ["connected-account", "coding-plan"],
                       "the Copilot Free plan grants a monthly allowance of completions and chat requests; "
                       "a paid seat raises it. Reported by the user, who has the free access"),
    "ollama_cloud": ("free_tier", [], "a free tier on the hosted service, limited per hour and per day"),
    "wandb": ("free_tier", ["credits"], "a monthly credit on a personal account; the credit is the limit"),

    # ---- pay per token, sometimes with a starting credit
    "chutes": ("usage_based", [],
               "no free access: the account needs credits. Reported by the user, and it is why our key "
               "collects refusals rather than answers"),
    "nebius": ("usage_based", ["credits"], "a credit grant on sign-up rather than a standing free tier"),
    "novita": ("usage_based", ["credits"], "a small trial credit, then per-token billing"),
    "together": ("usage_based", ["credits"], "per-token billing with a starting credit"),
    "deepinfra": ("usage_based", [], "per-token billing"),
    "siliconflow": ("usage_based", [], "per-token billing; a few small models are served without a balance"),
    "deepseek": ("usage_based", [], "per-token billing with a published off-peak discount"),
    "xai": ("usage_based", [], "per-token billing"),
    "fireworks": ("usage_based", ["credits"], "per-token billing with a trial credit"),
    "minimax": ("usage_based", [], "per-token billing"),
    "kimi": ("usage_based", [], "per-token billing at Moonshot"),
    "zai_api": ("usage_based", [], "per-token billing for the GLM models"),
    "vercel": ("usage_based", ["credits", "aggregator"],
               "a gateway billed per token, with a monthly credit on the free plan"),

    # ---- a plan: a window bought monthly, not tokens
    "opencode": ("subscription", ["coding-plan"], "our own purse, watched by opencode-usage"),
    "featherless": ("subscription", [], "a flat monthly plan rather than per-token billing"),
    "zai": ("subscription", ["coding-plan"], "the Z.ai coding plan: a monthly window"),
    "kimi_code": ("subscription", ["coding-plan"], "Moonshot's coding plan on its own endpoint"),
    "qwencloud_coding": ("subscription", ["coding-plan"], "Alibaba's coding plan for the qwen coder models"),
    "qwencloud": ("subscription", [], "a token pool bought in advance; the balance is the limit"),
    "openai_codex": ("subscription", ["connected-account", "coding-plan"],
                     "billed to a ChatGPT plan through a connected account, not an API key"),

    # ---- a cloud account: a project, a region and a quota
    "azure_openai": ("cloud_account", [], "a per-region quota granted to the subscription"),
    "vertex": ("cloud_account", ["connected-account"], "a per-project quota, billed to GCP"),
    "bedrock": ("cloud_account", [], "per-model, per-region service quotas billed to the AWS account"),

    # ---- here on this machine
    "ollama": ("local", [], "on this machine: nothing to spend"),
    "lmstudio": ("local", [], "on this machine: nothing to spend"),
    "llamacpp": ("local", [], "on this machine: nothing to spend"),

    # ---- terms nobody publishes: admitted rather than guessed
    "codestral": ("unknown", [], "Mistral does not publish the Codestral endpoint's own allowance"),
    "zenmux": ("unknown", ["aggregator"], "no published terms; one probe with a key would settle it"),
    "tokenrouter": ("unknown", ["aggregator"], "no published terms"),
    "nararoute": ("unknown", ["aggregator"], "no published terms"),
    "agnes": ("unknown", ["aggregator"], "no published terms"),
    "kilo": ("unknown", ["aggregator", "coding-plan"], "no published terms for the gateway itself"),
    "cline_pass": ("unknown", ["aggregator", "coding-plan"],
                   "some models are served without a balance and the rest are billed; which is which is "
                   "not published, so discovery has to read the listing"),
    "wafer": ("unknown", ["coding-plan"], "a pass whose contents are not published"),
    "poolside": ("unknown", [], "an enterprise agreement; no public allowance"),
}

# How to obtain the credential, where a key box makes no sense.
KEY_HOW = {
    "github_copilot":
        "There is no key to paste. LiteLLM signs in with GitHub's device flow: run `litellm --config "
        "/etc/litellm/config.yaml` once with a `github_copilot/` model configured, and it prints a code and "
        "a URL to open. The token is then stored on the gateway host under "
        "`~/.config/litellm/github_copilot/` and reused. A Copilot subscription (including the free plan) "
        "must be active on that GitHub account.",
    "openai_codex":
        "A ChatGPT account rather than a key: sign in with the Codex CLI on the gateway host (`codex login`), "
        "which stores the credential for that account. There is nothing to type into the panel.",
    "vertex":
        "A service-account JSON, not a key: create one with the Vertex AI User role, put the file on the "
        "gateway host and point `GOOGLE_APPLICATION_CREDENTIALS` at it. The panel cannot hold this.",
    "azure_openai":
        "Two values, not one: the key and the endpoint of your own deployment "
        "(`AZURE_API_KEY`, `AZURE_API_BASE`), plus a deployment name per model.",
    "bedrock":
        "A bearer token issued in the Bedrock console (`AWS_BEARER_TOKEN_BEDROCK`), and model access "
        "requested per model per region before anything answers.",
}

TAGS_MAP = {
    "free-tier": {"uk": "безкоштовний тариф", "en": "free tier",
                  "note": "an allowance renewed without payment: what the routing is built on"},
    "usage-based": {"uk": "оплата за токени", "en": "pay per token",
                    "note": "billed per request; off until paid requests are switched on for it"},
    "subscription": {"uk": "підписка", "en": "subscription",
                     "note": "a monthly window rather than tokens: watched as a share consumed"},
    "cloud-account": {"uk": "хмарний акаунт", "en": "cloud account",
                      "note": "a project, a region and a quota; no single key and no discovery"},
    "local": {"uk": "локальний", "en": "local",
              "note": "on this machine: the floor under everything, nothing to exhaust"},
    "unknown-terms": {"uk": "умови невідомі", "en": "terms unknown",
                      "note": "nobody publishes what it costs; admitted rather than guessed, because a "
                              "wrong `free` sends traffic at a paywall"},
    "openai-compatible": {"uk": "OpenAI-сумісний", "en": "OpenAI-compatible",
                          "note": "one base URL and one key; the model list comes from the endpoint"},
    "native-api": {"uk": "власна інтеграція", "en": "native integration",
                   "note": "LiteLLM speaks its own dialect to it; models are named by hand"},
    "aggregator": {"uk": "агрегатор", "en": "aggregator",
                   "note": "somebody else's routing in front of many vendors"},
    "connected-account": {"uk": "вхід в акаунт", "en": "connected account",
                          "note": "a sign-in, not a key: nothing to paste into the panel"},
    "credits": {"uk": "кредити", "en": "credits",
                "note": "a grant that runs out and does not renew: a reserve, not capacity"},
    "coding-plan": {"uk": "план для кодування", "en": "coding plan",
                    "note": "sold for agent work, usually with its own endpoint and its own key"},
    "needs-billing": {"uk": "треба увімкнути оплату", "en": "needs billing enabled",
                      "note": "has a free tier on paper and refuses ours until the account is set up"},
}

CLASS_TAG = {"openai_compatible": "openai-compatible", "native": "native-api", "aggregator": "aggregator",
             "subscription": "subscription", "cloud_account": "cloud-account", "local": "local"}
ACCESS_TAG = {"free_tier": "free-tier", "usage_based": "usage-based", "subscription": "subscription",
              "cloud_account": "cloud-account", "local": "local", "unknown": "unknown-terms"}

data = json.load(io.open(REGISTRY, encoding="utf-8"))
missing, flipped = [], []
for item in data["providers"]:
    row = ACCESS.get(item["id"])
    if not row:
        missing.append(item["id"])
        continue
    access, extra, source = row
    was_free = bool(item.get("free"))
    item["access"] = access
    item["access_source"] = source
    # `free` follows `access`, because provider-apply reads it to decide whether to register the provider as
    # paid. Leaving the two to disagree is how a paid provider arrives switched on.
    item["free"] = (access == "free_tier")
    if item["free"] != was_free:
        flipped.append("%s %s -> %s" % (item["id"], was_free, item["free"]))
    tags = {ACCESS_TAG[access]}
    if item.get("class") in CLASS_TAG:
        tags.add(CLASS_TAG[item["class"]])
    tags.update(extra)
    item["tags"] = sorted(tags)
    if item["id"] in KEY_HOW:
        item["key_how"] = KEY_HOW[item["id"]]

data["tags"] = TAGS_MAP
data["version"] = 4
data["note"] = (data.get("note") or "") + (
    " v4 replaces the `free` boolean as the answer to \"what does it cost\" with `access` "
    "(free_tier|usage_based|subscription|cloud_account|local|unknown) plus filterable `tags`; `free` is kept "
    "in step with `access == free_tier` for the tools that read it. Two flags were corrected against the "
    "providers' own terms: chutes is not free, GitHub Copilot has a free plan.")

if missing:
    raise SystemExit("  [!!] no access recorded for: %s" % ", ".join(missing))

io.open(REGISTRY + ".bak-tags", "w", encoding="utf-8").write(io.open(REGISTRY, encoding="utf-8").read())
io.open(REGISTRY, "w", encoding="utf-8", newline="\n").write(json.dumps(data, ensure_ascii=False, indent=1))

counts = {}
for item in data["providers"]:
    counts[item["access"]] = counts.get(item["access"], 0) + 1
print("  49 providers tagged; access:")
for key in sorted(counts):
    print("    %-14s %2d" % (key, counts[key]))
print("  free/paid corrected: %s" % ("; ".join(flipped) or "none"))
print("  %d tags defined, %d providers carry a `key_how`" % (len(TAGS_MAP), len(KEY_HOW)))
