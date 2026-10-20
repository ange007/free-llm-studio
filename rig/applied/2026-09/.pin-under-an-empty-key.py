# -*- coding: utf-8 -*-
"""`model-repair` wrote a pin under `pin_head: {}` and left the policy unparseable for an hour.

The planner refused to run at all:

    yaml.parser.ParserError: while parsing a block mapping
      in "/etc/litellm/providers.yaml", line 1, column 1
    expected <block end>, but found '<block mapping start>' in ... line 404, column 3

and line 404 is this, written by `model-repair` at some point today:

    pin_head: {}

      # Pin written by model-repair on 2026-09-09: the tier answered neither before nor after a re-plan,
      reasoning:
        model: auto
        until: '2026-09-10'

`pin()` checks `"pin_head:" in text` and then appends its block after that line. When `litellm-unpin`
empties the section it writes the explicit empty mapping `{}` - and an indented block under `key: {}` is
not YAML. Worse, `pin()` writes **without parsing what it produced**, so nothing noticed: the guards that
came after it kept working from their own text edits, and the planner was the first to actually load the
file.

Three things here, in order of how long each one protects us:

1. the file is repaired - `pin_head:` opens a block, and the pin under it is valid and kept (`auto` is a
   real deployment in the config, so the substitution stands);
2. `pin()` normalises an explicitly empty key before inserting and **parses the result**, refusing to write
   something the proxy cannot read - the same rule the deny writers already follow;
3. `litellm-snapshot`, which runs every ten minutes anyway, now parses both YAML files and tells a human
   through `rig-notify` when one of them stops parsing. Whoever breaks it next, from whatever tool, is
   found within ten minutes instead of at the next re-plan.
"""
import ast
import io
import os
import re
import subprocess

POLICY = "/etc/litellm/providers.yaml"
import yaml

# ------------------------------------------------------------------ 1. repair the file
text = io.open(POLICY, encoding="utf-8").read()
try:
    yaml.safe_load(text)
    print("  the policy parses already")
except Exception as error:                                        # noqa: BLE001
    print("  the policy does not parse: %s" % str(error).split("\n")[0][:90])
    fixed = re.sub(r"^(pin_head:)[ \t]*\{\}[ \t]*$", r"\1", text, count=1, flags=re.M)
    fixed = re.sub(r"^(paused:)[ \t]*(\{\}|null|~)[ \t]*$", r"\1", fixed, count=1, flags=re.M)
    yaml.safe_load(fixed)                                          # raises if the repair was not enough
    io.open(POLICY + ".bak-emptykey", "w", encoding="utf-8").write(text)
    io.open(POLICY, "w", encoding="utf-8", newline="\n").write(fixed)
    loaded = yaml.safe_load(io.open(POLICY, encoding="utf-8").read()) or {}
    pins = loaded.get("pin_head") or {}
    print("  repaired; pin_head holds %d pin(s): %s"
          % (len(pins), ", ".join("%s -> %s" % (name, (row or {}).get("model"))
                                  for name, row in sorted(pins.items()))))

# ------------------------------------------------------------------ 2. pin() cannot write nonsense again
TOOL = "/usr/local/bin/model-repair"
source = io.open(TOOL, encoding="utf-8").read().replace("\r\n", "\n")

OLD = '''    text = io.open(POLICY, encoding="utf-8").read()
    if "pin_head:" not in text:
        say("  the policy has no pin_head block — not inventing one")
        return ""'''
NEW = '''    text = io.open(POLICY, encoding="utf-8").read()
    if "pin_head:" not in text:
        say("  the policy has no pin_head block — not inventing one")
        return ""
    # `litellm-unpin` writes the section back as the explicit empty mapping `pin_head: {}` when it lifts
    # the last pin, and an indented block under `key: {}` is not YAML. This left the policy unparseable
    # for an hour today and the planner could not run at all.
    text = re.sub(r"^(pin_head:)[ \\t]*\\{\\}[ \\t]*$", r"\\1", text, count=1, flags=re.M)'''
if "the explicit empty mapping" in source:
    print("  model-repair already normalises the empty key")
else:
    assert OLD in source, "the head of pin() is not as expected"
    source = source.replace(OLD, NEW, 1)

    OLD = '''    text = "".join(lines[:head] + [lines[head]] + [block] + inside + lines[end:])
    io.open(POLICY, "w", encoding="utf-8", newline="\\n").write(text)'''
    NEW = '''    text = "".join(lines[:head] + [lines[head]] + [block] + inside + lines[end:])
    # Parse what we are about to write. `pin()` was the one policy writer that did not, and it is the one
    # that broke the file - every other writer here validates before it saves.
    try:
        import yaml as _yaml
        _yaml.safe_load(text)
    except Exception as error:                                    # noqa: BLE001
        say("  [!!] the pin would not parse (%s) - the policy is untouched" % str(error)[:70])
        return ""
    io.open(POLICY + ".bak-repair", "w", encoding="utf-8").write(
        io.open(POLICY, encoding="utf-8").read())
    io.open(POLICY, "w", encoding="utf-8", newline="\\n").write(text)'''
    assert OLD in source, "the writer in pin() is not as expected"
    source = source.replace(OLD, NEW, 1)
    if "\nimport re\n" not in source:
        source = source.replace("\nimport io\n", "\nimport io\nimport re\n", 1)
    ast.parse(source)
    io.open(TOOL, "w", encoding="utf-8", newline="\n").write(source)
    print("  model-repair normalises the empty key and parses the pin before writing it")

# ------------------------------------------------------------------ 3. the snapshot notices corruption
SNAPSHOT = """#!/bin/sh
# Commit whatever the guards changed, and refuse to be quiet about a file that stopped parsing.
#
# The second half is not decoration: `model-repair` wrote a pin under `pin_head: {}` today, the policy
# became unparseable, and nothing noticed until the planner refused to start an hour later. This runs every
# ten minutes anyway, so it is the cheapest place to find out.
for file in /etc/litellm/config.yaml /etc/litellm/providers.yaml; do
    python3 -c "import io,sys,yaml; yaml.safe_load(io.open(sys.argv[1]).read())" "$file" 2>/tmp/yamlerr || {
        /usr/local/bin/rig-notify "$file stopped parsing on $(hostname): $(head -c 300 /tmp/yamlerr | tr '\\n' ' ')"
    }
done

cd /etc/litellm || exit 0
git add -A || exit 1
git diff --cached --quiet && exit 0
git -c user.name=rig -c user.email=rig@localhost commit -q -m "snapshot $(date -u +%Y-%m-%dT%H:%M:%SZ)" \\
    -m "written by whichever guard ran; see the journal for the same minute"
"""
io.open("/usr/local/bin/litellm-snapshot", "w", encoding="utf-8", newline="\n").write(SNAPSHOT)
os.chmod("/usr/local/bin/litellm-snapshot", 0o755)
check = subprocess.run(["/usr/local/bin/litellm-snapshot"], capture_output=True, text=True)
print("  litellm-snapshot now validates both files (exit %d)" % check.returncode)
