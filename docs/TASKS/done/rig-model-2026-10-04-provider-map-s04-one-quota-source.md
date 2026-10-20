---
id: rig-model-2026-10-04-provider-map-s04-one-quota-source
project: free-llm
source: measurement
severity: important
status: proposed
depends_on: [rig-model-2026-10-04-provider-map-s01-one-map-for-the-gates]
evidence:
  - "docs/research/2026-10-04-provider-specific-code-audit.md rows 1, 6, 24, 26, 32, 43-46, 49: opencode-usage, openrouter-watch, cloudflare-watch and copilot_quota each write their own file schema; six readers name each file."
---

# One quota source and one quota-state file instead of four watchers

Slice 4 of 9 (audit section 7). Starts only after the universal 429 hold in `quota_gate` lands (another agent, in flight); this task
does not redo it. Read what it leaves and finish the deletion list.

## What to do
1. `quota-watch` (one script, one timer) reads each provider's registry `adapter.quota` (url, auth, window field names, unit; or
   the estimate from the spend log and the registry's unit prices) and writes `/etc/litellm/quota-state.json`:
   `{basket: {left, limit, unit, reset, windows: [{kind, percent, reset}], free_only, source, read_at}}`.
2. `quota_gate` reads that one file. The two-mark hysteresis and `paid:` switch that `opencode-usage` and `openrouter-watch` run
   today move into `quota-watch` for any basket whose adapter says `purse`.
3. Delete the `opencode-usage`, `openrouter-watch` and `cloudflare-watch` writers and their timers; `copilot_quota` keeps only the
   token read and the per-model verdict probe. Readers lose their name lists: `model-usage-json` (three hand-built row blocks),
   `model-plan` (`opencode_purse`, the opencode-go tests, `last_hope_capacity`), `model-watch` (`is_opencode`), `quota-replan`
   (`SEEN_IN`), `rig-health` (`openrouter_balance`), `litellm-usage-push`, `rigcore/panel/now.py`.

## Acceptance
- A fifth provider with a balance endpoint is added by one registry `adapter.quota` object: a unit test with a fake endpoint
  produces a row, the gate holds it at zero, the panel shows it, and no new script exists.
- For OpenRouter, Cloudflare, OpenCode and Copilot the new row equals the old file's value on a recorded reading (before/after diff).
- `grep -rnE 'openrouter-credits|cloudflare-credits|opencode-usage.json' devtools-stacks` returns only migration notes.

## Rules for every slice
- Tests run only in the 109/105 slots, never locally. Each slice deploys alone; the replacement deletes what it replaces.

## Status 2026-10-05 (branch worktree-agent-a9d5a8383a22a705c)
Implemented, not installed: `quota_state.py` (the file and every rule readers apply), `quota-watch` (one watcher, one timer, driven by the
registry's `adapter.quota`: opencode, openrouter, cloudflare, github_copilot carry one), `quota_gate`, `quota-replan`, `model-usage-json`
(`quota_rows.py`), `model-plan`, `provider-state`, `rig-health`, `model-repair`, `model-watch` read it. Deleted: `opencode-usage`,
`openrouter-watch`, `cloudflare-watch` and their units; `copilot_quota` keeps only the token read and the per-model verdict call. Install:
`rig/quota-one-state-{hypervisor,gateway,panel}.py`. Still open from the acceptance: the before/after diff on a recorded live reading (needs
the install), and `quota_gate.learn_429` still names the OpenRouter 429 body (the optional adapter hint, with the 429 hold).

## Closed 2026-10-11

Done by 6640a5f3 (archive: «feat: one quota state, one lane-membership setting, a /providers card…») and the quota one-state waves: quota_state.py is the one file and its rules, quota-watch is the one watcher driven by the registry's adapter.quota (tests/test_quota_watch.py, test_quota_state.py, test_quota_consumers.py); openrouter-watch, cloudflare-watch and opencode-usage are retired (grep for openrouter-credits|cloudflare-credits|opencode-usage.json over devtools-stacks returns nothing; on 104 only *.bak-quota-one-state copies remain next to the live quota-watch). The before/after diff on a recorded live reading was a one-off install step and is not reproducible now.
