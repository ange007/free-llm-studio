# -*- coding: utf-8 -*-
"""Bring the rest of free-claude-code's providers into our registry, grouped by how they are paid for.

Their `config/provider_catalog.py` carries 51 providers; we had 20. The 27 added here are the ones with a
reachable endpoint and a key that a person can obtain - base URLs and environment variable names taken from
that catalogue, so a key issued for their launcher works here unchanged.

What the upstream catalogue does **not** carry is any statement about allowances: no free tier, no rate, no
price. So none of these arrives as free capacity. Each one is written with

  * `free: false` - so the planner will not route to it before somebody switches paid requests on;
  * a `limits.source` that says where the numbers come from, and says so plainly when the number is ours
    rather than the provider's ("not documented ... our own ceiling until measured");
  * `installed: false` - it appears on the providers page as "not added" until a key arrives.

The classes matter more than the count, because they decide what the panel can do with each one:

    openai_compatible   base URL + key, `/models` lists the catalogue     discoverable
    aggregator          somebody else's routing in front of many models   discoverable
    subscription        a coding plan or a connected account, not tokens   not discoverable
    cloud_account       needs a project, a region and an IAM role         not discoverable, new class here
    local               on this machine, nothing to spend

`cloud_account` is new: Azure, Vertex and Bedrock cannot be reached with one key and one base URL, and
listing them as `openai_compatible` would have discovery ask a URL that does not exist and record a failure
against a provider that was never misconfigured.

Two base URLs upstream disagrees with ours; both variants answered (401 without a key, so both routes are
alive) on 2026-09-08, so ours stay and the alternate is recorded next to them:

    together    api.together.xyz/v1  (ours)  vs  api.together.ai/v1
    nebius      api.studio.nebius.com/v1     vs  api.tokenfactory.nebius.com/v1   <- the Token Factory rename
    novita      api.novita.ai/v3/openai      vs  api.novita.ai/openai/v1   both 200, 156 models each
"""
import io
import json

REGISTRY = "/mnt/mega/free-llm/docs/providers-registry.json"

# Written once here rather than as 27 near-identical dictionaries: the shape is the same for all of them and
# the differences are exactly these columns.
#     id, name, env, prefix, api_base, class, why, limits, key_url
NEW = [
    # ---- usage-based direct APIs: a token price, no standing allowance
    ("deepseek", "DeepSeek", "DEEPSEEK_API_KEY", "deepseek/", "https://api.deepseek.com",
     "openai_compatible", "https://api-docs.deepseek.com/quick_start/pricing",
     "pay per token, with an off-peak discount published as a table; worth having as a cheap reserve for the "
     "reasoning lane, never as a first choice while a free route answers",
     {"rpm": 20, "usd_day": 0.25}, "https://platform.deepseek.com/api_keys"),
    ("xai", "xAI (Grok)", "XAI_API_KEY", "xai/", "https://api.x.ai/v1",
     "openai_compatible", "https://docs.x.ai/docs/models",
     "pay per token; grok models score well on our quality index, so this is the paid route worth having for "
     "the plan lane when the free heads are all throttled",
     {"rpm": 20, "usd_day": 0.25}, "https://console.x.ai"),
    ("fireworks", "Fireworks AI", "FIREWORKS_API_KEY", "fireworks_ai/",
     "https://api.fireworks.ai/inference/v1", "openai_compatible", "https://fireworks.ai/pricing",
     "pay per token on open-weight models we already rate; a trial credit is granted on sign-up, which makes "
     "it a short reserve rather than capacity",
     {"rpm": 30, "usd_day": 0.25}, "https://fireworks.ai/account/api-keys"),
    ("minimax", "MiniMax", "MINIMAX_API_KEY", "openai/", "https://api.minimax.io/v1",
     "openai_compatible", "https://platform.minimax.io/docs",
     "the provider behind minimax-m2.7, which LLM7 lists but keeps behind its paywall: the same model direct, "
     "at its own price, with a 200k window",
     {"rpm": 20, "usd_day": 0.25}, "https://platform.minimax.io/user-center/basic-information"),
    ("kimi", "Kimi (Moonshot)", "KIMI_API_KEY", "openai/", "https://api.moonshot.ai/v1",
     "openai_compatible", "https://platform.moonshot.ai/docs/pricing",
     "kimi-k2/k3 direct from Moonshot rather than through an aggregator, which is what our policy denies on "
     "two providers at once; a direct route is measurable on its own",
     {"rpm": 20, "usd_day": 0.25}, "https://platform.moonshot.ai/console/api-keys"),
    ("zai_api", "Z.ai API", "ZAI_API_KEY", "openai/", "https://api.z.ai/api/paas/v4",
     "openai_compatible", "https://docs.z.ai/guides/overview/pricing",
     "GLM models per token. The same key also opens the coding plan (`zai` below); this entry is the one that "
     "bills per request",
     {"rpm": 20, "usd_day": 0.25}, "https://z.ai/manage-apikey/apikey-list"),
    ("codestral", "Mistral Codestral", "CODESTRAL_API_KEY", "codestral/",
     "https://codestral.mistral.ai/v1", "openai_compatible", "https://docs.mistral.ai/deployment/codestral/",
     "codestral on its own endpoint with its own key and its own allowance, separate from the Mistral "
     "platform key we already hold - so it is capacity we do not have today, for the code lane specifically",
     {"rpm": 30, "our_day": 200}, "https://console.mistral.ai/codestral"),
    ("cohere", "Cohere", "COHERE_API_KEY", "cohere/", "https://api.cohere.ai/compatibility/v1",
     "openai_compatible", "https://docs.cohere.com/docs/rate-limits",
     "a trial key is rate-limited rather than billed, which makes it real free capacity - small, and their "
     "docs page is the only place the numbers are stated, so read it before trusting the ones here",
     {"rpm": 20, "our_day": 100, "source": "trial keys are rate-limited, not billed: docs.cohere.com/docs/rate-limits"},
     "https://dashboard.cohere.com/api-keys"),
    ("ollama_cloud", "Ollama Cloud", "OLLAMA_API_KEY", "openai/", "https://ollama.com/v1",
     "openai_compatible", "https://docs.ollama.com/cloud",
     "the same model names as our local Ollama, run on their hardware: the one provider where a route can be "
     "moved between local and remote without renaming anything",
     {"rpm": 10, "our_day": 100}, "https://ollama.com/settings/keys"),

    # ---- aggregators: somebody else's routing in front of many models
    ("vercel", "Vercel AI Gateway", "AI_GATEWAY_API_KEY", "openai/", "https://ai-gateway.vercel.sh/v1",
     "aggregator", "https://vercel.com/docs/ai-gateway",
     "one key in front of most of the vendors we hold separately, with a credit grant on sign-up; useful as "
     "an emergency route when several of our own keys are spent at once",
     {"rpm": 20, "usd_day": 0.25}, "https://vercel.com/dashboard/ai-gateway"),
    ("zenmux", "ZenMux", "ZENMUX_API_KEY", "openai/", "https://zenmux.ai/api/v1",
     "aggregator", "https://docs.zenmux.ai",
     "an OpenRouter-shaped gateway; worth having because our OpenRouter free basket is the single most "
     "contended thing we route to",
     {"rpm": 20, "usd_day": 0.25}, "https://zenmux.ai/settings/keys"),
    ("tokenrouter", "TokenRouter", "TOKENROUTER_API_KEY", "openai/", "https://api.tokenrouter.com/v1",
     "aggregator", "https://tokenrouter.com",
     "another chat-completions gateway from the upstream catalogue; kept for the same reason as ZenMux - "
     "spread, so that one provider's bad hour is not our bad hour",
     {"rpm": 20, "usd_day": 0.25}, "https://tokenrouter.com"),
    ("nararoute", "NaraRoute", "NARAROUTE_API_KEY", "openai/", "https://router.bynara.id/v1",
     "aggregator", "https://router.bynara.id",
     "a chat-completions gateway; nothing is documented about its allowance, so it stays off until a key "
     "exists and one probe says what it answers",
     {"rpm": 10, "usd_day": 0.25}, "https://router.bynara.id"),
    ("agnes", "Agnes AI", "AGNES_API_KEY", "openai/", "https://apihub.agnes-ai.com/v1",
     "aggregator", "https://agnes-ai.com",
     "an API hub in front of several vendors; same treatment as the other undocumented gateways",
     {"rpm": 10, "usd_day": 0.25}, "https://agnes-ai.com"),
    ("huggingface", "Hugging Face Router", "HUGGINGFACE_API_KEY", "huggingface/",
     "https://router.huggingface.co/v1", "aggregator", "https://huggingface.co/docs/inference-providers",
     "one token in front of a dozen inference providers, with a small monthly credit on a free account and "
     "more on PRO; the credit is the limit, so it is a reserve rather than a lane",
     {"rpm": 20, "usd_day": 0.1}, "https://huggingface.co/settings/tokens"),
    ("kilo", "Kilo.ai", "KILO_API_KEY", "openai/", "https://api.kilo.ai/api/gateway",
     "aggregator", "https://kilocode.ai/docs",
     "the gateway behind the Kilo Code editor extension; reachable with a plain key, which is why it is here "
     "rather than under the subscriptions",
     {"rpm": 20, "usd_day": 0.25}, "https://app.kilocode.ai/profile"),
    ("cline_pass", "ClinePass", "CLINE_API_KEY", "openai/", "https://api.cline.bot/api/v1",
     "aggregator", "https://docs.cline.bot",
     "Cline's own gateway; some models are served without a balance and the rest are billed, so discovery "
     "must read its listing before anything is routed here",
     {"rpm": 20, "usd_day": 0.25}, "https://app.cline.bot/account"),

    # ---- subscriptions and connected accounts: a plan, not a token price
    ("zai", "Z.ai Coding Plan", "ZAI_API_KEY", "openai/", "https://api.z.ai/api/coding/paas/v4",
     "subscription", "https://docs.z.ai/devpack/overview",
     "a monthly coding plan rather than tokens: the same shape as our OpenCode purse, so it belongs to the "
     "same guard - disabled at a share of the window rather than on a refusal",
     {"source": "a plan window, not a rate: watch the share consumed, not the request count"},
     "https://z.ai/manage-apikey/apikey-list"),
    ("kimi_code", "Kimi Code", "KIMI_CODE_API_KEY", "openai/", "https://api.kimi.com/coding/v1",
     "subscription", "https://platform.moonshot.ai/docs",
     "Moonshot's coding plan on its own endpoint; distinct from the per-token `kimi` entry, and the key is a "
     "different one",
     {"source": "a plan window, not a rate"}, "https://www.kimi.com/coding"),
    ("qwencloud_coding", "QwenCloud Coding Plan", "QWENCLOUD_CODING_API_KEY", "openai/",
     "https://coding-intl.dashscope.aliyuncs.com/v1", "subscription", "https://help.aliyun.com/zh/model-studio/",
     "Alibaba's coding plan for the qwen3 coder models, which our catalogue rates well for the code lane",
     {"source": "a plan window, not a rate"}, "https://bailian.console.aliyun.com"),
    ("qwencloud", "QwenCloud Token Plan", "QWENCLOUD_API_KEY", "openai/",
     "https://token-plan.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1", "subscription",
     "https://help.aliyun.com/zh/model-studio/",
     "the token-bucket variant of the same plan: a pool bought in advance rather than a monthly window",
     {"source": "a pool bought in advance; the balance is the limit"}, "https://bailian.console.aliyun.com"),
    ("wafer", "Wafer Pass", "WAFER_API_KEY", "openai/", "https://pass.wafer.ai/v1",
     "subscription", "https://www.wafer.ai/pass",
     "a pass in front of several vendors; nothing is documented about what the pass includes, so it stays "
     "off until a key exists",
     {"source": "a pass, not a rate; undocumented until measured"}, "https://www.wafer.ai/pass"),
    ("poolside", "Poolside AI", "POOLSIDE_API_KEY", "openai/", "https://inference.poolside.ai/v1",
     "subscription", "https://poolside.ai",
     "an enterprise agreement rather than a sign-up; here for completeness, because the endpoint is "
     "OpenAI-shaped and a key would work unchanged",
     {"source": "an enterprise agreement; no public allowance"}, "https://poolside.ai"),
    ("github_copilot", "GitHub Copilot", None, "github_copilot/", "https://api.githubcopilot.com",
     "subscription", "https://docs.github.com/en/copilot",
     "a connected account, not a key: the device flow signs in and the plan decides what answers. Our own "
     "editor subscription is already paid for, which makes this the cheapest paid capacity we could add",
     {"source": "a seat, not a rate: the plan's own premium-request counter is the limit"},
     "https://github.com/settings/copilot"),
    ("openai_codex", "OpenAI Codex (ChatGPT plan)", None, "openai/",
     "https://chatgpt.com/backend-api/codex", "subscription", "https://developers.openai.com/codex",
     "the ChatGPT plan reached through the Codex endpoint - a connected account rather than an API key, and "
     "billed to the subscription rather than per token",
     {"source": "a plan window, not a rate"}, "https://chatgpt.com"),

    # ---- cloud accounts: a project, a region and a role, not a base URL
    ("azure_openai", "Azure OpenAI", "AZURE_OPENAI_API_KEY", "azure/", None,
     "cloud_account", "https://learn.microsoft.com/azure/ai-foundry/openai/quotas-limits",
     "a deployment name per model and a per-region quota; there is no single base URL to discover, which is "
     "why it is a class of its own here",
     {"source": "per-region quota granted to the subscription, in tokens per minute"},
     "https://portal.azure.com"),
    ("vertex", "Google Vertex AI", None, "vertex_ai/", None,
     "cloud_account", "https://cloud.google.com/vertex-ai/generative-ai/docs/quotas",
     "the same gemini models as our `google` entry, billed to a GCP project with service-account credentials "
     "instead of a key - worth having only if the free Gemini allowance stops being enough",
     {"source": "per-project quota, in requests per minute per region"}, "https://console.cloud.google.com"),
    ("bedrock", "Amazon Bedrock", "AWS_BEARER_TOKEN_BEDROCK", "bedrock/", None,
     "cloud_account", "https://docs.aws.amazon.com/bedrock/latest/userguide/quotas.html",
     "model access is requested per model per region and billed to the account; the bearer-token form is the "
     "one shape of it that needs no SDK credentials chain",
     {"source": "per-model, per-region service quota"}, "https://console.aws.amazon.com/bedrock"),

    # ---- local
    ("llamacpp", "llama.cpp server", "LLAMACPP_BASE_URL", "openai/", "http://127.0.0.1:8080/v1",
     "local", "https://github.com/ggml-org/llama.cpp/tree/master/tools/server",
     "the second local shape after Ollama: one process, one gguf, an OpenAI-compatible endpoint. Nothing to "
     "spend, so it is the floor under everything - the route that still answers when every allowance is out",
     {"source": "no allowance to exhaust"}, None),
]

CLASS_CLOUD = {
    "uk": "хмарний акаунт",
    "en": "cloud account",
    "needs_key": True,
    "discoverable": False,
    "limits": "quota",
    # Discovery must not try: there is no single base URL, and a failure recorded against one of these would
    # say "provider broken" when the truth is "no project configured".
    "note": "a project, a region and a role rather than a base URL and a key: the model list comes from the "
            "cloud console, and the allowance is a quota granted to the account, so neither discovery nor a "
            "probe can say anything useful until it is deployed",
}

data = json.load(io.open(REGISTRY, encoding="utf-8"))
have = {item["id"] for item in data["providers"]}

added = 0
for (pid, name, env, prefix, base, klass, doc, why, limits, key_url) in NEW:
    if pid in have:
        continue
    entry = {
        "id": pid,
        "name": name,
        "env": [env] if env else [],
        "prefix": prefix,
        "api_base": base,
        "free": False,
        "installed": False,
        "limits_doc": doc,
        "why": why,
        "allowance": pid,
        "class": klass,
        "limits": dict(limits),
        "from": "free-claude-code/config/provider_catalog.py",
    }
    if key_url:
        entry["key_url"] = key_url
    if not env:
        # A connected account has no key to paste; the panel must offer a sign-in, not a text box.
        entry["secret"] = False
        entry["auth"] = "connected_account"
    entry["limits"].setdefault(
        "source",
        "not documented by the provider or upstream; these are our own ceilings until one measured window "
        "says otherwise")
    data["providers"].append(entry)
    added += 1

data.setdefault("classes", {}).setdefault("cloud_account", CLASS_CLOUD)

# The two disagreements worth recording: both routes answered, so ours stay and the alternate is named.
ALT = {
    "together": ("https://api.together.ai/v1", "upstream uses api.together.ai; both answered 401 without a "
                 "key on 2026-09-08, so both routes are alive"),
    "nebius": ("https://api.tokenfactory.nebius.com/v1", "the Token Factory rename: upstream uses "
               "api.tokenfactory.nebius.com, ours is the studio host; both answered 401 on 2026-09-08"),
    "novita": ("https://api.novita.ai/openai/v1", "upstream uses /openai/v1, ours /v3/openai; both answered "
               "200 with 156 models on 2026-09-08"),
}
for item in data["providers"]:
    if item["id"] in ALT and "api_base_alt" not in item:
        item["api_base_alt"], item["api_base_alt_note"] = ALT[item["id"]]

data["version"] = 3
data["note"] = (data.get("note") or "") + (
    " v3 adds the 27 providers of free-claude-code's catalogue we did not have, grouped by how they are paid "
    "for. None of them arrives as free capacity: upstream documents no allowances, so each carries "
    "`free: false`, our own ceiling, and a `limits.source` that says whose number it is.")

io.open(REGISTRY + ".bak-upstream", "w", encoding="utf-8").write(
    io.open(REGISTRY, encoding="utf-8").read())
io.open(REGISTRY, "w", encoding="utf-8", newline="\n").write(
    json.dumps(data, ensure_ascii=False, indent=1))

by_class = {}
for item in data["providers"]:
    by_class.setdefault(item.get("class"), []).append(item["id"])
print("  added %d, registry now holds %d providers" % (added, len(data["providers"])))
for klass in sorted(by_class):
    print("    %-18s %2d  %s" % (klass, len(by_class[klass]), " ".join(sorted(by_class[klass]))))
