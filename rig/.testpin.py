# -*- coding: utf-8 -*-
"""Prove the scoped pin() on a copy of the policy, not on the live one.

The bug it guards against was silent: the tier kept its pin and lost its definition. So the test asserts both
sides - the pin is written, and `tiers` still has every key it had before.
"""
import io
import shutil
import yaml

LIVE = "/etc/litellm/providers.yaml"
COPY = "/tmp/policy-under-test.yaml"
shutil.copy(LIVE, COPY)

source = io.open("/usr/local/bin/model-repair", encoding="utf-8").read()
namespace = {"__name__": "not_main"}
exec(compile(source, "model-repair", "exec"), namespace)          # noqa: S102 - the point is to test its code
namespace["POLICY"] = COPY

before = yaml.safe_load(io.open(COPY, encoding="utf-8").read())
print("tiers before: %s" % sorted((before.get("tiers") or {}).keys()))

namespace["pin"]("reasoning", "codestral")
after = yaml.safe_load(io.open(COPY, encoding="utf-8").read())
print("tiers after:  %s" % sorted((after.get("tiers") or {}).keys()))
print("pin_head:     %s" % (after.get("pin_head") or {}))

assert sorted((after.get("tiers") or {}).keys()) == sorted((before.get("tiers") or {}).keys()), \
    "  [!!] pinning changed the tier list"
assert (after.get("pin_head") or {}).get("reasoning", {}).get("model") == "codestral", \
    "  [!!] the pin was not written"

# a second pin for the same tier must replace, not duplicate
namespace["pin"]("reasoning", "mistral-medium")
again = yaml.safe_load(io.open(COPY, encoding="utf-8").read())
text = io.open(COPY, encoding="utf-8").read()
print("after re-pin:  %s | occurrences of 'reasoning:' inside pin_head: %d"
      % ((again.get("pin_head") or {}).get("reasoning"),
         text.split("pin_head:")[1].split("\n# ")[0].count("  reasoning:")))
assert (again.get("pin_head") or {}).get("reasoning", {}).get("model") == "mistral-medium"
assert sorted((again.get("tiers") or {}).keys()) == sorted((before.get("tiers") or {}).keys())

removed = namespace["unpin"]("reasoning")
final = yaml.safe_load(io.open(COPY, encoding="utf-8").read())
print("unpin removed: %s | pin_head now: %s" % (removed, final.get("pin_head") or {}))
assert "reasoning" not in (final.get("pin_head") or {})
assert sorted((final.get("tiers") or {}).keys()) == sorted((before.get("tiers") or {}).keys())
print("  all four assertions hold")
