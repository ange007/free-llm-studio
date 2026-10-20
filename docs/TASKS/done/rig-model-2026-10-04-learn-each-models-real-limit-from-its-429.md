# Learn each model's real limit from what its 429 says; a limit of 0 means "not on this plan"

Measured on 2026-10-04 from the gateway journal (24 h of Gemini `RESOURCE_EXHAUSTED` bodies, which carry `quotaValue` per model):

| model | requests/day | requests/min | note |
|---|---|---|---|
| gemini-2.5-flash, 3-flash, 3.5-flash, 3.6-flash, 3.7-flash, 3.8-flash | 20 | 5 | |
| gemini-3.1-flash-lite, 3.5-flash-lite | 500 | - | input tokens 250000/min |
| deep-research-pro-preview | **0** | - | 1542 + 771 failed calls in 24 h: the free plan has no access, and we kept routing to it |

The planner places models by declared `capacity:` guesses in providers.yaml. The autodispatch budget gate refused for 12 h on those guesses: `nim 5%`, `google -350%`. Today a provider tells us the real figure on every 429, and we throw it away.

Owner, 2026-10-04: "there are models that are less smart but have more requests". The planner must know this from data, not from a hand-written table. Owner principle: universal, never provider-specific (memory `feedback-universal-not-provider-specific`).

## Acceptance
- When a 429 body or header names a limit, the gateway records it per (key env name, model, window): the window is per-minute or per-day, and the value. This is generic for any provider; the parsing lives next to quota_gate's `hold_hint`. The record lives in ONE file that quota_gate owns and that `litellm-usage-push` carries to 109.
- `model-plan` reads the learned limits as each model's capacity, overriding a declared guess and saying so in its output. High-volume lanes (room lanes) prefer high-capacity links; single-shot lanes (`lead`, review) may use low-capacity smart models. It is still the only writer of lane order.
- A learned per-day limit of **0** means the model is not available on this plan. It is never placed in any lane. The verdict is kept until the plan changes or a monthly re-check, the same rule as the Copilot verdicts (6b7d67c (archive: «fix: place only Copilot models the plan has been shown to allow»)). Generalise that verdict store rather than adding a second one.
- The autodispatch budget gate (being reworked to read real hold/spent state) uses learned capacities only as a soft paid-band guard, never as a block on free providers.
- `/providers` shows each model's learned limits and whether a model is "недоступна на цьому тарифі".
- Tests: parsing Gemini, OpenRouter and generic bodies and headers; limit 0 means never placed; learned capacity orders the room-lane candidates; no provider name in any conditional (the existing test from b525c8b (archive: «provider_map: one reader of the registry for the gates, the planner…») passes).

## Closed 2026-10-11

Built by 1cc9c0ea (archive: «feat: learn each model's real limit from its 429; a limit of 0 means…»): quota_gate reads the limit a 429 names (limits_from_429, next to hold_hint) and keeps it per (key env name, model, unit, window) in ONE store, plan_limits (/etc/litellm/model-limits.json, present on 104); a per-day limit of 0 marks the model unusable on the plan and model-plan never places it; model-plan plans each model at its learned capacity and prints the declared guess it overrode; /providers shows the learned limits and 'недоступна на цьому тарифі' (providers.html lines 187 and 217); the Copilot-only verdict store was folded into the same store. tests/test_learned_limits.py, tests/test_learned_limits_install.py, tests/test_quota_gate_every_429_install.py.
