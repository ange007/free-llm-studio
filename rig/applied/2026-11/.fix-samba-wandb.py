# -*- coding: utf-8 -*-
"""Correct two access claims the user caught, and record LLM7's measured shape while it is fresh.

* **SambaNova** was `free_tier` on the strength of a "free developer tier" that its own documentation no
  longer describes - the link we carried, `docs.sambanova.ai/cloud/docs/get-started/rate-limits`, answers
  **404**, while `cloud.sambanova.ai/plans/pricing` answers 200 and prices plans per token. Reported by the
  user. So: `usage_based`, and the link points at the page that exists.
* **W&B Inference** was `free_tier` with a "monthly credit on a personal account" - which nobody here has
  verified. `docs.wandb.ai/guides/inference/` answers 200 but does not state an allowance we can route by,
  so the honest value is `unknown`: treated as paid, off, and asking a person to look. A wrong "free" is how
  a planner ends up throwing requests at a paywall.
* **LLM7** keeps `free_tier` - it is measured now, not assumed - and its `why` records the shape that
  matters: the limiter, the real request ceiling and what it is actually good for.

Checked before writing, because a dead documentation link is what started this:

    cloud.sambanova.ai/plans/pricing                   200
    docs.sambanova.ai/cloud/docs/get-started/rate-limits   404
    docs.wandb.ai/guides/inference/                    200
    docs.llm7.io/limits                                200
"""
import io
import json

REGISTRY = "/mnt/mega/free-llm/docs/providers-registry.json"
data = json.load(io.open(REGISTRY, encoding="utf-8"))

CHANGES = {
    "sambanova": {
        "access": "usage_based",
        "free": False,
        "limits_doc": "https://cloud.sambanova.ai/plans/pricing",
        "access_source": ("plans are priced per token: cloud.sambanova.ai/plans/pricing (200). The "
                          "rate-limits page we linked for a free developer tier answers 404 - reported by "
                          "the user, checked 2026-09-08"),
        "why": ("fast inference on open-weight models, priced per token. It was recorded here as having a "
                "free developer tier; that page is gone, so it is a paid reserve until somebody with an "
                "account says otherwise"),
        "tags": ["openai-compatible", "usage-based"],
    },
    "wandb": {
        "access": "unknown",
        "free": False,
        "limits_doc": "https://docs.wandb.ai/guides/inference/",
        "access_source": ("docs.wandb.ai/guides/inference/ (200) documents the API but states no allowance "
                          "we could route by; whether a personal account serves models without a card is "
                          "not written down anywhere we checked"),
        "why": ("hosted open-weight models behind a W&B account. We hold no key and the terms are not "
                "published in a form we can route by, so it stays off: one key and one probe would settle "
                "it in a minute"),
        "tags": ["openai-compatible", "unknown-terms", "credits"],
    },
    "llm7": {
        "access": "free_tier",
        "free": True,
        "limits_doc": "https://docs.llm7.io/limits",
        "access_source": ("docs.llm7.io/limits: 1,000,000 tokens and 40 requests a minute per 24 hours on a "
                          "free token - and measured to hold, 2026-09-08"),
        "why": ("free with a token, and now the primary of the `fast` lane plus a fallback in five chains. "
                "Measured 2026-09-08: of its 44 models only 3 answer on a free token (`usage_based_only` "
                "predicts the 402); `codestral-latest` answered a 30k-token question in 2.5s and both "
                "answers were exact; requests up to 30k are accepted and 60k is refused as a context "
                "window; the minute limit is enforced per second, so a burst reads as 429 and it is paced "
                "at 40 rpm rather than trusted to absorb one. `mistral-Nemo-Instruct-2407` is denied here: "
                "it refuses tools"),
        "tags": ["free-tier", "openai-compatible"],
    },
}

changed = []
for item in data["providers"]:
    fields = CHANGES.get(item["id"])
    if not fields:
        continue
    was = item.get("access")
    item.update(fields)
    changed.append("%s: %s -> %s" % (item["id"], was, item["access"]))

counts = {}
for item in data["providers"]:
    counts[item.get("access")] = counts.get(item.get("access"), 0) + 1

io.open(REGISTRY, "w", encoding="utf-8", newline="\n").write(json.dumps(data, ensure_ascii=False, indent=1))
print("  " + "; ".join(changed))
print("  access now: " + ", ".join("%s %d" % (key, counts[key]) for key in sorted(counts)))
