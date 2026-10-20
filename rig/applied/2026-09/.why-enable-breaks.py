# -*- coding: utf-8 -*-
"""Why does `enable()` say "enabling groq would break the policy"? Reproduce its edit and look at it.

Measured a minute ago: a panel `apply` request for a provider that is *already* enabled came back with
"enabling groq would break the policy (while parsing a block mapping...)". Either the idempotence check
does not see the existing entry, or the insertion lands somewhere it should not - and both mean the panel
cannot enable a provider at all, which is the whole point of the connector.
"""
import datetime
import io
import re

POLICY = "/etc/litellm/providers.yaml"
text = io.open(POLICY, encoding="utf-8").read()
basket = "groq"

flow = re.search(r"^enabled:\s*\[([^\]]*)\]", text, re.M)
block = re.search(r"^enabled:\n((?:  - .*\n|                      .*\n|\n)*)", text, re.M)
print("  flow form matched : %s" % bool(flow))
print("  block form matched: %s" % bool(block))

if block:
    body = block.group(1)
    have = re.findall(r"^  - (\S+)", body, re.M)
    print("  the block the regex claims is `enabled` is %d characters and holds %d item(s): %s"
          % (len(body), len(have), ", ".join(have) or "none"))
    print("  --- what it swallowed, first 12 lines ---")
    for line in block.group(0).split("\n")[:12]:
        print("  | %s" % line[:110])
    print("  --- and the last 4 ---")
    for line in [l for l in block.group(0).split("\n") if l][-4:]:
        print("  | %s" % line[:110])

    addition = "  - %-16s # added from the panel on %s\n" % (basket, datetime.date.today().isoformat())
    fresh = text.replace(block.group(0), block.group(0).rstrip("\n") + "\n" + addition + "\n", 1)
    import yaml
    try:
        yaml.safe_load(fresh)
        print("  the edited policy parses")
    except Exception as error:                                    # noqa: BLE001
        print("  the edited policy does NOT parse: %s" % str(error)[:160])
        # Where did the addition land?
        for number, line in enumerate(fresh.split("\n"), 1):
            if "added from the panel" in line:
                lo, hi = max(0, number - 4), number + 3
                print("  --- around the insertion (lines %d-%d) ---" % (lo + 1, hi))
                for offset, near in enumerate(fresh.split("\n")[lo:hi], start=lo + 1):
                    print("  %s %4d %s" % (">" if offset == number else " ", offset, near[:110]))
                break

# And the truth about what `enabled` actually holds, read as YAML rather than by regex.
import yaml
policy = yaml.safe_load(text) or {}
enabled = policy.get("enabled") or []
print("  `enabled` as YAML: %d provider(s); groq present: %s" % (len(enabled), basket in enabled))
