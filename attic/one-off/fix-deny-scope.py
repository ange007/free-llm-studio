"""Teach the deny list to name a route, not just a model — and record two owner decisions.

Three things, all from the same afternoon.

**1. A deny entry bans a model everywhere, even where it was never measured.**

    glm-5.2:
      # Заміряно тричі на NIM: 130 с, 25 с, >40 с … Маршрут через mistral не міряний — не чіпаю.
      reason: на NIM 25-130 с на відповідь — зависання, а не роздуми

The author felt the gap and wrote it into the comment. Measured today on the subscription route:
`opencode-go:glm-5.2` scores **6/7 in 40 s total** (~5.7 s per task) and has the best agentic rating we
can reach (80.8) — it is now the live `reasoning` tier by hand. But `denied()` matches on the model id
alone, so the generator could never converge on it. `providers:` now scopes a deny the same way
`tiers:` already does.

**2. Models that train on our data stay out — owner decision, 04.09.2026.**

`muse-spark-1.2-contributor` is already denied for exactly this ("наш код був за один збій основної від
того, щоб стати чиїмось навчальним набором"). Last night's probe found **1.3**, which is not covered by
that entry and so gets retried every night. Denied by the `-contributor` suffix instead of by version,
because that is what the family calls the data-collecting variants.

**3. OpenRouter stays free-only — owner decision, 04.09.2026.** Paid is already `false` after it burned
$5.06 in a night; the decision is now written down as a decision rather than an incident, with the
reason: the paid lane is the OpenCode subscription.
"""
import pathlib

PLAN = pathlib.Path('/usr/local/bin/model-plan')
PROVIDERS = pathlib.Path('/etc/litellm/providers.yaml')

# --- 1. provider scoping in denied() -------------------------------------------------------------
plan = PLAN.read_text(encoding='utf-8')

OLD = """        where = rule.get("tiers")
        if not where or tier_name in where:
            return rule.get("reason") or "заборонено політикою\""""

NEW = """        # A deny may name the routes it applies to. Without this, one slow provider bans a model
        # everywhere: glm-5.2 was banned for 25-130 s answers on NIM while the same model answers in
        # ~6 s through the subscription, which is where it is now the primary agent tier.
        routes = rule.get("providers")
        if routes and item.get("provider") not in routes:
            continue
        where = rule.get("tiers")
        if not where or tier_name in where:
            return rule.get("reason") or "заборонено політикою\""""

if 'rule.get("providers")' in plan:
    print('model-plan: provider scoping вже є')
elif OLD not in plan:
    raise SystemExit('model-plan: anchor for denied() not found')
else:
    PLAN.write_text(plan.replace(OLD, NEW, 1), encoding='utf-8')
    print('model-plan: deny тепер може називати маршрут')

# --- 2 + 3. providers.yaml ------------------------------------------------------------------------
providers = PROVIDERS.read_text(encoding='utf-8')

GLM_OLD = """  glm-5.2:
    # Заміряно тричі на NIM: 130 с (08-07), 25 с (08-08), >40 с (08-11). Агентний крок такого не витримує
    # на жодному рівні, тож правило більше не обмежене швидкими. Маршрут через mistral не міряний — не чіпаю.
    reason: на NIM 25-130 с на відповідь — зависання, а не роздуми"""

GLM_NEW = """  glm-5.2:
    # Заміряно тричі на NIM: 130 с (08-07), 25 с (08-08), >40 с (08-11). Агентний крок такого не витримує.
    # Заборона тепер названа маршрутом, а не моделлю: через підписку та сама glm-5.2 дає 6/7 за 40 с
    # усього (≈5.7 с на задачу, заміряно 04.09.2026) і має найвищу агентність, до якої ми дістаємось -
    # 80.8. Саме вона тримає живий рівень `reasoning`.
    reason: на NIM 25-130 с на відповідь — зависання, а не роздуми
    providers: [nim]"""

if 'providers: [nim]' in providers:
    print('providers.yaml: glm-5.2 вже прив’язана до маршруту')
elif GLM_OLD not in providers:
    print('providers.yaml: ЯКОРЯ glm-5.2 НЕМА - подивись руками')
else:
    providers = providers.replace(GLM_OLD, GLM_NEW, 1)
    print('providers.yaml: заборону glm-5.2 обмежено маршрутом nim')

MUSE_OLD = """  muse-spark-1.2-contributor:"""

MUSE_NEW = """  # Рішення власника 04.09.2026: моделі, які вчаться на наших даних, не пускаємо. Заборона стоїть на
  # суфіксі `-contributor`, а не на версії: саме так ця сімʼя називає варіанти, що збирають дані, і
  # нічна проба щоразу знаходила наступну версію (1.3), не покриту записом про 1.2.
  -contributor:
    reason: збирає наші дані для навчання — рішення власника 04.09.2026
  muse-spark-1.2-contributor:"""

if '-contributor:\n    reason: збирає наші дані' in providers:
    print('providers.yaml: заборона на -contributor вже є')
else:
    providers = providers.replace(MUSE_OLD, MUSE_NEW, 1)
    print('providers.yaml: заборонено всі -contributor')

OR_OLD = """  openrouter: false   # ВИМКНЕНО 2026-08-18: за ніч витратило $5.06 реальних грошей на qwen3.8-27b"""

OR_NEW = """  # Рішення власника 04.09.2026: OpenRouter лишається лише на безкоштовних моделях. Платна смуга в
  # нас одна - підписка OpenCode. Тобто це вже не наслідок інциденту, а вибір: не вмикати.
  openrouter: false   # ВИМКНЕНО 2026-08-18: за ніч витратило $5.06 реальних грошей на qwen3.8-27b"""

if 'Рішення власника 04.09.2026: OpenRouter' in providers:
    print('providers.yaml: рішення про OpenRouter уже записано')
elif OR_OLD not in providers:
    print('providers.yaml: ЯКОРЯ openrouter НЕМА')
else:
    providers = providers.replace(OR_OLD, OR_NEW, 1)
    print('providers.yaml: рішення про OpenRouter записано')

PROVIDERS.write_text(providers, encoding='utf-8')

import yaml

yaml.safe_load(PROVIDERS.read_text(encoding='utf-8'))
print('providers.yaml: yaml OK')
