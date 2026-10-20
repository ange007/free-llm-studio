---
id: rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider
project: free-llm
source: owner
severity: important
evidence:
  - "2026-09-30: model-plan --verify prints 'mistral is refusing everything (HTTP 402 - payment required) - out of
    the planning until that changes'; providers-state mistral: state failing, calls 12, failed 12, last_error
    HTTP 402; 46 catalogue models (per-model limits) are lost. Owner: its allowance simply ran out a day or two
    ago."
  - "model-plan has two readings of the same 402: failing_providers() treats 402 as PERMANENT and drops the
    provider; paused_now() already knows 'a 402 from Mistral means the monthly allowance is spent, not a ban'
    and wants a return date. The permanent reading wins."
  - "Nothing re-plans on a timer: model-repair (every 2 h) lifts its own pins when a model answers again, but a
    provider dropped by model-plan comes back only at the next full `model-plan --apply --write`."
  - "Owner: does it know when to re-check, so we do not wait a week when a limit resets after a day?"
acceptance: "(1) a quota 402 (Mistral allowance, OpenRouter negative balance, any provider whose body says the
  allowance/credit is spent) becomes a pause with a return time: the provider's reset from its headers or docs
  (daily 00:00 UTC, monthly billing date), or, when unknown, a re-check every 6 h; only a 402 that stays after a
  reset is permanent; (2) a small timer re-probes paused and failing providers at their return time with one
  cheap call, and when one answers it triggers `model-plan --apply --write` (with the usual verify and
  liveness checks) instead of waiting for a manual or weekly re-plan; (3) the panel shows each paused provider
  with 'back at HH:MM / next check HH:MM'; (4) tests: Mistral-shaped 402 -> paused with a return time, not
  failing; recovery -> re-plan triggered once."
generated_by: owner
proposed_on: 2026-09-30
---

# A spent allowance is planned as a dead provider

A provider that ran out of its free allowance is treated like one that will never answer again, and it only
returns when somebody re-plans by hand.

## Outcome

Built and tested on 109, NOT installed (live gateway untouched). Install script
`rig/.a-spent-allowance-is-planned-as-a-dead-provider.py` (base a606f92 (archive: «fix: room lanes keep a chain of at least three links, and a provider…») = live md5 of every patched file, checked
read-only on 104 with `--check`; rehearsed under /tmp on 104, cleaned up).

- (1) A 402 is a pause with a return time. `quota_gate.quota_402` reads providers-state.json: a failing 402 is out
  until its return time - OpenRouter `free_reset`, Cloudflare `reset`, the 1st of the next month UTC for Mistral
  (asked once a day meanwhile, because the billing date is not ours), else 6 h after the failure. `model-plan`
  `failing_providers` no longer drops it (`quota_pauses` prints "back at ... / next check ..."); only a 402 that
  stayed after the return time - `quota-replan` records it in quota-replan.json `permanent` - is a ban, with one
  warn notice. The router's gate removes a 402 provider too, instead of paying a 402 per request.
- (2) `quota-replan` + `quota-replan.timer` (5 min). Clock providers (OpenRouter, Cloudflare, a providers.yaml
  `retry_after`): at the reset, once the credits file has been re-read (or 20 min later), ONE
  `model-plan --apply --write` and one info notice. 402 providers: one cheap `model-probe` call at the return time;
  answers -> re-plan; 402 after the return time -> permanent. A failed re-plan retries every 15 min and warns on
  the 3rd failure. Exactly once: the provider leaves the waiting list after a successful re-plan.
- (3) Panel: `quota-replan --status` prints "back at HH:MM / next check HH:MM" for each waiting provider and the
  same fields sit in quota-replan.json `waiting`; model-plan prints them too. Rendering them in the review panel
  is filed separately (the panel files were another agent's ground).
- (4) Tests: tests/test_quota_replan.py (Mistral 402 -> pause with return time, not failing; recovery -> one
  re-plan; 402 after the reset -> permanent; the timer re-plans exactly once after a reset; the stray sender
  fixtures) and tests/test_quota_replan_install.py; tier 1 on 109 PASS.

The sender of the 2026-10-03 22:50-23:20 UTC requests was the router itself, not a probe: see the finding in
rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment.md (Outcome, follow-up).
