"""The primary model of a tier must clear the tier's real floor, not the discounted one.

`eligible()` lowers `min_quality` by `quality_relief` (10) for any free model. The reason it exists is
sound and written down: a free model slightly under the bar, with the daily volume the tier needs,
beats paying for one. But it was applied to the **whole pool**, and the pool's top element becomes the
tier's primary — so a discount meant for depth decided the head.

Measured 04.09.2026: with `reasoning` raised to `agentic >= 70`, `model-plan` still proposed
`minimax-m3` as primary — agentic **63.5**, i.e. inside the relief window, not over the bar. The tier
that every canvas agent runs on would have been decided by a discount.

Fix: after ranking, partition into "clears the undiscounted floor" and "only clears it with relief",
and put the first group in front. Nothing is dropped — a relieved model still serves as a fallback,
which is what the relief was for — and the ordering inside each group is untouched, so every existing
weight, probe result and bench tie-break still applies.
"""
import pathlib

PATH = pathlib.Path('/usr/local/bin/model-plan')
source = PATH.read_text(encoding='utf-8')

if 'def clears_strict_floor' in source:
    raise SystemExit('already patched')

HELPER = '''def clears_strict_floor(item, tier, pol, tier_name=""):
    """Does this model clear the tier's floor WITHOUT the free-model relief?

    Used to keep a relieved model out of first place. The relief (`quality_relief`) exists so that a
    free model just under the bar can hold the deep end of a chain instead of the local 8B; it was
    never meant to choose the model that does the work. Measured case: `reasoning` at `agentic >= 70`
    still proposed minimax-m3 at 63.5 as primary.
    """
    floor = (tier or {}).get("min_quality") or 0
    if not floor:
        return True
    have, _cat = rating_of(item, tier_name, tier)
    if have is None:
        have = item.get("quality")
    if have is None:
        # Unranked but measured at our size: `eligible()` already decided that case on our own
        # evidence, so do not overrule it here.
        return True
    return have >= floor


'''

ANCHOR = 'def volume_reserve(name, tier, models, pol, picked):'

if ANCHOR not in source:
    raise SystemExit('anchor for the helper not found')

source = source.replace(ANCHOR, HELPER + ANCHOR, 1)

PARTITION_ANCHOR = """    # Round-robin by provider: best of each, then second best of each. Two links in a row never share a
    # service — that is what a fallback is for — but a good provider can appear more than once in a chain."""

PARTITION = """    # A model that only qualifies through the free-model relief must not lead the tier. Order inside
    # each group is preserved, so every weight, probe and bench tie-break above still stands.
    strict = [m for m in ranked if clears_strict_floor(m, tier, pol, name)]
    relieved = [m for m in ranked if m not in strict]
    if strict and relieved:
        ranked = strict + relieved

""" + PARTITION_ANCHOR

if PARTITION_ANCHOR not in source:
    raise SystemExit('anchor for the partition not found')

source = source.replace(PARTITION_ANCHOR, PARTITION, 1)

PATH.write_text(source, encoding='utf-8')
print('model-plan: head pick now clears the undiscounted floor')
