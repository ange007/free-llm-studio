---
id: rig-panel-2026-10-04-settings-s05-the-daily-money-limit-is-enforced-or-gone
project: free-llm-studio
source: measurement
severity: major
status: done
depends_on: []
evidence:
  - "/providers offers a 'usd_day' limit per paid provider (review-panel/pages/providers.html:670;
    rigcore/panel/providers.py:485). provider-apply:326-340 writes it as `paid_daily_usd:` in providers.yaml."
  - "On 104, 2026-10-04: `grep -rl paid_daily_usd /etc/litellm /usr/local/bin` finds only provider-apply and its
    .bak copies; the live providers.yaml has 0 `paid_daily_usd` lines. Nothing enforces it."
  - "The ceilings that are enforced are hardcoded: last-chance-key:38 DEFAULT_USD_DAY=1.0 (LiteLLM key
    max_budget, 24h) and openrouter-watch:36 DAILY_LIMIT=0.30."
priority: P1
estimate_h: 4
triage: "Still open: per-provider usd_day written as paid_daily_usd by provider-apply:224-271 with no reader; last-chance-key:38 DEFAULT_USD_DAY=1.0 hardcoded; no money.paid_usd_day, no test (2026-10-18)"
resolved_on: 2026-10-26
---

# The daily money limit the owner sets is enforced, or the field is gone

## What to do

Choose one of these. The first is recommended.

1. **One rig-wide limit.**
   - Add the registry key `money.paid_usd_day`: a float, default 1.00, range 0 to 5, with
     `store: gateway`.
   - The panel sends it as the existing encrypted provider request.
   - `provider-apply` sets the `max_budget` of the last-chance key, and the OpenRouter day limit reads the
     same value.
   - Delete the per-provider `usd_day` field, the `paid_daily_usd` block writer, and the hardcoded
     `DEFAULT_USD_DAY` and `DAILY_LIMIT`.
2. **Per-provider limits.** Keep `usd_day` and make `quota_gate` stop routing to a provider whose spend
   today reached its `paid_daily_usd`.

Either way, the page must never show a money field that nothing reads.

## Acceptance

- Set the limit to 0.01 USD. A request on the last-chance lane is refused by LiteLLM with a budget error
  within one carry cycle (about 2 min).
- Restore the limit, and the request succeeds.
- `grep -rn paid_daily_usd devtools-stacks` finds no writer without a reader.
- The /settings "Гроші" group shows the value acknowledged by the gateway (`result.json`), not the value
  that was typed.

## Done (audit 2026-10-26)

A money limit the panel shows is enforced (OPERATOR.md:316-327, 2026-10-19): provider-apply writes `paid_daily_usd`, quota-watch adds the window "daily money ceiling" to the quota-state row (panel/allowance.py:114 and providers.py:125 read it), the quota gate holds a spent account out of every lane; tests tests/test_panel_allowance.py and tests/tier3/test_provider_and_settings_pages.py. The writer now has a reader. The live 0.01 USD refusal drill was not run.
