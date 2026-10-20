# -*- coding: utf-8 -*-
"""My own sweep wrote an unquoted YAML value with a colon in it, and the policy stopped parsing.

`model-refusals` writes its reason as

    reason: auto: refuses our requests (2026-09-07), 18/19 failed at ~45k tokens

and a plain scalar cannot contain `: ` - the loader stops with "mapping values are not allowed here" at that
line. So every tool that reads the policy was one parse away from failing, silently in some and loudly in
others.

Two fixes: quote the value in the file that exists, and quote it in the writer so the next one is valid. The
marker the sweep looks for stays in the comment above the entry, where it always was, so lifting still works.
"""
import io
import re

POLICY = "/etc/litellm/providers.yaml"
TOOL = "/usr/local/bin/model-refusals"

# ---- the file
text = io.open(POLICY, encoding="utf-8").read()
fixed, count = [], 0
for line in text.splitlines(True):
    match = re.match(r"^(\s*reason:\s*)(?![\"'])(.*: .*)$", line.rstrip("\n"))
    if match:
        value = match.group(2).replace('"', "'")
        fixed.append('%s"%s"\n' % (match.group(1), value))
        count += 1
    else:
        fixed.append(line)
if count:
    io.open(POLICY + ".bak-yamlquote", "w", encoding="utf-8").write(text)
    io.open(POLICY, "w", encoding="utf-8", newline="\n").write("".join(fixed))
print("  quoted %d reason line(s) in the policy" % count)

import yaml                                                        # noqa: E402 - after the repair on purpose
data = yaml.safe_load(io.open(POLICY, encoding="utf-8").read())
print("  the policy parses again: %d deny entries, pins %s"
      % (len(data.get("deny") or {}), list((data.get("pin_head") or {}).keys())))

# ---- the writer
tool = io.open(TOOL, encoding="utf-8").read()
OLD = '''            "    reason: %s (%s), %d/%d failed at ~%dk tokens\\n"'''
NEW = '''            # Quoted: the reason contains `: ` and a bare scalar with that in it is not valid YAML -
            # it broke the whole policy file on 2026-09-07.
            "    reason: \\"%s (%s), %d/%d failed at ~%dk tokens\\"\\n"'''
if OLD in tool:
    io.open(TOOL + ".bak-quote", "w", encoding="utf-8").write(tool)
    io.open(TOOL, "w", encoding="utf-8", newline="\n").write(tool.replace(OLD, NEW, 1))
    print("  model-refusals now quotes what it writes")
else:
    print("  [!!] the reason line of model-refusals is not what this patch expects - check by hand")
