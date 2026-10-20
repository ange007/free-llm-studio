# -*- coding: utf-8 -*-
"""Write the pause even when the section is `paused: null`, and clean up the block that landed at the end.

The rule fired and the entry went nowhere: the insertion looks for the literal `paused:` followed by a
newline, and the file says `paused: null` - because an earlier pass of mine rewrote the policy through
`yaml.safe_dump`, which turns an empty mapping into `null`. The fallback then appended a second `paused:`
section at the end of the file, and YAML keeps the last of two duplicate keys, so the planner read the one
without the entry and kept routing to a provider whose day is spent.

Two fixes: normalise `paused: null` / `paused: {}` into a real section before inserting, and refuse to
append a second section - a duplicate key in this file is how a policy silently loses half of itself.
"""
import ast
import io

TOOL = "/usr/local/bin/model-daily-cap"
text = io.open(TOOL, encoding="utf-8").read().replace("\r\n", "\n")

OLD = '''        if "paused:" in changed:
            changed = changed.replace("paused:\\n", "paused:\\n" + entry, 1)
        else:
            changed = changed.rstrip() + "\\npaused:\\n" + entry'''
NEW = '''        # `paused: null` and `paused: {}` are what an earlier `yaml.safe_dump` leaves behind, and neither
        # matches a plain `paused:` line. Normalise first; never append a second section, because YAML keeps
        # the last of two duplicate keys and the policy would quietly lose the other half.
        for empty in ("paused: null\\n", "paused: {}\\n", "paused:\\n"):
            if empty in changed:
                changed = changed.replace(empty, "paused:\\n" + entry, 1)
                break
        else:
            changed = changed.rstrip() + "\\npaused:\\n" + entry'''
if "never append a second section" in text:
    print("  already normalising")
else:
    assert OLD in text, "the insertion is not as expected"
    text = text.replace(OLD, NEW, 1)
    ast.parse(text)
    io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
    print("  the pause writer normalises an empty section")

# ---- and repair the policy that was written wrong
import yaml

POLICY = "/etc/litellm/providers.yaml"
raw = io.open(POLICY, encoding="utf-8").read().replace("\r\n", "\n")
count = raw.count("\npaused:")
parsed = yaml.safe_load(raw) or {}
if count > 1 or parsed.get("paused") in (None, {}):
    # Rebuild the section from what the rule decided, through yaml, so there is exactly one of it.
    parsed["paused"] = parsed.get("paused") or {}
    parsed["paused"]["openrouter-free"] = {
        "retry_after": "2026-09-09",
        "reason": ("the day's allowance is spent: 4818 attempts today against a documented 1000 a day "
                   "(measured 2026-09-08, 4196 of them refusals)"),
        "probe": "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
    }
    out = yaml.safe_dump(parsed, allow_unicode=True, sort_keys=False, width=100)
    yaml.safe_load(out)
    io.open(POLICY + ".bak-pausedfix", "w", encoding="utf-8").write(raw)
    io.open(POLICY, "w", encoding="utf-8", newline="\n").write(out)
    print("  the policy has one `paused` section, with openrouter-free in it until 2026-09-09")
else:
    print("  the policy's pause section is already right: %s" % list(parsed.get("paused") or {}))
