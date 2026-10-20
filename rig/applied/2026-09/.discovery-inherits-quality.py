# -*- coding: utf-8 -*-
"""A discovered model with no quality can never lead a tier, so Cerebras arrived and changed nothing.

Discovery writes what a provider claims: an id, sometimes a context length, sometimes a tools flag. It does
not write a quality number, because inventing one would be a lie - and without one the planner drops the
model below every rated candidate, which is why `cerebras` appeared in the catalogue with three models and
in the plan with none.

But two of those three models are already in the catalogue under another provider, with a quality the
ratings index gave them: `gpt-oss-120b` through Groq, `gemma-4-31b` through Google and NIM. The same model
id is the same weights - that is the assumption `twin_first` already routes on - so the number transfers,
marked as inherited and with the basket it came from. What does not transfer is anything **measured**
(latency, tool-call rate): those belong to the route, and the route is new.

Also written here: the limits Cerebras documents, into the policy, because the planner reads the policy and
not the registry. Without them the capacity is unknown and `unknown_capacity_grace` keeps the models out of
the primary slot anyway.
"""
import ast
import io
import json

TOOL = "/usr/local/bin/provider-discover"
POLICY = "/etc/litellm/providers.yaml"
CATALOGUE = "/etc/litellm/model-catalog.json"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused

# ---------------------------------------------------------------- inherit the rating
text = lf(io.open(TOOL, encoding="utf-8").read())
OLD = lf('''    rows = normalise(payload, item["id"])''')
NEW = lf('''    rows = normalise(payload, item["id"])
    rows = inherit_quality(rows)''')
if "inherit_quality(rows)" not in text:
    assert OLD in text, "the discover body is not as expected"
    text = text.replace(OLD, NEW, 1)

HELPER = lf('''
def inherit_quality(rows):
    """Give a discovered model the quality the ratings index already gave that model elsewhere.

    The same id is the same weights - the assumption the planner's twin-fallback already relies on - so a
    number the index produced for `gpt-oss-120b` through Groq is the number for `gpt-oss-120b` through
    Cerebras. It is marked as inherited, with the basket it came from, and nothing **measured** is copied:
    latency and tool-call rate belong to the route, not to the model.
    """
    if not rows:
        return rows
    try:
        catalogue = json.load(io.open(CATALOGUE, encoding="utf-8"))
    except Exception:                                             # noqa: BLE001
        return rows

    known = {}
    for basket, items in (catalogue.get("models") or {}).items():
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict) or not item.get("quality"):
                continue
            key = str(item.get("id") or "").split("/")[-1].split(":")[0].lower()
            if key and key not in known:
                known[key] = (float(item["quality"]), basket)

    taken = 0
    for row in rows:
        if row.get("quality"):
            continue
        key = str(row.get("id") or "").split("/")[-1].split(":")[0].lower()
        hit = known.get(key)
        if not hit:
            continue
        row["quality"] = hit[0]
        row["quality_inherited_from"] = hit[1]
        taken += 1
    if taken:
        say("      %d of them inherit a rating from the same model under another provider" % taken)
    return rows

''')
if "def inherit_quality(" not in text:
    text = text.replace(lf("\ndef discover("), HELPER + lf("\ndef discover("), 1)

if 'CATALOGUE = "/etc/litellm/model-catalog.json"' not in text:
    print("  [!!] CATALOGUE is not defined in the tool")

ast.parse(text)
io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
print("  discovery inherits a rating where the same model is already rated")

# ---------------------------------------------------------------- the limits Cerebras documents
text = io.open(POLICY, encoding="utf-8").read()
import re

WANT = {
    "provider_rpm": ("cerebras", 30, "documented free tier: 30 requests a minute"),
    "provider_tpm": ("cerebras", 60000, "documented free tier: 60k tokens a minute"),
    "capacity": ("cerebras", 14400, "documented free tier: 14,400 requests a day"),
    "provider_request_cap": ("cerebras", 2000, "our own ceiling, well under what it gives"),
}
added = []
for key, (name, value, why) in WANT.items():
    block = re.search(r"^%s:\n((?:  .*\n|\n)*)" % re.escape(key), text, re.M)
    entry = "  %s: %d   # %s\n" % (name, value, why)
    if block:
        if re.search(r"^  %s:" % re.escape(name), block.group(1), re.M):
            continue
        text = text.replace(block.group(0), block.group(0).rstrip("\n") + "\n" + entry, 1)
    else:
        text = text.rstrip("\n") + "\n\n%s:\n%s" % (key, entry)
    added.append(key)

if added:
    io.open(POLICY + ".bak-cerebras", "w", encoding="utf-8").write(
        io.open(POLICY, encoding="utf-8").read())
    io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text)
    import yaml
    yaml.safe_load(io.open(POLICY, encoding="utf-8").read())
    print("  cerebras limits written into the policy: %s" % ", ".join(added))
else:
    print("  cerebras limits were already there")
