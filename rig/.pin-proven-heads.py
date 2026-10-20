# -*- coding: utf-8 -*-
"""Pin the agent lanes to the one route measured to work at the size the rooms actually send.

`model-plan --verify` makes a real call per choice, and it still chose two routes that die under load:

    reasoning  groq/openai/gpt-oss-120b   -> dead, HTTP 429 at 25k with tools
    plan       gemini/gemini-3.7-flash    -> dead, HTTP 429 at 25k with tools
    code       groq/openai/gpt-oss-120b   -> ok
    review     nvidia_nim/nemotron-3-super-120b-a12b -> ok, 6.4 s

The verification probe is a one-line question. The guards audit measured the gap that makes this inevitable:
the rooms' median request is **48,657 prompt tokens**, `model-guard`'s rotation probe is 8,000, and
`model-probe`'s is a single sentence. A route that answers a sentence and 429s at 48k passes every check we
have.

Until the probe sizes match the work, the honest thing is to hold the lanes on the route that is measured at
that size by real traffic rather than by a probe:

    nvidia_nim/nvidia/nemotron-3-super-120b-a12b
      822 answers in 7 days at a mean 40,090 input / 190 output tokens
      health 0.82 (yield), blame 0.26
      measured `ok` with a tool call at 25k in today's guard sweep, four times

The pins carry tomorrow's date, so the nightly re-plan revisits the decision with fresh evidence rather than
inheriting it. And because `pinned_head` now runs the pin through the tier's own gates and refuses an
`agent_unfit` model, a pin can no longer admit something the planner would have rejected.
"""
import io

import yaml

POLICY = "/etc/litellm/providers.yaml"
CONFIG = "/etc/litellm/config.yaml"

config = yaml.safe_load(io.open(CONFIG, encoding="utf-8").read()) or {}
want = "nvidia_nim/nvidia/nemotron-3-super-120b-a12b"

# The pin names a deployment, so find the standalone entry that serves it - not a tier alias, which the
# planner rewrites.
names = []
for item in config.get("model_list") or []:
    params = item.get("litellm_params") or {}
    if str(params.get("model")) == want:
        name = str(item.get("model_name"))
        if not any(name.startswith(lane) for lane in ("code", "plan", "review", "reasoning", "fast",
                                                      "bulk")):
            names.append(name)
if not names:
    raise SystemExit("  no standalone deployment serves %s - nothing to pin to" % want)
deployment = sorted(names)[0]
print("  pinning to the standalone deployment `%s` (%s)" % (deployment, want))

policy = yaml.safe_load(io.open(POLICY, encoding="utf-8").read()) or {}
before = yaml.safe_dump(policy, allow_unicode=True, sort_keys=False)
pins = policy.setdefault("pin_head", {})
for lane in ("code", "reasoning", "plan"):
    pins[lane] = {"model": deployment, "until": "2026-09-09",
                  "why": ("measured at the rooms' own request size: 822 answers in 7 days at ~40k input, "
                          "and ok with a tool call at 25k in today's sweep. The verification probe is one "
                          "sentence, so it keeps choosing routes that 429 under load")}
policy["pin_head"] = pins

text = yaml.safe_dump(policy, allow_unicode=True, sort_keys=False, width=100)
yaml.safe_load(text)
io.open(POLICY + ".bak-pinproven", "w", encoding="utf-8").write(before)
io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text)
print("  pinned: %s -> %s until 2026-09-09" % (", ".join(sorted(pins)), deployment))
