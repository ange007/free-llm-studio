# A per-call credit allowance is spent evenly and comes back at the refill

Measured 2026-10-06: ModelScope answered every model `429 {"message": "insufficient balance"}`. Its API Inference is paid in Magicubes (https://www.modelscope.ai/docs/model-service/API-Inference/limits, https://www.modelscope.ai/docs/magicube/intro). A call costs about 0.5 for a lightweight model, 1 for a standard one and 2 for a flagship one. Magicubes are short-term or long-term:
- short-term: 200 a day for signing in to the site, +50 a day with a linked Alibaba Cloud account, valid for the current day only;
- long-term: one-off rewards, valid for 90 days.

Without a sign-in that day only the long-term cubes are left. The owner's profile showed about 44. a512335 (archive: «fix: a refusal that says the account balance is spent takes the whole…») now takes the whole provider out on a balance refusal for RECHECK_HOURS.

**The balance is readable.** The OpenAPI spec at https://www.modelscope.ai/.well-known/openapi.json (server https://modelscope.ai/openapi/v1, bearer auth) has `GET /magicubes/balance`. It returns `{"success": true, "data": {"total_balance", "available_balance", "frozen_amount"}, "request_id"}`; `frozen_amount` is pre-deducted for in-flight calls. Checked on 104 on 2026-10-06 with the gateway's own `MODELSCOPE_API_KEY`: it answered `{"total_balance":0,"available_balance":0,"frozen_amount":0}`, at the same time as the `insufficient balance` refusals.

Owner decision (2026-10-06): no reminders or notices. The provider's description on the /providers card carries one line saying a daily sign-in on the site refills the allowance.

## Acceptance
- **Measured, not estimated.** `quota-watch` reads the balance through a registry-described adapter: `adapter.quota.balance` with url, auth, JSON paths and unit, the same pattern as other quota adapters, with no provider names in code. It writes a credits window into quota-state.json: available, total, frozen, read_at. The gate treats an available balance below the cheapest call as spent, and the provider comes back on the first reading above it. That replaces the RECHECK_HOURS guess for a provider that has a balance reading. The spend-log estimate is only the fallback when the reading fails.
- **Registry data.** Under the provider's `adapter.quota`, the registry describes a per-call credit allowance, with no provider names in code:
  - `unit` (e.g. `magicubes`);
  - `refill` (the daily amount and its clock: the zone and time of the day boundary, taken from the provider's docs or learned from when the first success after a refusal happens);
  - `cost_per_call` by model class (`light` / `standard` / `flagship`) and how a model maps to a class (a size threshold or a pattern list in the data, never in code).
- **Return time.** A balance refusal keeps the provider out until the next refill time, not a guessed RECHECK_HOURS. When the refill clock is unknown, RECHECK_HOURS stays the fallback.
- **Even spending.** The planner and the gate spend the daily allowance evenly, the same way a daily request cap is paced today (`model_daily` / `provider_request_cap`). Calls are counted in credits by class, so the allowance is not burned in the first hour. Usage is counted from the spend log.
- **Panel.** The /providers card shows the credit unit, the estimated credits used today and the refill time. The provider's description (registry, Ukrainian and English) carries the line «Поповнюється щоденним входом на сайт ModelScope (200 кубів на день + 50 з прив'язаним Alibaba Cloud), без входу лишаються лише довгострокові куби». No reminders or notices anywhere.
- **Tests** cover the refusal-to-refill hold, the class costing and the pacing, with fixtures for a credit-allowance provider and a plain one.

## Closed 2026-10-11

Fixed by b8c96ebb (archive: «feat: a per-call credit allowance is read, costed by class, spent…»): the registry (providers-registry.json lines ~1952-1975) describes the balance adapter, unit, refill clock and cost_per_call classes as data; quota-watch reads the balance into a credits window; the gate holds under the cheapest call until the refill; the card shows unit, use and refill. tests/test_credit_allowance.py.
