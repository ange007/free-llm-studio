# -*- coding: utf-8 -*-
"""The last gate: a provider with a key, models and ratings was still not in `enabled`.

Everything else was in place for Cerebras - the key worked, discovery wrote three models, the ratings
transferred (`qwen-3.8-27b` at 69, above the agent floor), the planner learned the route - and it still never
appeared in a plan, because `providers.yaml` carries a plain list:

    enabled: [google, mistral, nim, ollama, groq, openrouter-free]

and nothing adds to it. So "I added the key and nothing happened" was exactly right, four steps deep.

Two changes:

* `cerebras` and `llm7` are enabled now: both have a key, models and inherited ratings;
* **`provider-apply` enables a provider when it applies its key.** Adding a provider from the panel has to
  mean it can be used; a list nobody updates is a trap that only shows up as an absence.

Enabling is not the same as routing to it: the quality floor, the capacity rules and `agent_unfit` still
decide what any tier does with it.
"""
import ast
import io
import re

POLICY = "/etc/litellm/providers.yaml"
APPLY = "/usr/local/bin/provider-apply"

# ---------------------------------------------------------------- the two that were ready and waiting
text = io.open(POLICY, encoding="utf-8").read()
match = re.search(r"^enabled:\s*\[([^\]]*)\]", text, re.M)
if not match:
    print("  [!!] `enabled` is not a single-line list - check by hand")
else:
    have = [name.strip() for name in match.group(1).split(",") if name.strip()]
    want = [name for name in ("cerebras", "llm7") if name not in have]
    if not want:
        print("  both were already enabled")
    else:
        fresh = have + want
        text = text[:match.start()] + "enabled: [%s]" % ", ".join(fresh) + text[match.end():]
        io.open(POLICY + ".bak-enabled", "w", encoding="utf-8").write(
            io.open(POLICY, encoding="utf-8").read())
        io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text)
        print("  enabled += %s -> %s" % (", ".join(want), ", ".join(fresh)))

# ---------------------------------------------------------------- and never again by hand
text = io.open(APPLY, encoding="utf-8").read()
HELPER = '''
def enable(provider, item):
    """Put a provider into `enabled`, or its key, models and ratings are all decoration.

    `enabled` is a plain list in the policy and nothing used to add to it, so a provider added from the panel
    was configured, discovered, rated - and never a candidate. Enabling is not routing: the quality floor,
    the capacity rules and `agent_unfit` still decide what happens next.
    """
    basket = item.get("allowance") or provider
    text = io.open(POLICY, encoding="utf-8").read()
    match = re.search(r"^enabled:\\s*\\[([^\\]]*)\\]", text, re.M)
    if not match:
        return "could not read `enabled` - add %s by hand" % basket
    have = [name.strip() for name in match.group(1).split(",") if name.strip()]
    if basket in have:
        return None
    fresh = text[:match.start()] + "enabled: [%s]" % ", ".join(have + [basket]) + text[match.end():]
    try:
        import yaml as _yaml
        _yaml.safe_load(fresh)
    except Exception as error:                                     # noqa: BLE001
        return "enabling %s would break the policy (%s)" % (basket, str(error)[:50])
    io.open(POLICY + ".bak-enable", "w", encoding="utf-8").write(text)
    io.open(POLICY, "w", encoding="utf-8", newline="\\n").write(fresh)
    return "enabled %s" % basket

'''
if "def enable(" not in text:
    text = text.replace("\ndef register(", HELPER + "\ndef register(", 1)
    print("  enable() added to provider-apply")

OLD = '''        note = register(provider, item)
        if note:
            out["did"].append(note)'''
NEW = '''        note = register(provider, item)
        if note:
            out["did"].append(note)
        # A key that is not in `enabled` buys nothing: the provider is configured and never a candidate.
        note = enable(provider, item)
        if note:
            out["did"].append(note)'''
if "A key that is not in `enabled`" not in text:
    assert OLD in text, "the apply branch is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  apply enables the provider it just configured")

ast.parse(text)
io.open(APPLY, "w", encoding="utf-8", newline="\n").write(text)
print("  provider-apply parses")
