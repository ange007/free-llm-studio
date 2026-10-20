# -*- coding: utf-8 -*-
"""Ask the planner's own functions why LLM7's models are not candidates, instead of guessing gate by gate.

Everything measured says `codestral-latest` should be eligible for a tier with a floor of 60 or less: 32k
window, tools claimed, proven at our own size (`big_ok` 1, both answers exact), `free` now recorded. It is
still absent from every chain, so the answer is in one of `eligible()`'s gates - and the cheapest way to find
out which is to run them.
"""
import io
import json
import types

SOURCE = "/usr/local/bin/model-plan"
namespace = types.ModuleType("modelplan")
namespace.__dict__["__name__"] = "modelplan"
namespace.__dict__["__file__"] = SOURCE
code = compile(io.open(SOURCE, encoding="utf-8").read(), SOURCE, "exec")
exec(code, namespace.__dict__)                                    # noqa: S102 - reading our own tool

plan = namespace.__dict__
pol = plan["load_yaml"]("/etc/litellm/providers.yaml")
catalogue = plan["load_json"]("/etc/litellm/model-catalog.json")
rows = (catalogue.get("models") or {}).get("llm7") or []

for tier_name in ("fast", "bulk", "code"):
    tier = (pol.get("tiers") or {}).get(tier_name) or {}
    print("== %s (floor %s)" % (tier_name, tier.get("min_quality")))
    for row in rows:
        item = dict(row)
        item.setdefault("provider", "llm7")
        checks = []
        reason = plan["denied"](item, tier_name, pol)
        checks.append("denied=%s" % (reason or "no"))
        checks.append("tool_call=%s" % item.get("tool_call"))
        checks.append("context=%s>=%s" % (item.get("context"), pol.get("min_context")))
        checks.append("over_request_cap=%s" % plan["over_request_cap"](item, tier, pol))
        big = plan["big_for"](item)
        checks.append("big=%s" % json.dumps({key: big.get(key) for key in
                                             ("big_ok", "big_correct", "tools_ok")}))
        checks.append("big_unusable=%s" % (plan["big_unusable"](item),))
        checks.append("wrong_modality=%s" % plan["wrong_modality"](item, tier_name))
        verdict = plan["eligible"](item, tier, pol, tier_name)
        checks.append("ELIGIBLE=%s" % verdict)
        if not verdict and item.get("denied_reason"):
            checks.append("why=%s" % item["denied_reason"])
        print("  %-28s %s" % (item.get("id"), " | ".join(str(check) for check in checks)))
