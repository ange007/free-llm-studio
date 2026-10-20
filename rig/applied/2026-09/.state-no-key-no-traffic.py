# -*- coding: utf-8 -*-
"""A provider without a key cannot have produced traffic - so stop letting a name collision say it did.

Traffic is attributed by the first segment of the model name in the spend log, which is normally the
provider. It is not always: OpenCode Zen resells other vendors under their own names, so today's log holds

    poolside|17     cohere|19

and both are OpenCode's routes. The moment `poolside` and `cohere` became registry entries of their own,
provider-state read those rows as ours and reported 17 calls against an account that does not exist.

Two fixes, in the order they matter:

* **no key, no traffic** - if the provider needs a key and none is present, its counters are zero whatever
  the log says. This is true by construction and it closes the whole class of collision, not just these two;
* a connected account (Copilot, Codex, Vertex) stops claiming `secret: False`. That flag means "needs no
  credential at all", which is the local-provider case; a connected account needs a sign-in, so with no
  credential it must read as **not added** rather than "waiting" for traffic that can never arrive.
"""
import ast
import io
import json

TOOL = "/usr/local/bin/provider-state"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused

text = lf(io.open(TOOL, encoding="utf-8").read())

OLD = lf('''        row = spend.get(basket) or {}''')
NEW = lf('''        row = spend.get(basket) or {}
        if needs_key and not key_present:
            # Traffic is attributed by the first segment of the model name, and that name is not always a
            # provider of ours: OpenCode Zen resells under the vendors' own names, so the log holds
            # `poolside/...` and `cohere/...` rows that belong to OpenCode. Without a key nothing of ours
            # could have called this provider, so the counters are zero regardless of what matched.
            row = {}''')
if "OpenCode Zen resells under the vendors" in text:
    print("  the tool already refuses traffic without a key")
else:
    assert OLD in text, "the spend lookup is not where this patch expects it"
    text = text.replace(OLD, NEW, 1)
    ast.parse(text)
    io.open(TOOL + ".bak-nokey", "w", encoding="utf-8").write(io.open(TOOL, encoding="utf-8").read())
    io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
    print("  a provider with no key now reports no traffic")

# ---- and the registry: a connected account is not a keyless provider
for registry in ("/etc/litellm/providers-registry.json", "/mnt/mega/free-llm/docs/providers-registry.json"):
    try:
        data = json.load(io.open(registry, encoding="utf-8"))
    except OSError:
        continue                                                   # the other host holds the other copy
    changed = 0
    for item in data.get("providers") or []:
        if item.get("auth") == "connected_account" and item.get("secret") is False:
            # `secret: False` is the local-provider flag: nothing to hold. A connected account does need a
            # credential, it just is not a string a person can paste - so it reads as "not added" until the
            # sign-in has happened, which is the honest answer.
            del item["secret"]
            item["credential"] = "a sign-in through the vendor's own device flow, not a key to paste"
            changed += 1
    if changed:
        io.open(registry, "w", encoding="utf-8", newline="\n").write(
            json.dumps(data, ensure_ascii=False, indent=1))
    print("  %s: %d connected account(s) corrected" % (registry.split("/")[2], changed))
