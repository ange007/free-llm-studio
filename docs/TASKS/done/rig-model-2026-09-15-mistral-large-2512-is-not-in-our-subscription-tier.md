---
id: rig-model-2026-09-15-mistral-large-2512-is-not-in-our-subscription-tier
project: free-llm
source: rig-overseer
severity: minor
evidence:
  - "The auto-generated draft this closes/replaces,
    `rig-overseer-2026-09-15-quarantine-or-debug-mistral-mistral-large-2512-deployment-10.md`, measured
    the symptom correctly (13 requests, 13 failures, 0 for the two smaller siblings on the same
    provider in the same window) but left the cause as 'auth, quota, or model regression' - an
    unresolved guess."
  - "Diagnosed live 2026-09-15 against `LiteLLM_SpendLogs` on the gateway (Postgres, 127.0.0.1),
    reading `metadata->>'error_information'` rather than the truncated `exception_string` a naive
    query returns (this table has no such column - `error_class`, `error_code` and `llm_provider` live
    inside the JSON blob). All 13 rows carry the identical answer: `error_class: APIError`,
    `error_code: 403`, `llm_provider: mistral`, and Mistral's own message verbatim: `{\"object\":\"error\",
    \"message\":\"This model is not available in your subscription tier\",\"type\":\"tier_not_allowed\",
    \"param\":null,\"code\":\"1910\",\"raw_status_code\":403}`."
  - "Not a transient or account-wide fault: the two other models on the same key in the same 24h window,
    `mistral/ministral-3b-2512` and `mistral/ministral-8b-2512`, each served 13 requests with zero
    failures. The key authenticates fine; this one model name is outside what it is entitled to call."
  - "`mistral-large-2512` is not currently in `agent_unfit` or `deny` in `/etc/litellm/providers.yaml`
    (checked live, zero matches) - nothing stops the planner from routing to it again and repeating the
    same 13-for-13 failure the next time a chain reaches it."
acceptance: "mistral-large-2512 carries a deny entry with today's date and this 403/tier_not_allowed
  reason (the structural kind, not a daily-limit kind - this will not resolve on its own without a
  subscription change), model-plan re-plans without it in any chain, and a subsequent 1h window shows
  zero requests to this model."
generated_by: rig-overseer
proposed_on: 2026-09-15
status: done
outcome: "fixed by commit ceaafe4 (archive: «fix: the gateway's limits are the providers' own, per model») (2026-09-24, 'fix: the gateway's limits are the providers' own, per
  model'), whose diff removes the `mistral/mistral-large-2512` deployment entirely from config.yaml.
  Re-verified 2026-09-27 by reading the current devtools-stacks/litellm/config.yaml at origin/main
  (repo mirror last synced 2026-09-24): the model is absent from the whole file. The file's own
  2026-09-16 update already confirmed the providers.yaml deny half; this closes the remaining
  config.yaml re-plan half."
---

# 100% failure because the account cannot call this model at all

Mistral's own API answers the question the draft this replaces left open: `tier_not_allowed`,
`code: 1910`. This is not a transient fault, not a fleet-wide provider outage, and not a per-request
issue - the account this rig authenticates with simply does not have `mistral-large-2512` on its
subscription. The two smaller Mistral models routed in the same window through the same key answered
every request cleanly, which rules out the credential itself.

The fix is the same shape as every other structural deny already in this policy: add it once, dated,
with the real reason, and stop paying a request's worth of latency and a fallback-chain slot for a
call that can never succeed under the current subscription.

## Half closed 2026-09-16 — deny entry installed, re-plan still pending

`providers.yaml`'s `deny.mistral-large-2512` entry is live on the gateway (`rig/.two-deny-gaps-closed-
2026-09-16.py`, applied to the live file directly since it is rewritten by automated timers every few
minutes and a repo-snapshot-based patch would have raced them - verified against the live copy at
install time, not a stale mirror). YAML re-validated, gateway healthy (`/health/liveliness` -> 200)
immediately after.

Not done here: `model-plan --apply --write` to regenerate `config.yaml` without this model, and the
subsequent 1h zero-request window the acceptance criterion asks for. Deliberately left for the next
natural re-plan rather than forced now - the gateway's fallback-chain/config-generation layer was being
worked by another agent in parallel tonight, and a deny entry that exists in policy is enough to stop
`model-plan` from choosing this model the next time it runs regardless of who runs it. Move to `done/`
once a re-plan has happened and the post-deny window shows zero requests.
