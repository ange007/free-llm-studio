---
id: rig-model-2026-10-04-provider-map-s08-signin-and-copilot-in-the-adapter
status: done
resolved_on: 2026-11-10
project: free-llm-studio
source: measurement
severity: normal
depends_on: [rig-model-2026-10-04-provider-map-s01-one-map-for-the-gates]
evidence:
  - "docs/research/2026-10-04-provider-specific-code-audit.md rows 6, 26, 54, 55: SIGNIN_AUTH_PROVIDER and the sign-in verbs are written out in provider-apply:55, provider-state:389, review-server:1723, rig-api:111 and rig-run:82 (71179be (archive: «rig-panel-75: sign-in contract for github_copilot and chatgpt») rig-panel-75)."
priority: P2
estimate_h: 4
triage: "`SIGNIN_AUTH_PROVIDER` copied in provider-apply:68 and provider-state:423 (2026-10-13)"
---

# Sign-in flows and Copilot special cases sit behind adapter keys

Slice 8 of 9 (audit section 7).

## What to do
Make the sign-in table one `adapter.signin` object (`auth_provider`, `verbs`) read through `provider_map`; `rig-api`'s allow-list is
generated from the registry (still an allow-list: no secret in any response, as `rig-api` states). `provider-discover`'s `copilot`
path stays keyed by the registry's `discover:` field (already the right shape). `model-plan` and `quota_gate` lose their Copilot
literals through slice s04.

## Acceptance
- The Copilot name appears in no code outside the registry, `copilot_quota` and `copilot-signin`: grep over `devtools-stacks/litellm`
  and `devtools-stacks/host-scripts` returns comments only.
- The sign-in contract tests of rig-panel-75 pass unchanged; a second sign-in provider is added by registry data only.

## Rules for every slice
- Tests run only in the 109/105 slots, never locally. Each slice deploys alone; the replacement deletes what it replaces.

## Outcome (2026-11-10)

Rig side done: `rig-run` takes any `(verb, auth provider)` pair the registry's `adapter.signin.verbs` names (no `copilot-*` verb in its code,
the lock is `signin-start-<provider>.lock`), and `rig-api` builds its exact-match allow-list from the same table, so a second sign-in provider
is registry data alone (tests/test_signin_table_is_the_registrys.py runs rig-run against a stub helper). `grep -i copilot` over
devtools-stacks/litellm and host-scripts leaves the helper's own name (`copilot-signin`) and comments. The `discover: copilot` keyword is read
only by the core's `provider-discover`; it moves with `free-llm-core-2026-11-10-the-core-tools-write-through-filestore`.

## Outcome, the rest (2026-11-10)

The core's `provider-discover` no longer reads `discover: copilot`: the account path is taken when the registry entry's `adapter.signin` names a `listing` module
(see free-llm-core-2026-11-10-the-core-tools-write-through-filestore). The panel's `listable` reads the same field. Slice done.
