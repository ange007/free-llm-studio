---
id: rig-model-2026-10-19-a-money-ceiling-holds-what-costs-money-and-holds-at-once
project: free-llm-studio
source: measurement
severity: minor
evidence:
- "The owner's per-account daily money ceiling (`paid_daily_usd`, the /providers `usd_day` box) is enforced since 2026-10-19: `quota-watch`
  adds the window `daily money ceiling` (list price of the account's calls today, UTC, from LiteLLM_SpendLogs) and the quota gate holds a spent
  account until 00:00 UTC. Two limits of that design were accepted on purpose and are measured, not fixed."
- "The hold is the whole account. `quota_gate.keep` drops every deployment of a held provider except a model carrying the provider's own free
  marker, because the third element of a spent verdict is `free_only` (the free band is used up, the priced models draw on the credit). There is
  no inverse (`paid_only`: the priced deployments are out, the free ones stay), so an account with a free band beside a paid balance loses its
  free models too when the ceiling is reached. The verdict's third element is read by quota_state.spent, quota_gate.keep/provider_spent,
  modelplan/quota.py, modelplan/preview.py and provider-state."
- "The hold is checked every five minutes (quota-watch's timer). A burst can pass the ceiling by one interval of spend. The only exact money
  limit is the LiteLLM key's `max_budget` (the key `rung-last-chance`, 1.00 USD a day, `last-chance-key --usd-day`), which is one number for the
  whole last-chance lane and not per account."
acceptance: "(1) A window may say it concerns the priced deployments only (`paid_only`), `quota_state.spent` returns it, and `quota_gate.keep`
  drops only the deployments that cost money (no provider marker and no `:free` band) while the free ones keep serving; modelplan reads the same
  verdict. (2) The gate learns today's spend between two quota-watch runs from the success callback's `response_cost` (in memory, reset by the
  next spend-log reading), so one interval of spend cannot pass the ceiling by more than one call. (3) `last-chance-key` derives its cap from the
  ceilings of the accounts in the last-chance queue when the owner set any, instead of the hardcoded 1.00."
generated_by: measurement
proposed_on: 2026-10-19
priority: P3
estimate_h: 4
---

# The money ceiling holds what costs money, and holds at once

Follow-up of `rig-panel-2026-10-04-settings-s05-the-daily-money-limit-is-enforced-or-gone`. The ceiling is enforced; this makes it narrower
(only what costs money is held) and tighter (no interval of overspend). Do it only when an account with a free band and a paid balance is given
a ceiling, or when a ceiling is overshot by more than the owner accepts.
