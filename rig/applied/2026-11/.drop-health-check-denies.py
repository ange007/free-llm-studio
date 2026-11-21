# -*- coding: utf-8 -*-
"""Drop the four denies the monitoring caused, and give the surviving auto entries a readable reason.

Measured today, per model, split by who asked:

    gemini-3.5-flash        25 requests   25 health check   0 real
    gemini-3.6-flash        32            32                0
    gemini-2.5-flash        30            30                0
    gemini-3-flash-preview  29            29                0
    gemini-3.5-flash-lite  207           207                0
    gemini-3.1-flash-lite  100           100                0

`model_capacity` for those models is 20 a day. LiteLLM's own `background_health_checks` fires 96 sweeps a
day across 75 deployments, so it alone exhausts a 20-a-day allowance before any work happens - and the
daily cap then denies the model for spending it. Google is the second-largest free allowance in the policy
(`capacity: google: 14400`, 40 models, 21 of the fleet's 57 rated ones), and it was being taken out of
every lane by our own monitoring.

The counters ignore the health checker from now on, so this cannot recur; these four entries are the ones
written before that, and they are dropped rather than left to expire, because they are wrong now.

`gemma-4-26b-a4b-it:free` stays: 879 real failures against 0 answers is a spent window, not a monitoring
artefact. Its reason becomes a string - it was a YAML comment, which parsed to null, so every reader
printed "forbidden by the policy" instead of the evidence.
"""
import io
import re

import yaml

POLICY = "/etc/litellm/providers.yaml"
raw = io.open(POLICY, encoding="utf-8").read().replace("\r\n", "\n")
data = yaml.safe_load(raw) or {}
deny = data.get("deny") or {}

# The four written from health-check traffic only. Named explicitly rather than by a pattern: a rule that
# guesses which denies were self-inflicted would eventually guess wrong.
CAUSED_BY_MONITORING = ("gemini-3.5-flash", "gemini-3-flash-preview", "gemini-2.5-flash",
                        "gemini-3.6-flash")

dropped, fixed = [], []
for name in CAUSED_BY_MONITORING:
    if name in deny:
        del deny[name]
        dropped.append(name)

REASONS = {
    "gemma-4-26b-a4b-it:free": ("the day's window is spent: 879 failures against 0 answers on "
                                "2026-09-08, none of them the health checker"),
    "nvidia_nim/moonshotai/kimi-k3": ("16 requests a day is the measured allowance and it took 169 - "
                                      "spent, and it answers 0 of them"),
}
for name, rule in deny.items():
    if isinstance(rule, dict) and rule.get("reason") is None:
        rule["reason"] = REASONS.get(name, "written by a guard before the reason was recorded as a string")
        fixed.append(name)

data["deny"] = deny
text = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=100)
yaml.safe_load(text)
io.open(POLICY + ".bak-hcdenies", "w", encoding="utf-8").write(raw)
io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text)

print("  dropped %d deny rule(s) caused by the health checker: %s" % (len(dropped), ", ".join(dropped)))
print("  gave %d rule(s) a readable reason: %s" % (len(fixed), ", ".join(fixed)))
print("  %d rules remain" % len(deny))
