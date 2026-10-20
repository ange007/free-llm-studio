# -*- coding: utf-8 -*-
"""Produce the policy a stranger starts from, out of the one this rig actually runs.

The installer stopped at `no policy to start from`, and rightly: the live `providers.yaml` is excluded from
the core build because it is state - twenty-three denies with our dates, our pins, our purse. But a reader
needs a starting point, and it should be **our structure with our conclusions and without our measurements**.

What travels:

* the tiers, their quality floors and their wants - the shape of the whole idea;
* the capacity rules: per-provider rpm/tpm/request caps, `chain_depth`, `min_tool_rate`, `primary_share`,
  everything that decides who may lead a tier;
* `agent_unfit` - two entries, both hard-won: a model that answers a probe perfectly and abandons tasks, and
  one that answers 200 with tokens that are not text. That knowledge is worth more than the models it names;
* `free_providers` and `paid`, with every paid provider **off**.

What does not: the deny list (our dates, our failures - a reader's providers will fail differently),
`pin_head` (ours), and the purse (money).

    python3 rig/make-example-policy.py [live policy] [output]
"""
import io
import sys

import yaml

LIVE = sys.argv[1] if len(sys.argv) > 1 else "/etc/litellm/providers.yaml"
OUT = sys.argv[2] if len(sys.argv) > 2 else "providers.example.yaml"

HEAD = """# providers.example.yaml — the policy to start from.
#
# Copy to /etc/litellm/providers.yaml and edit. Every number here is a decision, and the comments say what
# each one buys; the two lists at the bottom are the ones that cost money if they are wrong.
#
# What is deliberately empty:
#   deny        one rig's measurements. Yours will differ; `model-refusals` and `model-guard` fill this in
#               by themselves, with a reason and a date on every entry.
#   pin_head    holding a model at the head of a tier by hand. Useful, temporary, and personal.
#
# What is deliberately not empty: `agent_unfit`. Those two entries are the most expensive lesson in this
# repository — a model can answer every probe perfectly and still be unable to do the work.
"""

data = yaml.safe_load(io.open(LIVE, encoding="utf-8").read()) or {}

keep = ["enabled", "tiers", "chain_depth", "quality_relief", "prefer_rating_above", "local_floor",
        "midchain_unsafe", "min_context", "min_steps_per_minute", "min_tool_rate", "min_tool_rate_tail",
        "require_tool_calls", "smart_first_tiers", "step_context_tokens", "tail_step_seconds",
        "max_step_cost", "unknown_capacity_grace", "volume_reserve", "primary_share", "paid_fallback_only",
        "paid_tiers", "provider_rpm", "provider_tpm", "provider_request_cap", "model_rpm", "model_tpm",
        "model_capacity", "model_request_cap", "capacity", "flat_rate_providers", "free_providers",
        "probe_watch_below", "agent_unfit"]

out = {}
for key in keep:
    if key in data:
        out[key] = data[key]

# every paid provider, switched off
out["paid"] = {name: False for name in sorted((data.get("paid") or {}).keys())}
# and the two lists that must exist but start empty
out["deny"] = {}
out["pin_head"] = {}

body = yaml.safe_dump(out, sort_keys=False, allow_unicode=True, width=100)

# The keys that need a word of explanation where a reader will meet them.
NOTES = {
    "agent_unfit:": "# Measured, not guessed: each entry says what happened and when. A model here answers\n"
                    "# fine and cannot carry a hundred-step task, so it is never recommended to an agent.\n",
    "paid:": "# Everything here costs money and starts switched off. A paid provider that is ABSENT from this\n"
             "# map is treated as free capacity - that is the one mistake in this file that arrives as an\n"
             "# invoice.\n",
    "deny:": "# Filled in by the watchdogs, with a reason and a date. Empty is the right starting point.\n",
    "pin_head:": "# `tier: model` holds a head by hand, optionally with `until:`. A pin only works if the\n"
                 "# model also clears the tier's `min_quality` - that caught us for a month.\n",
    "free_providers:": "# Providers whose models may take the free-model relief when nothing paid is allowed.\n",
    "tiers:": "# The lanes. `min_quality` is the floor a model must clear to LEAD the tier; `want` decides\n"
              "# what the sorting optimises for. These are the numbers to touch first.\n",
}

lines = []
for line in body.splitlines(True):
    for key, note in NOTES.items():
        if line.startswith(key):
            lines.append("\n" + note)
            break
    lines.append(line)

io.open(OUT, "w", encoding="utf-8", newline="\n").write(HEAD + "".join(lines))
print("  wrote %s (%d keys, %d bytes)" % (OUT, len(out), len(HEAD) + len(body)))
print("  paid providers, all off: %s" % ", ".join(sorted(out["paid"])) or "none")
print("  agent_unfit carried: %s" % ", ".join((out.get("agent_unfit") or {}).keys()))
check = yaml.safe_load(io.open(OUT, encoding="utf-8").read())
print("  it parses: %d tiers" % len(check.get("tiers") or {}))
