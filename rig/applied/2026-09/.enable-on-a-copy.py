# -*- coding: utf-8 -*-
"""Prove the fixed list editing on a copy of the real policy, without enabling anything for real.

The tool is exec'd with `POLICY` pointed at a temporary copy, so `enable()` and the `free_providers` path
can be called for a provider that is *not* enabled - the case that has never once worked - and the result
read back as YAML.
"""
import io
import shutil
import sys

import yaml

REAL = "/etc/litellm/providers.yaml"
COPY = "/tmp/policy-under-test.yaml"
shutil.copy2(REAL, COPY)

source = io.open("/usr/local/bin/provider-apply", encoding="utf-8").read()
space = {"__name__": "provider_apply_under_test", "__file__": "/usr/local/bin/provider-apply"}
exec(compile(source, "/usr/local/bin/provider-apply", "exec"), space)      # noqa: S102 - a test harness
space["POLICY"] = COPY

before = yaml.safe_load(io.open(COPY, encoding="utf-8").read()) or {}
print("  before: enabled = %s" % ", ".join(before.get("enabled") or []))

for basket in ("cerebras", "cerebras"):                            # twice: the second must be a no-op
    note = space["enable"](basket, {"allowance": basket})
    print("  enable(%s) -> %s" % (basket, note))

after_text = io.open(COPY, encoding="utf-8").read()
try:
    after = yaml.safe_load(after_text) or {}
except Exception as error:                                         # noqa: BLE001
    raise SystemExit("  the edited copy does not parse: %s" % str(error)[:160])
print("  after : enabled = %s" % ", ".join(after.get("enabled") or []))
print("  the copy parses, %d provider(s) enabled, no duplicates: %s"
      % (len(after.get("enabled") or []),
         len(after.get("enabled") or []) == len(set(after.get("enabled") or []))))

# What the edit looks like, so the comment lands where a reader expects it.
for number, line in enumerate(after_text.split("\n"), 1):
    if "added from the panel" in line:
        print("  the line written: %r (line %d)" % (line, number))
        break

# And the free_providers path, which had the same assumption.
note = space["register"]("cerebras", {"allowance": "cerebras", "free": True})
print("  register(cerebras, free) -> %s" % note)
try:
    parsed = yaml.safe_load(io.open(COPY, encoding="utf-8").read()) or {}
    print("  free_providers now: %s" % ", ".join(parsed.get("free_providers") or []))
except Exception as error:                                         # noqa: BLE001
    print("  [!!] the copy stopped parsing after register(): %s" % str(error)[:140])
