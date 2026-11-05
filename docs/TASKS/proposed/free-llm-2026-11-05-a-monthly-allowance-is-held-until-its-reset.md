---
id: free-llm-2026-11-05-a-monthly-allowance-is-held-until-its-reset
project: free-llm-studio
status: proposed
priority: P3
severity: minor
source: owner-report
estimate_h: 2
files: core/litellm/providers-registry.json, core/litellm/quota_gate.py, tests/test_monthly_allowance_hold_2026_11_05.py
check: rig/slot-test <slot> tests/test_monthly_allowance_hold_2026_11_05.py
evidence:
  - "2026-11-05, owner's Mistral console (Free plan): 'Included API usage' 10 USD of 10 USD used, 'resets on the first day of every calendar month, regardless of the subscription renewal date', 'resets in 25 days'; the API answered 402 billing_api_budget_exhausted (code 2303) from 08:21 UTC with x-ratelimit-limit-req-minute: 0 and no reset header."
  - "Core 776e43e holds an account 6 h after a budget 402 (RECHECK_HOURS), so a monthly allowance is re-tried 4 times a day for 25 days, each try a failed room call."
acceptance: "tests/test_monthly_allowance_hold_2026_11_05.py: a provider whose registry entry declares its included allowance resets monthly on day 1 (a data field, no provider name in code) is held after a budget 402 until 00:00 UTC of the next 1st, not 6 h; a provider without the field keeps the 6 h recheck; fails before the change and passes after it."
---

# A monthly allowance is held until its reset

A provider's included monthly allowance is spent until the 1st of the next month; holding it 6 h at a time costs a failed call four times a day.
Let the registry say when an allowance resets, and hold until then.
