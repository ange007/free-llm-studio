# A credits provider is metered in dollars, from its own API when it has one

## Why
Measured 2026-10-07 on 104:
- **The registry entry for Mistral was wrong.** It had `billing: free`, a request meter with `per_day: 1500` written by an agent, and `source: estimate`. The panel said «лишилось 42 918 з 46 500 запитів», which is 1,500 × 31 minus 3,582 used.
- **Mistral was refusing everything.** Every call got 402 `billing_api_budget_exhausted` ("API budget exhausted"), and the gateway had Mistral out of every lane until 2026-11-01.
- **The allowance is money, not requests.** The Mistral console marks every model "Оплатний" and showed $10.02 estimated for 4.07k requests on Oct 1–7. The owner says these are free credits, so it is a dollar budget.
- **Mistral has an admin API** (beta): `GET /v1/admin/usage?month=&year=` (spend with prices), `GET /v1/admin/spend-limit` (the budget) and `GET /v1/admin/rate-limit` (incl. `tokens_per_month` per model). It needs an Admin API key: the regular key answers 401 "Invalid API Key".
- **The key we hold is not an admin key.** `MISTRAL_ADMIN_API_KEY` is stored on 104 (`/etc/litellm/.env`, 0600, length 45). `/v1/models` answers 200 with it, and the admin endpoints answer 401.

## Acceptance
- **The quota adapter can declare an `http` meter** that reads a provider's spend and budget in USD from its own API with a separate credential name (here `MISTRAL_ADMIN_API_KEY`). It is data in the registry, not a provider branch in code.
- **The fallback is a USD estimate.** If the credential is missing or answers 401/403, the meter says so once and uses the estimate. The estimate is cost from our spend log against a budget learned from the spend at the first `budget exhausted` 402. It is never an invented per-day request count.
- **The made-up `per_day: 1500` / `our_day: 1500` are deleted** from the Mistral registry entry. `billing` stays free, with a budget unit in USD and `access` noted as free credits (owner, 2026-10-07).
- **402 `billing_api_budget_exhausted` is classified as a spent budget** with its return at the next period.
- **The provider's info text in the registry and the panel says** that exact accounting needs a Mistral Admin API key, not a regular API key, and where it goes (`MISTRAL_ADMIN_API_KEY`). The panel says which source a window uses: API, or estimate and why.
- **Tests:** the http meter on a fixture response, the 401 fallback, and budget calibration from a 402.

## Closed 2026-10-11

Fixed by 035dab93 (archive: «feat: a free-credits provider is metered in dollars, from its own…») and 88a1fa59 (archive: «fix: a limit learned in requests is not a limit in dollars»): the Mistral registry entry (devtools-stacks/litellm/providers-registry.json) no longer carries an invented per-day request count, declares the dollar budget and an optional http meter with its own credential name (MISTRAL_ADMIN_API_KEY, line 183) and states in its 'why' (line 215) that exact accounting needs an admin key and otherwise uses the spend-log estimate learned from the first 402. Tests: tests/test_credits_in_dollars.py. Whether the owner has put a real admin key in place is a separate owner step, not part of this acceptance.
