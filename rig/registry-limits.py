# -*- coding: utf-8 -*-
"""Give every provider its real limits, because they are not the same shape and the blanks were guesses.

What the policy actually distinguishes - and what the panel has to show separately, or a number means
nothing:

    capacity              requests a day the provider **gives** us (google 14400, nim 57600, groq 1000)
    provider_request_cap  requests a day **we allow** it, which is how a free tier survives past lunchtime
    provider_rpm          requests a minute (nim 40, groq 30 - and blank everywhere else)
    provider_tpm          tokens a minute (groq 6000 - blank everywhere else)
    paid + max_step_cost  whether money may be spent at all, and the ceiling per step

Before this, `caps` in the registry carried one generic default for all twenty providers. So the form offered
`20 rpm / 200k tpm / 200 a day` to a provider that documents 30 requests a minute and one that documents
none, with no way to tell which number came from a document and which from a shrug.

Each entry below has a `source`: `documented` where the provider publishes it, `measured` where we found it
ourselves, `conservative` where nobody says and a small number is the safe opening bid. Paid providers get a
daily money ceiling instead of a token allowance, because that is the limit that matters when the meter runs.
"""
import io
import json

REGISTRY = "/mnt/mega/free-llm-studio/docs/providers-registry.json"

# provider id -> its limits, with where each number came from
LIMITS = {
    "nvidia_nim": {"rpm": 40, "tpm": None, "day": 57600, "our_day": 20000,
                   "source": "documented: 40 requests a minute; the daily figure is what we have observed"},
    "openrouter": {"rpm": 20, "tpm": None, "day": 1000, "our_day": 800,
                   "source": "documented: 1000 free requests a day with credits on the account, 20/min"},
    "google": {"rpm": 15, "tpm": 250000, "day": 14400, "our_day": 4000,
               "source": "documented per model on the free tier; 250k tokens a minute is the binding one"},
    "mistral": {"rpm": 30, "tpm": 500000, "day": 2000, "our_day": 1500,
                "source": "documented free experimentation tier"},
    "groq": {"rpm": 30, "tpm": 6000, "day": 1000, "our_day": 800,
             "source": "documented per model; the token-a-minute figure is the one that bites"},
    "ollama": {"rpm": None, "tpm": None, "day": 1000000, "our_day": None,
               "source": "local: nothing to exhaust, and the only provider that answers when the rest are out"},
    "lmstudio": {"rpm": None, "tpm": None, "day": 1000000, "our_day": None,
                 "source": "local, same as ollama"},
    "cerebras": {"rpm": 30, "tpm": 60000, "day": 14400, "our_day": 2000,
                 "source": "documented free tier: 30 requests and 60k tokens a minute, 14.4k requests a day"},
    "sambanova": {"rpm": 20, "tpm": None, "day": 1000, "our_day": 800,
                  "source": "documented free tier, per model"},
    "cloudflare": {"rpm": None, "tpm": None, "day": 10000, "our_day": 5000,
                   "source": "documented in neurons a day, not requests; the number here is an estimate of "
                             "requests it buys and needs re-measuring once used"},
    "llm7": {"rpm": 10, "tpm": None, "day": 200, "our_day": 150,
             "source": "conservative: nothing published, and nothing is expected of it beyond `bulk`"},
    "chutes": {"rpm": 10, "tpm": None, "day": 200, "our_day": 150,
               "source": "conservative: no published free-tier numbers"},
    # Paid: the limit that matters is money, not tokens.
    "opencode": {"rpm": None, "tpm": None, "day": None, "our_day": None, "usd_day": 1.0,
                 "source": "a subscription window watched by opencode-usage; the lane is disabled at 85% "
                           "of the window rather than on a refusal"},
    "nebius": {"rpm": 20, "tpm": None, "day": None, "our_day": 200, "usd_day": 0.5,
               "source": "credits: a daily money ceiling is the real limit"},
    "wandb": {"rpm": 20, "tpm": None, "day": None, "our_day": 200, "usd_day": 0.5,
              "source": "credits, same shape as nebius"},
    "together": {"rpm": 20, "tpm": None, "day": None, "our_day": 200, "usd_day": 0.5,
                 "source": "paid per token; a few endpoints are free but not reliably"},
    "deepinfra": {"rpm": 20, "tpm": None, "day": None, "our_day": 200, "usd_day": 0.5,
                  "source": "trial credits, then paid per token"},
    "siliconflow": {"rpm": 20, "tpm": None, "day": None, "our_day": 200, "usd_day": 0.5,
                    "source": "credits"},
    "novita": {"rpm": 20, "tpm": None, "day": None, "our_day": 200, "usd_day": 0.5,
               "source": "credits"},
    "featherless": {"rpm": 20, "tpm": None, "day": None, "our_day": 500, "usd_day": 0.5,
                    "source": "a flat subscription: interesting only if the flat rate holds under a room"},
}

CAPS = {
    "note": "What the panel offers per provider, and what each number means in the policy. They are four "
            "different limits and one of them is money - showing them as one field was the reason the form "
            "offered the same numbers to a provider that documents 30 requests a minute and one that "
            "documents none.",
    "provider_rpm": {"key": "provider_rpm", "uk": "запитів/хв", "en": "requests/min",
                     "why": "requests a minute. Blank where the provider publishes none; a free tier that "
                            "answers three of our steps a minute is a fallback, not a primary.",
                     "min": 1, "max": 600},
    "provider_tpm": {"key": "provider_tpm", "uk": "токенів/хв", "en": "tokens/min",
                     "why": "tokens a minute - the limit that actually bites, because one agent step weighs "
                            "40-90k. Google gives 250k/min: three steps and the cycle stalls.",
                     "min": 1000, "max": 20000000},
    "provider_request_cap": {"key": "provider_request_cap", "uk": "запитів/добу (наша межа)",
                             "en": "requests/day (our ceiling)",
                             "why": "how many requests a day WE allow it, which is what stops a free tier "
                                    "being spent by lunchtime. Lower than what the provider gives.",
                             "min": 10, "max": 100000},
    "capacity": {"key": "capacity", "uk": "запитів/добу (дає провайдер)",
                 "en": "requests/day (the provider gives)",
                 "why": "what the provider itself allows. The planner uses it to decide who may lead a "
                        "tier: a 50-requests-a-day service is a fallback, not a foundation.",
                 "min": 10, "max": 10000000},
    "usd_day": {"key": "usd_day", "uk": "$/добу (платні запити)", "en": "$/day (paid requests)",
                "why": "only for a provider with paid requests switched on: the money ceiling for a day. "
                       "Free providers ignore it.",
                "min": 0, "max": 100, "paid_only": True},
}

data = json.load(io.open(REGISTRY, encoding="utf-8"))
data["caps"] = CAPS
touched = 0
for item in data.get("providers") or []:
    limits = LIMITS.get(item["id"])
    if not limits:
        continue
    item["limits"] = {key: value for key, value in limits.items() if value is not None or key == "source"}
    touched += 1

io.open(REGISTRY, "w", encoding="utf-8", newline="\n").write(json.dumps(data, ensure_ascii=False, indent=1))
print("  limits written for %d of %d providers" % (touched, len(data.get("providers") or [])))
missing = [item["id"] for item in data["providers"] if not item.get("limits")]
print("  without limits: %s" % (", ".join(missing) or "none"))
print("  caps the panel will show: %s" % ", ".join(key for key in CAPS if key != "note"))
