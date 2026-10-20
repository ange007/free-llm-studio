# -*- coding: utf-8 -*-
"""The same head through a different door beats a worse head through the same one.

Tonight `code`, `review` and `reasoning` all died on one NIM 429 at once, because all three led with
`nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b` - and the identical model is also served by OpenRouter
(`openrouter/nvidia/nemotron-3-ultra-550b-a55b:free`, 1000k context, in our catalogue at the same quality),
on a completely separate allowance. Both routes were in the config; not one lane used the second.

The planner already refuses to put the same **provider** twice in a row - "when a provider is having a bad
hour, every model behind it is having a bad hour". This adds the other half of that thought: when the primary
exists behind another provider, that twin is the **first** fallback. It is the strongest fallback available by
definition - the same weights, the same measurements - and it fails independently.

Deliberately placed at the call site rather than inside `chain_for`: that function carries a dozen tuned
ordering rules and this needs to know nothing about them. It takes the chain as chosen and moves one link.
"""
import ast
import io

TOOL = "/usr/local/bin/model-plan"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(TOOL, encoding="utf-8").read())

HELPER = lf('''
def twin_first(picked, models):
    """Put the primary's copy from another provider at the head of the fallbacks.

    A twin is the same model id served elsewhere: `nvidia/nemotron-3-ultra-550b-a55b` on NIM and
    `nvidia/nemotron-3-ultra-550b-a55b:free` on OpenRouter are the same weights on two allowances. As a
    fallback it beats everything else in the chain - identical quality, identical measurements, and it does
    not fail at the same moment.

    Nothing else is reordered, and a twin already in the chain is only moved, never duplicated.
    """
    if not picked:
        return picked

    def base(model_id):
        # `:free`, `:extended` and the like are OpenRouter's variant suffixes, not different models.
        name = str(model_id or "").split(":")[0]
        return name.rsplit("/", 1)[-1].lower()

    head = picked[0]
    want = base(head.get("id"))
    if not want:
        return picked

    everything = []
    for group in (models or {}).values():
        if isinstance(group, list):
            everything += [item for item in group if isinstance(item, dict)]

    twins = [item for item in everything
             if base(item.get("id")) == want and item.get("provider") != head.get("provider")]
    if not twins:
        return picked

    # If one is already in the chain, move it up; otherwise take the best-scoring one.
    inside = [item for item in picked[1:] if base(item.get("id")) == want]
    twin = inside[0] if inside else max(twins, key=lambda item: (item.get("quality") or 0))
    rest = [item for item in picked[1:] if item is not twin]
    print("   the same model through another provider is the first fallback: %s (%s)"
          % (str(twin.get("id"))[:44], twin.get("provider")))
    return [head, twin] + rest

''')

if "def twin_first(" not in text:
    anchor = lf("\ndef pinned_head(")
    assert anchor in text, "the anchor for the helper moved"
    text = text.replace(anchor, HELPER + anchor, 1)
    print("  twin_first() added")

OLD = lf('''    for alias, picked in plan.items():
        if not picked:
            continue''')
NEW = lf('''    for alias, picked in plan.items():
        if not picked:
            continue
        # Before the chain is written: the primary's twin on another provider, if there is one, leads the
        # fallbacks. Three lanes died on one 429 tonight while exactly such a twin sat unused in the config.
        picked = twin_first(picked, cat.get("models") if isinstance(cat, dict) else None)''')
if "twin_first(picked," not in text:
    assert OLD in text, "the plan loop is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  the chain builder consults it")

ast.parse(text)
io.open(TOOL + ".bak-twin", "w", encoding="utf-8").write(lf(io.open(TOOL, encoding="utf-8").read()))
io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
print("  model-plan parses")
