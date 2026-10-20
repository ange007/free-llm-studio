# -*- coding: utf-8 -*-
"""Prove the limit lands under the basket, on a copy of the real policy.

The interesting case is a provider whose registry id differs from its allowance: `nvidia_nim` spends `nim`,
`openrouter` spends `openrouter-free`, `gemini` spends `google`.
"""
import io
import shutil

import yaml

REAL = "/etc/litellm/providers.yaml"
COPY = "/tmp/policy-caps-test.yaml"
shutil.copy2(REAL, COPY)

source = io.open("/usr/local/bin/provider-apply", encoding="utf-8").read()
space = {"__name__": "provider_apply_under_test", "__file__": "/usr/local/bin/provider-apply"}
exec(compile(source, "/usr/local/bin/provider-apply", "exec"), space)      # noqa: S102 - a test harness
space["POLICY"] = COPY

before = yaml.safe_load(io.open(COPY, encoding="utf-8").read()) or {}
print("  before: provider_rpm = %s" % (before.get("provider_rpm") or {}))

spec = {"provider_rpm": {"min": 1, "max": 100000}}
changed = space["caps_write"]("nim", {"provider_rpm": 37}, spec)
print("  caps_write(basket=nim, provider_rpm=37) -> %s" % changed)

after = yaml.safe_load(io.open(COPY, encoding="utf-8").read()) or {}
rpm = after.get("provider_rpm") or {}
print("  after : provider_rpm = %s" % rpm)
print("  nim is 37: %s   no stray `nvidia_nim` key: %s"
      % (rpm.get("nim") == 37, "nvidia_nim" not in rpm))

# And a new basket that has no entry yet, to exercise the "no such key in the block" branch.
changed = space["caps_write"]("sambanova", {"provider_rpm": 12}, spec)
after = yaml.safe_load(io.open(COPY, encoding="utf-8").read()) or {}
print("  new basket -> %s ; sambanova is %s" % (changed, (after.get("provider_rpm") or {}).get("sambanova")))
print("  the copy still parses, %d provider_rpm entries" % len(after.get("provider_rpm") or {}))
