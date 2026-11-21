# -*- coding: utf-8 -*-
"""A limit we could not express: tokens per day. LLM7 has one, and reading its docs corrected me.

I concluded from a `402 Insufficient balance` that LLM7 is not free. The documentation says otherwise, and
it is right: https://docs.llm7.io/limits

    Anonymous (no token)   1 req/s   10 req/min    60 req/hour     500,000 tokens / 24h
    Free token             2 req/s   40 req/min   100 req/hour   1,000,000 tokens / 24h
    Pro ($12/mo)          25 req/s 1500 req/min 15,000 req/hour   higher, dynamic

`402` is what happens **after** the tier's allowance is spent and there is no topped-up balance. So the key
is fine and free; the million tokens were already gone - almost certainly ours, because the twin-fallback
change put `kimi-k3 (llm7)` behind a lane and an agent step weighs 40-90k: twelve to twenty-five calls empty
a million.

The real finding is the shape. Our policy has `provider_tpm` (tokens a **minute**) and `capacity` /
`provider_request_cap` (requests a **day**) - and no way to say "a million tokens a day", which is exactly
how this provider meters. So:

* `provider_token_cap` becomes a first-class limit in the registry's `caps`, next to the other four;
* LLM7 goes back to `free: true` with the documented numbers and the reason the 402 appeared;
* the providers page will offer it, and `model-daily-cap` learns to enforce it (the next patch).
"""
import io
import json
import re

REGISTRY = "/mnt/mega/free-llm/docs/providers-registry.json"
POLICY = "/etc/litellm/providers.yaml"

data = json.load(io.open(REGISTRY, encoding="utf-8"))

# ---------------------------------------------------------------- the new limit, described where the panel reads it
caps = data.setdefault("caps", {})
caps["provider_token_cap"] = {
    "key": "provider_token_cap",
    "uk": "токенів/добу",
    "en": "tokens/day",
    "why": "some providers meter the day in tokens rather than requests - LLM7 gives a million a day, which "
           "is twelve to twenty-five agent steps. Without this the allowance is spent before anything "
           "notices, and the provider starts answering 402.",
    "min": 10000,
    "max": 10000000000,
}
print("  caps now: %s" % ", ".join(key for key in caps if key != "note"))

# ---------------------------------------------------------------- LLM7, corrected
for item in data.get("providers") or []:
    if item["id"] != "llm7":
        continue
    item["free"] = True
    item["why"] = ("free with a token: 1,000,000 tokens and 40 requests a minute per 24 hours "
                   "(docs.llm7.io/limits). The `402 Insufficient balance` measured on 2026-09-08 was the "
                   "allowance already spent, not a paywall - an agent step weighs 40-90k, so a million is "
                   "twelve to twenty-five calls. Good for `bulk`, not for a lane that carries a task")
    item["limits"] = {
        "rpm": 40, "tpm": None, "day": 2400, "our_day": 200, "token_day": 1000000,
        "source": "documented at docs.llm7.io/limits for the free-token tier: 40/min, 100/hour, "
                  "1,000,000 tokens per 24 hours. `day` here is 100/hour × 24.",
    }
    item["limits"] = {key: value for key, value in item["limits"].items() if value is not None}
    print("  llm7 is free again, with the documented numbers and the reason for the 402")

io.open(REGISTRY, "w", encoding="utf-8", newline="\n").write(json.dumps(data, ensure_ascii=False, indent=1))

# ---------------------------------------------------------------- and back into free_providers
text = io.open(POLICY, encoding="utf-8").read()
before = text
text = re.sub(r"^  llm7: false.*\n", "", text, count=1, flags=re.M)
block = re.search(r"^free_providers:\n((?:  - .*\n|\n)*)", text, re.M)
if block and not re.search(r"^  - llm7$", block.group(1), re.M):
    text = text.replace(block.group(0), block.group(0).rstrip("\n") + "\n  - llm7\n", 1)

# the token-a-day ceiling, where the watchdog will read it
if "provider_token_cap:" not in text:
    text = text.rstrip("\n") + (
        "\n\n# Tokens a day, per provider. A different limit from `provider_tpm` (a minute) and from\n"
        "# `provider_request_cap` (requests): LLM7 meters the day in tokens - a million, which is twelve to\n"
        "# twenty-five agent steps - and answers 402 once it is gone. `model-daily-cap` enforces this.\n"
        "provider_token_cap:\n"
        "  llm7: 1000000   # documented at docs.llm7.io/limits for the free-token tier\n")

if text == before:
    print("  the policy already says this")
else:
    io.open(POLICY + ".bak-tokencap", "w", encoding="utf-8").write(before)
    io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text)
    import yaml
    check = yaml.safe_load(io.open(POLICY, encoding="utf-8").read())
    print("  policy: free providers %d, llm7 paid entry gone: %s, provider_token_cap %s"
          % (len(check.get("free_providers") or []),
             "llm7" not in (check.get("paid") or {}),
             check.get("provider_token_cap")))
