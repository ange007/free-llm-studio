"""Turn on the LiteLLM features we pay for in versions but never used.

Router in 1.99 offers 54 options; the config used 8. Below are the ones that answer a problem this rig
actually has — each with the evidence, and nothing "because it exists".

  1. **maximum_spend_logs_retention_period** — the spend database is 132 MB of dump and nothing ever
     trims it. Our own tools never look further back than a day (`llm-stats 1`, `llm-stats 24`) and
     `model-usage` reads per-day peaks, so a month of history is generous.

  2. **background_health_checks + enable_health_check_routing** — every night `model-widen` collects
     503 / 404 / 401 from providers, and the router only learns a route is dead by failing a real
     request on it. A background check plus health-aware routing moves that cost off the work.

  3. **provider_budget_config: openrouter 0** — the owner's decision of 04.09.2026 is "OpenRouter on
     free models only". Today that is enforced by *our planner's* policy file, so a hand-written alias
     pointing at a paid OpenRouter model would still spend (it happened: $5.06 in one night on
     qwen3.8-27b). A provider budget makes the gateway itself refuse, whatever the config says.

  4. **content_policy_fallbacks** — `retry_policy` already counts content-policy errors, but there was
     no chain to move to. Measured on this rig: `403 DataPolicyError` from a subscription model, and
     Gemini refusing on safety. Retrying the same deployment cannot help; the next one can.

  5. **allowed_fails_policy** — a flat `allowed_fails: 4` treats a rate limit like an internal error.
     A 429 means "not now" and the route is fine; a 500 means the route is not. They should not spend
     the same budget of patience.

Deliberately NOT set, with reasons — so the next reader does not "fix" it:

  * **routing_strategy** (latency-based / usage-based) — every alias here holds exactly ONE deployment;
    the strategies choose *between* deployments of one alias. Nothing to choose, so nothing to gain.
  * **enable_weighted_failover / model_group_affinity_config / deployment_affinity_ttl_seconds** —
    same reason.
  * **cache_responses** — the work is agentic, prompts almost never repeat verbatim, and a stale answer
    is worse than a slow one.
"""
import pathlib

import yaml

PATH = pathlib.Path('/etc/litellm/config.yaml')
BACKUP = pathlib.Path('/etc/litellm/config.yaml.bak-unusedfeatures')

text = PATH.read_text(encoding='utf-8')
BACKUP.write_text(text, encoding='utf-8')

config = yaml.safe_load(text)
router = config.setdefault('router_settings', {})
general = config.setdefault('general_settings', {})

changed = []

if 'maximum_spend_logs_retention_period' not in general:
    general['maximum_spend_logs_retention_period'] = '30d'
    changed.append('general: тримати спенд-логи 30 днів (база вже 132 МБ, наші інструменти глибше за добу не дивляться)')

if 'background_health_checks' not in general:
    general['background_health_checks'] = True
    general['health_check_interval'] = 900
    changed.append('general: фонові перевірки здоровʼя кожні 15 хв')

if 'enable_health_check_routing' not in router:
    router['enable_health_check_routing'] = True
    router['health_check_staleness_threshold'] = 3600
    changed.append('router: маршрутизація з оглядом на перевірку здоровʼя')

if 'provider_budget_config' not in router:
    # A hard zero, not a small number: the decision is "free models only", and a budget of nothing is
    # the only value that cannot be spent by accident.
    router['provider_budget_config'] = {'openrouter': {'budget_limit': 0, 'time_period': '1d'}}
    changed.append('router: бюджет openrouter = 0 (рішення власника, тепер стоїть у шлюзі, а не лише в нашій політиці)')

if 'content_policy_fallbacks' not in router:
    router['content_policy_fallbacks'] = [
        {'reasoning': ['reasoning-fb1', 'reasoning-fb2']},
        {'code': ['code-fb1', 'code-fb2']},
        {'review': ['review-fb1', 'review-fb2']},
        {'plan': ['plan-fb1', 'plan-fb2']},
    ]
    changed.append('router: ланцюг на відмову за політикою вмісту (403 DataPolicyError, safety від Gemini)')

if 'allowed_fails_policy' not in router:
    router['allowed_fails_policy'] = {
        'RateLimitErrorAllowedFails': 100,      # «поки що ні» - маршрут цілий
        'InternalServerErrorAllowedFails': 2,   # маршрут не цілий
        'TimeoutErrorAllowedFails': 3,
        'AuthenticationErrorAllowedFails': 0,   # ключ або доступ - виправляють люди, не повтори
        'ContentPolicyViolationErrorAllowedFails': 2,
    }
    changed.append('router: терпіння окремо за типом помилки (429 - не те саме, що 500)')

PATH.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False, width=120), encoding='utf-8')

for line in changed:
    print(' +', line)

print('змінено:', len(changed), '| копія:', BACKUP.name)
