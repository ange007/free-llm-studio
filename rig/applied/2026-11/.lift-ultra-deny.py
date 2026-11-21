# -*- coding: utf-8 -*-
"""Lift the deny that the sweep wrote on rate limits, now that the sweep can tell the difference.

`nvidia/nemotron-3-ultra-550b-a55b` was taken out of `code`, `review`, `reasoning`, `plan` and `plan-paid`
at 01:29 on the strength of 90 failures out of 127 - all of them 429s during the nightly outage. It was the
head that had been answering every lane at 6-20 s. The tool that wrote the entry has been fixed; this removes
what it wrote, and says so in the file's history rather than deleting it silently.
"""
import io
import re
import subprocess

POLICY = "/etc/litellm/providers.yaml"
KEY = "nvidia/nemotron-3-ultra-550b-a55b"

text = io.open(POLICY, encoding="utf-8").read()
block = re.search(r"\n  %s:\n(?:    [^\n]*\n)+" % re.escape(KEY), text)
if not block:
    print("  %s is not denied" % KEY)
else:
    body = block.group(0)
    if "429" not in body and "refuses our requests" not in body:
        raise SystemExit("  [!!] this entry was not written by the sweep - leaving it alone:\n%s" % body[:300])
    io.open(POLICY + ".bak-liftultra", "w", encoding="utf-8").write(text)
    io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text.replace(body, "\n", 1))
    print("  lifted: %s" % KEY)
    print("  what it said: %s" % " / ".join(line.strip() for line in body.strip().splitlines()[:2])[:150])

import yaml                                                        # noqa: E402 - after the edit on purpose
data = yaml.safe_load(io.open(POLICY, encoding="utf-8").read())
print("  the policy parses: %d deny entries; ultra denied: %s"
      % (len(data.get("deny") or {}), KEY in (data.get("deny") or {})))

result = subprocess.run(["bash", "-lc",
                         "set -a; . /etc/litellm/.env; set +a; model-plan --apply --write 2>&1 | "
                         "grep -iE 'led by|Wrote|restart' | head -5"],
                        capture_output=True, text=True, timeout=1800)
print((result.stdout or result.stderr or "").rstrip()[-600:])
