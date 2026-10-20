# A 402 that asks for a payment method is the owner's step, not a spent allowance

Measured on 2026-10-06 with a probe from LXC 104, using the gateway's SambaNova key. Both free-tier models in SambaNova's docs (`gpt-oss-120b` and `DeepSeek-V3.1`, 20 RPM / 20 RPD / 200k TPD) answered:

`HTTP 402 {"error":{"balance_units":0,"billing_portal_url":"https://cloud.sambanova.ai/plans/billing","code":"PAYMENT_METHOD_REQUIRED","message":"A payment method is required. ..."}}`

So that free tier only works once a payment method is on file.

The rig treats every 402 the same way. `quota_gate.quota_402` / `return_time` read a 402 as "an allowance spent until a reset" (right for Mistral's "API budget exhausted"), and the card files it under «Квоту вичерпано». A 402 that asks for a payment method never resets by itself. Only the owner can clear it.

Owner, 2026-10-06: add another kind besides "paid" and "free": "needs a card on file". Several services work like this.

The registry already has the field, `access`. Its values today are `free_tier` (12), `usage_based` (15), `subscription` (7), `free_with_account` (2), `cloud_account` (3), `local` (3) and `unknown` (10). Two values are added to the same field, not a new field:
- `free_tier_card`: a free tier that only works with a payment method on file. Example: SambaNova.
- `free_tier_topup`: a free tier whose limit grows after a one-time top-up. Example: OpenRouter, where $10 raises the free models from 50 to 1000 requests a day.

## Acceptance
- **The access kinds are data.** `access` takes the two new values. The registry entries that behave this way are corrected with evidence: the plan page text or a probe answer.
  - The free models and their limits sit beside the entry, as `free_tier: {models: [...], limits: {...}}`.
  - The panel words every `access` value in Ukrainian on the provider card, e.g. «безкоштовно після прив'язки картки» and «безкоштовно, ліміт росте після разового поповнення». The wording is shown before any key is added, so the owner knows up front.
- **The state is learned, not assumed.** For a `free_tier_card` provider, "card attached" is read from the provider's answers. A refusal naming a payment method means not attached. A successful call, or a probe once a day, means attached.
  - While not attached, the provider is held out with the reason «потребує прив'язку картки» and the provider's billing URL.
  - Once attached, its free-tier models are eligible within the tier's limits. Priced models stay behind the paid switch.
- **Two classes of 402.** A refusal is classified from its own words, never from the provider's name.
  - "Spent until a reset": budget or quota exhausted, a stated period.
  - "Needs the owner": a payment method or card required, an unpaid invoice, a billing portal URL.
- **Needs the owner.**
  - The provider leaves every candidate list until a probe on the next re-check answers differently.
  - It is never shown as «квоту вичерпано».
  - The `/providers` card shows it under «Потребує тебе» with the provider's own message and its billing URL, if the body has one.
- **Free tier behind a payment method.** The registry can describe a free tier that needs a payment method on file (`free_tier.requires_payment_method: true`, with the free models and their limits as data). When the probe shows the method is now present, the free models become eligible within those limits.
- **Tests** use fixture bodies for both classes and for a plain 402 with no words, which stays the current behaviour.

## Closed 2026-10-11

Fixed by c7ee2887 (archive) ('402 owner step'): a 402 is classified from its own words (needs-the-owner vs spent-until-a-reset), the new access kinds free_tier_card / free_tier_topup are registry data (providers-registry.json, litellm/free_tier.py), a needs-owner hold carries the provider's reason and billing URL and never a clock, and the card words it in providers.html. tests/test_402_owner_step.py (8 tests incl. SambaNova and OpenRouter).
