"""A tier that needs two calls a day must not demote a model for having an unpublished price.

Measured 04.09.2026, from `model-plan`'s own log for the planning tier:

    == plan  (quality, мінімальна якість 65)
       місткість основної: від 1 запитів/добу (пік 2/добу, частка основної 60%)
       углиб ланцюга: qwen3.7-max (добова норма)
       основна  minimaxai/minimax-m3   бал 0.50 | reasonin ~33% бенч 60%  ліміт 100%
       фолбек 1 qwen3.7-max            бал 0.71 | reasonin  93% бенч 100% ліміт   0%

The tier needs **one** request a day. `qwen3.7-max` scores 0.71 against the primary's 0.50, is the only
model in the rack that passes all seven of our code tasks (7/7, measured today), and still sits behind
it — because its capacity reads 0.

Capacity 0 is not a measurement here. It is `measures()` refusing to grant a subscription model the
free-lane allowance when its price is unpublished, so the purse cannot be drained by the most expensive
models. That guard is right for a tier taking hundreds of calls; for a tier taking two, it throws away
the best model we have to protect a few cents.

So the demotion now has a floor: when the tier's own requirement is small, an unknown capacity is no
longer treated as zero. The number is deliberately conservative — twenty calls a day of an unpriced
model is a risk worth the best planner; two hundred is not.
"""
import pathlib

PATH = pathlib.Path('/usr/local/bin/model-plan')
source = PATH.read_text(encoding='utf-8')

if 'unknown_capacity_grace' in source:
    raise SystemExit('already patched')

OLD = """    demoted = []
    for prov in order:
        tries = len(by_provider[prov])
        while tries and by_provider[prov] and (by_provider[prov][0].get("capacity") or 0) < need:"""

NEW = """    demoted = []
    # A small requirement does not justify demoting a model whose capacity is merely unknown. `measures()`
    # withholds the subscription's free-lane allowance from models with no published price, so their
    # capacity reads 0 — which is a guard against draining the purse over hundreds of calls, not a
    # measurement. At two calls a day it cost us the only model that passes 7/7 of our own tasks.
    grace = int((pol.get("unknown_capacity_grace") or 20))
    unknown_ok = need <= grace

    def capacity_blocks(m):
        cap = m.get("capacity") or 0
        if cap >= need:
            return False
        if unknown_ok and not m.get("capacity") and m.get("purse_unknown"):
            return False
        return True

    for prov in order:
        tries = len(by_provider[prov])
        while tries and by_provider[prov] and capacity_blocks(by_provider[prov][0]):"""

if OLD not in source:
    raise SystemExit('anchor not found - read the demotion loop before editing')

PATH.write_text(source.replace(OLD, NEW, 1), encoding='utf-8')
print('model-plan: unknown capacity no longer demotes on a low-volume tier')
