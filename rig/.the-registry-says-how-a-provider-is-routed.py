# -*- coding: utf-8 -*-
"""Every provider row records how it is actually routed, and the Codex row stops describing a road we built.

`rig-model-76`. The registry answered "what do I paste" for 49 providers and never "can LiteLLM reach this,
and how" - so nothing in it distinguished a native implementation from a generic `openai/` route pointed at
a base URL. Measured 2026-09-14 against LiteLLM's own data (the installed tree's `llms/` modules and the
`model_prices_and_context_window.json` map - 3 923 models, 130 provider names): 22 rows use a native prefix
that exists, 13 are generic and correctly so, 13 are generic while LiteLLM carries that vendor natively,
and 1 names a prefix that is ours rather than LiteLLM's.

Two things are written here.

**A derived pair of fields on every row.** `route` is `from_litellm` (a native LiteLLM provider), `custom`
(generic `openai/` + `api_base`, which is the right route when LiteLLM has no implementation) or `local`
(a prefix this rig invented - `opencode_go/`, `opencode_zen/` - where `config.yaml` in fact routes
`openai/` + `api_base`). `native` names the LiteLLM provider that exists when we ride generic anyway, so
whoever obtains a key can see the choice rather than rediscover it. `route_source` records that this was
derived from LiteLLM's model map rather than from the installed package's own enum, because the difference
matters and the task's acceptance asks for the stronger source: the patched `provider-audit` re-checks it
live on the gateway, and that is what should eventually overwrite these values.

**One row corrected outright.** `openai_codex` said: "sign in with the Codex CLI on the gateway host
(`codex login`)", prefix `openai/`, base `https://chatgpt.com/backend-api/codex` - inherited verbatim from
`free-claude-code/config/provider_catalog.py` and never measured here. The installed LiteLLM has a native
`chatgpt` provider (`llms/chatgpt/authenticator.py`, its own device-code flow, credentials at
`~/.config/litellm/chatgpt/auth.json`, refreshed by `grant_type=refresh_token`) with 14 priced models in
the map (`chatgpt/gpt-5.5`, `chatgpt/gpt-5.6-luna`, `chatgpt/gpt-5.6-sol`, …). So there is no CLI to
install and no token bridge to maintain, and that one unmeasured row had already produced a wrong
architectural conclusion in `rig-panel-75` before this was caught.

Nothing else is touched: the thirteen generic-where-native rows keep their route and gain the `native`
field only, because all thirteen are `installed: false` - there is no key to prove a switch with, and
flipping a prefix that cannot be tested is how a lane stops answering quietly.

Run anywhere the registry file is (this rig: `docs/providers-registry.json`, mirrored to
`devtools-stacks/litellm/providers-registry.json` and deployed as `/etc/litellm/providers-registry.json`).
Idempotent: running it twice changes nothing the second time.
"""
import io
import json
import os
import shutil
import sys
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGETS = [os.environ.get("PROVIDER_REGISTRY") or os.path.join(HERE, "docs", "providers-registry.json"),
           os.path.join(HERE, "devtools-stacks", "litellm", "providers-registry.json")]
MAP_URL = os.environ.get(
    "LITELLM_MODEL_MAP",
    "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json")
MAP_FILE = os.environ.get("LITELLM_MODEL_MAP_FILE")

# Prefixes this rig invented. `provider-audit` carries the same two under its own `LOCAL_PREFIXES`, with the
# reason: the subscription lanes are configured through `api_base` and behave like an OpenAI-compatible
# endpoint with a purse in front of them. Confirmed in config.yaml - every OpenCode block reads
# `model: openai/<name>` with `api_base: https://opencode.ai/zen/go/v1`.
LOCAL_PREFIXES = {"opencode_go/", "opencode_zen/"}

# Where our id for a vendor differs from LiteLLM's name for it. Only pairs confirmed against the map.
NATIVE_ALIAS = {
    "openai_codex": "chatgpt",
    "kimi": "moonshot",
    "kimi_code": "moonshot",
    "qwencloud": "dashscope",
    "qwencloud_coding": "dashscope",
    "lmstudio": "lm_studio",
    "featherless": "featherless_ai",
    "vercel": "vercel_ai_gateway",
    "ollama_cloud": "ollama",
}

CODEX_FIX = {
    "prefix": "chatgpt/",
    "api_base": None,
    "key_how": ("There is no key and no CLI. LiteLLM's own `chatgpt` provider performs GitHub-style OAuth "
                "device-code sign-in itself: it prints a URL and a one-time code, stores the credential on "
                "the gateway host under `~/.config/litellm/chatgpt/auth.json` (`CHATGPT_TOKEN_DIR`, "
                "`CHATGPT_AUTH_FILE` override it) and refreshes it afterwards with a refresh-token grant. "
                "An active ChatGPT plan on that account is what decides whether it answers."),
    "why": ("the ChatGPT plan as a lane, through LiteLLM's native `chatgpt` provider - a connected account "
            "rather than an API key, billed to the subscription rather than per token"),
    "from": ("free-claude-code/config/provider_catalog.py, corrected 2026-09-14 (rig-model-76): the "
             "inherited row routed `openai/` at https://chatgpt.com/backend-api/codex, around LiteLLM's "
             "own `chatgpt` provider"),
}


def provider_names():
    """Every `litellm_provider` value in LiteLLM's model map."""
    if MAP_FILE:
        data = json.load(io.open(MAP_FILE, encoding="utf-8"))
    else:
        with urllib.request.urlopen(MAP_URL, timeout=120) as response:
            data = json.loads(response.read().decode("utf-8"))
    names = set()
    for record in data.values():
        if isinstance(record, dict) and isinstance(record.get("litellm_provider"), str):
            names.add(record["litellm_provider"])
    return names


def annotate(item, known):
    """Returns True if this row changed."""
    before = json.dumps(item, sort_keys=True)
    prefix = item.get("prefix") or ""

    if item["id"] == "openai_codex":
        item.update(CODEX_FIX)
        prefix = item["prefix"]

    if prefix in LOCAL_PREFIXES:
        item["route"] = "local"
    elif prefix and prefix.rstrip("/") != "openai" and prefix.rstrip("/") in known:
        item["route"] = "from_litellm"
    elif prefix and prefix.rstrip("/") != "openai":
        # NOT "LiteLLM does not have this" - caught twice while building this: `huggingface` and
        # `lm_studio` are real provider modules (`llms/huggingface/`, `llms/lm_studio/`) with zero entries
        # in the model map, because both are variable-pricing aggregators with nothing to put a fixed
        # price on. The model map proves presence; it cannot prove absence. `provider-audit`'s live check
        # against the installed package's `provider_list` is the only source allowed to say "unsupported".
        item["route"] = "prefix_not_priced"
    else:
        item["route"] = "custom"

    if item["route"] == "custom":
        native = item["id"] if item["id"] in known else NATIVE_ALIAS.get(item["id"])
        if native and native in known:
            item["native"] = native
        else:
            item.pop("native", None)
    else:
        item.pop("native", None)

    item["route_source"] = ("derived 2026-09-14 from LiteLLM's model map; `provider-audit` re-checks it "
                            "against the installed package on the gateway")
    return json.dumps(item, sort_keys=True) != before


def main():
    known = provider_names()
    if not known:
        print("  the model map named no providers - refusing to write")
        return 1

    first = None
    for path in TARGETS:
        if not os.path.exists(path):
            print("  not here, skipped: %s" % path)
            continue
        data = json.load(io.open(path, encoding="utf-8"))
        changed = 0
        for item in data.get("providers") or []:
            if annotate(item, known):
                changed += 1
        if not changed:
            print("  already recorded: %s" % os.path.basename(path))
            continue
        backup = path + ".bak-routefield"
        if not os.path.exists(backup):
            shutil.copy2(path, backup)
        with io.open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=1, sort_keys=False)
            handle.write("\n")
        print("  %d rows recorded in %s" % (changed, path))
        if first is None:
            first = data

    if first:
        counts = {}
        for item in first["providers"]:
            counts[item["route"]] = counts.get(item["route"], 0) + 1
        print("  routes: " + ", ".join("%s %d" % pair for pair in sorted(counts.items())))
        riding = [item["id"] for item in first["providers"] if item.get("native")]
        print("  generic while LiteLLM has a native provider (%d): %s" % (len(riding), ", ".join(riding)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
