# -*- coding: utf-8 -*-
"""My deny block wrote a two-line comment with a `#` on only the first line, and the policy stopped parsing.

`model-guard` denied `codestral-2508` and wrote:

    # auto: model-guard on 2026-09-08: a 25k-token request with tools got "prose" (…). The gateway counts …
    a success, so nothing that measures failures can see it. Left in `fast` and `bulk`.

The second line is prose with a colon in it, at the top level of a mapping, so every tool that reads the
policy has been failing since - `model-plan`, `model-guard` itself, `model-refusals`, the panel's policy
block. This is the second time tonight that a tool of mine has written invalid YAML into the file every other
tool depends on; the first was an unquoted `reason` with `: ` in it.

Two fixes and one habit: repair the file, prefix every line of the comment in the writer, and **parse the
result before writing it** - which is what would have caught both.
"""
import ast
import io

POLICY = "/etc/litellm/providers.yaml"
GUARD = "/usr/local/bin/model-guard"

# ---------------------------------------------------------------- the file
text = io.open(POLICY, encoding="utf-8").read()
BROKEN = "\n    a success, so nothing that measures failures can see it. Left in `fast` and `bulk`.\n"
FIXED = "\n    # a success, so nothing that measures failures can see it. Left in `fast` and `bulk`.\n"
if BROKEN in text:
    io.open(POLICY + ".bak-comment", "w", encoding="utf-8").write(text)
    io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text.replace(BROKEN, FIXED))
    print("  the comment line is a comment again")
else:
    print("  the file does not have that break")

import yaml                                                        # noqa: E402 - after the repair
data = yaml.safe_load(io.open(POLICY, encoding="utf-8").read())
print("  the policy parses: %d tiers, %d deny entries, %d free providers"
      % (len(data.get("tiers") or {}), len(data.get("deny") or {}),
         len(data.get("free_providers") or [])))

# ---------------------------------------------------------------- the writer
text = io.open(GUARD, encoding="utf-8").read()
OLD = '''    entry = ('  %s:\\n'
             '    %s on %s: a %sk-token request with tools got "%s" (%s). The gateway counts such a call as\\n'
             '    a success, so nothing that measures failures can see it. Left in `fast` and `bulk`.\\n'
             '    reason: "%s at agent request size (%s)"\\n'
             '    tiers: [code, review, reasoning, plan, plan-paid]\\n'
             % (model, MARK, datetime.date.today().isoformat(), PROBE_TOKENS // 1000, verdict,
                detail[:60].replace('"', "'"), verdict, datetime.date.today().isoformat()))'''
NEW = '''    # Every line of the comment carries its own `#`. The first version prefixed only the first one, and
    # the second line - prose with a colon in it - made the whole policy unparseable for every tool that
    # reads it.
    entry = ('  %s:\\n'
             '    %s on %s: a %sk-token request with tools got "%s" (%s).\\n'
             '    # The gateway counts such a call as a success, so nothing that measures failures can see\\n'
             '    # it. Left in `fast` and `bulk`.\\n'
             '    reason: "%s at agent request size (%s)"\\n'
             '    tiers: [code, review, reasoning, plan, plan-paid]\\n'
             % (model, MARK, datetime.date.today().isoformat(), PROBE_TOKENS // 1000, verdict,
                detail[:60].replace('"', "'").replace("\\n", " "), verdict,
                datetime.date.today().isoformat()))'''
if "Every line of the comment carries its own" in text:
    print("  the writer is already fixed")
else:
    assert OLD in text, "the deny block is not as this patch expects"
    text = text.replace(OLD, NEW, 1)

# ---------------------------------------------------------------- and it must never write unparseable YAML
OLD = '''    io.open(POLICY + ".bak-guard", "w", encoding="utf-8").write(text)
    io.open(POLICY, "w", encoding="utf-8", newline="\\n").write(
        text.replace("\\ndeny:\\n", "\\ndeny:\\n" + entry, 1))'''
NEW = '''    fresh = text.replace("\\ndeny:\\n", "\\ndeny:\\n" + entry, 1)
    # Parse before writing. Twice tonight a tool of mine left this file unreadable for every other tool;
    # a failed check costs one skipped deny, an unparseable policy costs the whole rig.
    try:
        import yaml as _yaml
        _yaml.safe_load(fresh)
    except Exception as error:                                    # noqa: BLE001
        say("  [!!] the deny entry would not parse (%s) - the policy is untouched" % str(error)[:70])
        return False
    io.open(POLICY + ".bak-guard", "w", encoding="utf-8").write(text)
    io.open(POLICY, "w", encoding="utf-8", newline="\\n").write(fresh)'''
if "Parse before writing" in text:
    print("  the writer already checks itself")
else:
    assert OLD in text, "the write step is not as this patch expects"
    text = text.replace(OLD, NEW, 1)

ast.parse(text)
io.open(GUARD, "w", encoding="utf-8", newline="\n").write(text)
print("  model-guard prefixes every comment line and parses what it writes")
