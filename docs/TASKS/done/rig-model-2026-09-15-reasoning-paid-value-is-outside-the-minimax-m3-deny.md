---
id: rig-model-2026-09-15-reasoning-paid-value-is-outside-the-minimax-m3-deny
project: free-llm
source: measurement
severity: minor
evidence:
  - "`/etc/litellm/providers.yaml`'s `deny.minimax-m3` rule (added for
    `rig-overseer-2026-09-13-remove-or-fix-openai-minimax-m3-deployment`, re-verified 2026-09-14) lists
    `tiers: [code, review, reasoning, plan, fast, bulk, plan-paid]`. It does not list
    `reasoning-paid-value`."
  - "`config.yaml` (live, 2026-09-15) still carries `model_name: reasoning-paid-value ->
    litellm_params.model: openai/minimax-m3` (`max_budget: 0.01`, `budget_duration: 1d`) - the same
    opencode-go route the deny rule exists to block, on a tier the rule doesn't cover."
  - "No live harm found yet: a spend-log query for every `model = 'openai/minimax-m3'` row shows none since
    2026-09-13 15:33 UTC, so `reasoning-paid-value` has not actually been selected in the 52+ hours since
    the deny went in. Whether that's because the deny is somehow reaching it anyway, or because this
    tiny-budget last-resort lane is just rarely triggered, was not determined."
acceptance: "Either reasoning-paid-value is added to deny.minimax-m3's tiers list and a replan removes
  openai/minimax-m3 from it, or a live probe/trace confirms the tier is already unreachable/covered by some
  other mechanism and this is closed as a non-issue with that evidence."
generated_by: measurement
status: done
outcome: "fixed by commit ceaafe4 (archive: «fix: the gateway's limits are the providers' own, per model») (2026-09-24, 'fix: the gateway's limits are the providers' own, per
  model'), whose diff removes the entire `reasoning-paid-value` model_name block naming
  openai/minimax-m3. Re-verified 2026-09-27 against the current devtools-stacks/litellm/config.yaml at
  origin/main (repo mirror last synced 2026-09-24): no `reasoning-paid-value` model_name exists
  anywhere in the file, and no `openai/minimax-m3` route remains at all (the only surviving minimax-m3
  route is an unrelated `nvidia_nim/minimaxai/minimax-m3` under a separate alias, `minimax`, outside
  the deny rule's concern). The file's own 2026-09-16 update already confirmed the providers.yaml deny
  half; this closes the remaining config.yaml re-plan half."
---

# reasoning-paid-value still carries openai/minimax-m3, outside the deny rule's tier list

Found while re-checking `rig-overseer-2026-09-13-remove-or-fix-openai-minimax-m3-deployment` (closed
2026-09-15 as already-fixed). The fix denies the failing `opencode-go` route for `minimax-m3` across seven
tiers but not `reasoning-paid-value`, which still names `openai/minimax-m3` as its one deployment in
`config.yaml`. No live traffic has hit it since the deny went in, so this is not urgent, but the gap is
real and worth closing deliberately rather than leaving to chance.

Not fixed here: closing it means editing `providers.yaml`'s deny tier list (and/or `config.yaml`, which
`model-plan` regenerates), and both were out of bounds for the triage pass that found this - the
fallback-chain/config-generation layer was being worked by another agent in parallel on 2026-09-15.

## Half closed 2026-09-16 — the providers.yaml side is done, config.yaml still needs a re-plan

`deny.minimax-m3.tiers` on the live gateway now includes `reasoning-paid-value` (`rig/.two-deny-gaps-
closed-2026-09-16.py`, applied against the live file directly - it is rewritten by automated timers every
few minutes, so a repo-snapshot-based patch would have raced them). Confirmed live: `sed`/`grep` on
`/etc/litellm/providers.yaml` shows the tier appended to the existing list, YAML re-validated, gateway
healthy immediately after.

The acceptance's first branch ("added to deny... and a replan removes openai/minimax-m3 from it") is
therefore half met - the policy side is done, the `config.yaml` regeneration is not, deliberately: that
layer was being worked by another agent in parallel tonight. Since a spend-log check earlier found zero
`openai/minimax-m3` traffic in the 52+ hours since the original deny went in, there is no urgency. Move
to `done/` once a re-plan has happened and `config.yaml` no longer names this deployment for
`reasoning-paid-value`.
