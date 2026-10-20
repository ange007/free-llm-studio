---
severity: moderate
---

# Allocation wave 2: no model or provider is named by hand

## Why
Owner, 2026-10-07: «для того щоб цим могли користуватись інші - не має бути ніяких хардкодів по моделям і т.д.» Wave 1 is live (ad0cdbce (archive: «fix: the install scripts that pin model-plan and quota-watch follow…»)): spent providers leave every chain until their reset, and unfit models are excluded rather than demoted. These hand-written names remain:
- `agent_unfit` in the policy, a list of model names written by hand from old measurements;
- `LEAD_TIER` in `model-plan` (~1807): `exclude_providers: [cloudflare, opencode-go]` in code;
- policy keys that name providers and models: `exclude_providers`, `admit`, `midchain_unsafe: [google]`, `model_capacity`, `capacity: google: 14400` (it contradicts the measured 20 a day), `paid_fallback_only`.

Measured on 104 the same day:
- the room lanes run almost entirely on one NIM account (code/plan: Gemini, then NIM four times);
- review and reasoning carry 1,284 and 813 room calls a day;
- opencode-go's $60 monthly window lasted about 4 days.

See `docs/research/2026-10-07-model-allocation-review.md` and `rig-model-2026-10-07-models-are-allocated-by-measured-need-and-supply.md`.

## Acceptance
- **Fitness comes from measurements.** "Unfit for agent work" is written by the system: tool-call probe verdicts (`tool_probe`), non-text answers, and room outcomes (`model-outcomes`). Each verdict carries the date and the evidence, and expires. The hand-written `agent_unfit` list is deleted.
- **No provider or model name in code or in a lane rule.** `LEAD_TIER`'s exclusion, `midchain_unsafe`, `admit`, `model_capacity` and per-provider `capacity` are replaced by measured facts:
  - 429 and 503 behaviour;
  - real requests per day from the spend log and the quota windows;
  - the request cap.

  A static test fails on any provider or model name in model-plan's rules or in the policy's lane rules.
- **Capacity is booked per provider across all lanes**, from `lane-demand` (wave 1 store) against the provider's measured allowance, not per lane head.
- **A purse is rationed by its kind, from the registry**: free daily, free credits (USD), monthly subscription, pay-as-you-go. The daily share is what is left divided by the days to reset. A limited purse serves the few-call decisive lanes (lead, plan, arbiter, review-static, plan-paid, last-chance) and one-shot strong work, not room-step lanes (owner, 2026-10-07). The same rule applies to every provider of that kind.
- **Room steps go only to room-loop lanes; review and reasoning become decisive lanes** (review change #1). The six routes that send room steps there are removed (see the review).
- **One-shot calls are routed by request size and latency**, smallest capable model first (review change #7).
- **An independent design review comes before implementation.** The result is installed in waves and measured.
- **Owner overrides stay, and only as overrides** (owner, 2026-10-07: «ручне виключення в нас можливе, але за якимись своїми певними вимогами (і це через панель налаштовується) - але вся базова логіка - автоматизована»). An exclusion, pin or admit set from the panel is recorded with who, when and why (`owner_set`). The planner applies it on top of the automatic result, and the panel shows it as the owner's choice. The code and the shipped default policy name no model or provider. An agent or a tool never writes such an override; only the owner does, through the panel.

## Closed 2026-10-13 (triage): merged into rig-model-2026-10-07-models-are-allocated-by-measured-need-and-supply

Every requirement and acceptance item was carried to the target under `## Merged from rig-model-2026-10-07-allocation-wave-2-no-hand-written-names.md (2026-10-13)`.
