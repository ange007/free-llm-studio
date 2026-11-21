# -*- coding: utf-8 -*-
"""Write down what the turbo tier actually means at LLM7, because the name suggests otherwise.

Measured on 2026-09-08, one twelve-token call per turbo model with the free token:

    DeepSeek-V4-Flash-0731      usage_based_only=True    402 Insufficient balance
    gemma4:31b                  usage_based_only=True    402 Insufficient balance
    codestral-latest            usage_based_only=False   200 "ready"
    minimax-m2.7                usage_based_only=False   200
    mistral-Nemo-Instruct-2407  usage_based_only=False   200 "ready"

So `tier: turbo` is about speed and size, not about access: two of the five need a balance. The field that
predicts the 402 is `usage_based_only`, and it did so in five cases out of five - which is why discovery
filters on that and not on the tier.

The two behind the paywall are the ones worth wanting - 400k and 262k context - so the note says what
switching paid requests on would buy, rather than just recording a refusal.
"""
import io
import json

REGISTRY = "/mnt/mega/free-llm/docs/providers-registry.json"
DISCOVER = "/usr/local/bin/provider-discover"

data = json.load(io.open(REGISTRY, encoding="utf-8"))
for item in data.get("providers") or []:
    if item["id"] != "llm7":
        continue
    item["why"] = (
        "free with a token: 1,000,000 tokens and 40 requests a minute per 24 hours "
        "(docs.llm7.io/limits). Of its 44 models only **3** answer on that allowance - measured "
        "2026-09-08, five turbo models called one by one: `codestral-latest`, `minimax-m2.7` (180k, tools) "
        "and `mistral-Nemo-Instruct-2407` answered 200; `DeepSeek-V4-Flash-0731` (400k) and `gemma4:31b` "
        "(262k) answered 402 Insufficient balance. `tier: turbo` is about speed, not access - the field "
        "that predicts the 402 is `usage_based_only`, correct in 5 of 5. Switching paid requests on for "
        "this provider is what unlocks the two large-context ones"
    )
    print("  the registry records what turbo does and does not mean")
io.open(REGISTRY, "w", encoding="utf-8", newline="\n").write(json.dumps(data, ensure_ascii=False, indent=1))

# and the skip line names the tier, so the next reader sees the same distinction
text = io.open(DISCOVER, encoding="utf-8").read()
OLD = '''            say("  %-14s %d of its models need paid requests - not enrolled (%s)"
                % (item["id"], dropped, note))'''
NEW = '''            # Name the tiers too: at LLM7 two of the five `turbo` models need a balance, and a reader
            # who only sees a count will assume the tier decides access. It does not.
            tiers = sorted({str(row.get("tier")) for row in rows if row.get("tier")})
            say("  %-14s %d of its models need paid requests - not enrolled (%s)%s"
                % (item["id"], dropped, note,
                   ("; reachable tiers: " + ", ".join(tiers)) if tiers else ""))'''
if "Name the tiers too" in text:
    print("  the skip line already names the tiers")
else:
    if OLD not in text:
        print("  [!!] the skip line is not as expected - left alone")
    else:
        import ast
        text = text.replace(OLD, NEW, 1)
        ast.parse(text)
        io.open(DISCOVER, "w", encoding="utf-8", newline="\n").write(text)
        print("  the skip line names the reachable tiers")
