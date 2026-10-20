"""A flat-rate subscription is not "paid per call" — let its models lead a tier.

The last link in the chain that kept the best models we own out of every primary slot:

    smart, rest = [], []
    for m in picked:
        if (m.get("provider") not in paid and m.get("provider") != "ollama" ...

`paid` is every provider with `paid: true`, which includes `opencode-go`. So the "smarter first" rule —
the one that puts intelligence ahead of reflexes on thinking tiers — skipped every subscription model
by construction. That is why `plan` reported

    розумніша вперед: minimaxai/minimax-m3   рейтинг 64.0

and put it ahead of `qwen3.7-max` (rating 78, score 0.71 against 0.50, the only model in the rack that
passes 7/7 of our own code tasks) on a tier whose measured demand is **two calls a day**.

The rule's intent is sound: do not hoist something that bills per call ahead of a free model. But the
OpenCode subscription is $10/month flat — the per-call price is zero, and the owner's decision of
04.09.2026 is that it *is* our paid lane, with OpenRouter staying free-only. What actually bounds it is
the purse, and the purse is already enforced separately by `purse_capacity()` plus the tier's own
capacity requirement.

So flat-rate providers are named in policy and treated as non-per-call here. Nothing else about `paid`
changes: `openrouter` stays off, and a genuinely per-call provider still cannot jump the queue.
"""
import pathlib

PLAN = pathlib.Path('/usr/local/bin/model-plan')
PROVIDERS = pathlib.Path('/etc/litellm/providers.yaml')

plan = PLAN.read_text(encoding='utf-8')

OLD = """    paid = {p for p, ok in (pol.get("paid") or {}).items() if ok}
    ceiling = patience_for(name, tier, (tier or {}).get("want") if isinstance(tier, dict) else None)"""

NEW = """    # A flat-rate subscription does not bill per call, so it is not what this rule guards against.
    # Without this, every model behind the $10/month plan was excluded from "smarter first" — including
    # the only one that passes 7/7 of our own tasks — and a tier needing two calls a day was led by a
    # weaker model. The purse is bounded elsewhere (purse_capacity + the tier's capacity floor).
    flat = set(pol.get("flat_rate_providers") or ())
    paid = {p for p, ok in (pol.get("paid") or {}).items() if ok and p not in flat}
    ceiling = patience_for(name, tier, (tier or {}).get("want") if isinstance(tier, dict) else None)"""

if 'flat_rate_providers' in plan:
    print('model-plan: вже враховує підписку')
elif OLD not in plan:
    raise SystemExit('model-plan: anchor not found')
else:
    PLAN.write_text(plan.replace(OLD, NEW, 1), encoding='utf-8')
    print('model-plan: підписка більше не рахується як «платить за виклик»')

providers = PROVIDERS.read_text(encoding='utf-8')

ANCHOR = """# Платні сервіси окремо: увімкнення означає згоду витрачати гроші."""

ADDITION = """# Провайдери з фіксованою платою: за виклик у них ціна нульова, обмежує лише місячний гаманець.
# Для правила «розумніша вперед» вони не є «платними за виклик» - інакше найкращі моделі, які ми маємо,
# ніколи не стають основними на жодному рівні (заміряно 04.09.2026: рівень `plan` із попитом 2 запити
# на добу вела слабша модель, бо qwen3.7-max ішла в цей виняток).
flat_rate_providers: [opencode-go]

# Наскільки малий попит рівня виправдовує модель із невідомою місткістю (нижче - див. `measures()`:
# підписковій моделі без опублікованої ціни добова норма не дається навмисно). Двадцять викликів на
# добу непріцінованої моделі - виправданий ризик за найкращого планувальника; двісті - ні.
unknown_capacity_grace: 20

""" + ANCHOR

if 'flat_rate_providers:' in providers:
    print('providers.yaml: вже є')
elif ANCHOR not in providers:
    raise SystemExit('providers.yaml: anchor not found')
else:
    PROVIDERS.write_text(providers.replace(ANCHOR, ADDITION, 1), encoding='utf-8')
    print('providers.yaml: підписку названо фіксованою, поріг невідомої місткості - 20/добу')

import yaml

yaml.safe_load(PROVIDERS.read_text(encoding='utf-8'))
print('providers.yaml: yaml OK')
