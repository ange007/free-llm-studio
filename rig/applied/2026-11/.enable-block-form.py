# -*- coding: utf-8 -*-
"""`enabled` is a block list with a comment per provider, not the flow list my patch expected.

It reads like documentation, which is right - each line says why that provider is there, and one of them
records that Groq only entered the catalogue on 2026-08-11 "when a User-Agent was added". The same fault we
hit with Cerebras today, fixed once for one provider and never generalised.

So both writers handle the block form, and each new line carries its own note.
"""
import ast
import io
import re

POLICY = "/etc/litellm/providers.yaml"
APPLY = "/usr/local/bin/provider-apply"

NOTES = {
    "cerebras": "the fastest measured free tier; 60k tokens/min is the binding limit, so a fallback rather "
                "than a primary for long steps",
    "llm7": "1M tokens/24h on a free token - twelve to twenty-five agent steps, so `bulk` at most",
}

text = io.open(POLICY, encoding="utf-8").read()
block = re.search(r"^enabled:\n((?:  - .*\n|                      .*\n|\n)*)", text, re.M)
if not block:
    raise SystemExit("  [!!] `enabled` is not a block list either - check by hand")

body = block.group(1)
have = re.findall(r"^  - (\S+)", body, re.M)
want = [name for name in NOTES if name not in have]
if not want:
    print("  both were already enabled")
else:
    addition = "".join("  - %-16s # %s\n" % (name, NOTES[name]) for name in want)
    text = text.replace(block.group(0), block.group(0).rstrip("\n") + "\n" + addition + "\n", 1)
    io.open(POLICY + ".bak-enabledblock", "w", encoding="utf-8").write(
        io.open(POLICY, encoding="utf-8").read())
    io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text)
    import yaml
    data = yaml.safe_load(io.open(POLICY, encoding="utf-8").read())
    print("  enabled is now: %s" % ", ".join(data.get("enabled") or []))

# ---------------------------------------------------------------- the writer, for both forms
text = io.open(APPLY, encoding="utf-8").read()
OLD = '''    match = re.search(r"^enabled:\\s*\\[([^\\]]*)\\]", text, re.M)
    if not match:
        return "could not read `enabled` - add %s by hand" % basket
    have = [name.strip() for name in match.group(1).split(",") if name.strip()]
    if basket in have:
        return None
    fresh = text[:match.start()] + "enabled: [%s]" % ", ".join(have + [basket]) + text[match.end():]'''
NEW = '''    # Two forms in the wild: a flow list `enabled: [a, b]` and a block list with a comment per line. The
    # block one is the documentation of why each provider is there, so it is kept as it is and appended to.
    flow = re.search(r"^enabled:\\s*\\[([^\\]]*)\\]", text, re.M)
    block = re.search(r"^enabled:\\n((?:  - .*\\n|                      .*\\n|\\n)*)", text, re.M)
    if flow:
        have = [name.strip() for name in flow.group(1).split(",") if name.strip()]
        if basket in have:
            return None
        fresh = (text[:flow.start()] + "enabled: [%s]" % ", ".join(have + [basket])
                 + text[flow.end():])
    elif block:
        have = re.findall(r"^  - (\\S+)", block.group(1), re.M)
        if basket in have:
            return None
        addition = "  - %-16s # added from the panel on %s\\n" % (basket,
                                                                 datetime.date.today().isoformat())
        fresh = text.replace(block.group(0), block.group(0).rstrip("\\n") + "\\n" + addition + "\\n", 1)
    else:
        return "could not read `enabled` - add %s by hand" % basket'''
if "Two forms in the wild" in text:
    print("  the writer already handles both forms")
else:
    assert OLD in text, "the enable() body is not as expected"
    text = text.replace(OLD, NEW, 1)
    ast.parse(text)
    io.open(APPLY, "w", encoding="utf-8", newline="\n").write(text)
    print("  provider-apply appends to either form")
