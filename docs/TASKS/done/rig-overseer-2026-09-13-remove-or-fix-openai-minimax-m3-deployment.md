---
id: rig-overseer-2026-09-13-remove-or-fix-openai-minimax-m3-deployment
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "Block B: openai/minimax-m3 7 req, 7 failed usd 0.000000"
acceptance: "Deployment is either removed from the router, fixed, or explicitly marked unavailable with a guard rule"
generated_by: rig-overseer
proposed_on: 2026-09-13
---

# Remove or fix openai/minimax-m3 deployment

openai/minimax-m3 recorded 7 requests and 7 failures (100% failure rate) in today's calendar-day activity, indicating the deployment is non-functional but still routed.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-09-13; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Closed 2026-09-14

The exact number (7/7) did not reproduce verbatim, but the pattern did, checked independently against
three committed mirrors in the repo, not the digest:

- `devtools-stacks/litellm/reliability.json`, key `openai/minimax-m3` (the opencode-go route): 100% failed
  on 6 of the last 8 measured days - 2026-09-07 5/5, 09-08 3/3, 09-09 2/2, 09-10 1/1, 09-11 1/1, 09-12 2/2;
  09-13 was 27/34 failed (still 79%).
- `devtools-stacks/litellm/health.json`, route `opencode-go|minimax-m3`: `ok_24h: 0`, `attempts_24h: 4`,
  all `throttled`, `rest_day: 2026-09-14`.
- `devtools-stacks/litellm/usage.json`: the `plan` alias serving `openai/minimax-m3` shows `calls: 3`,
  `failed: 3` today.

Fix: `devtools-stacks/litellm/providers.yaml`'s `deny:` block gets a `minimax-m3` entry scoped to
`providers: [opencode-go]` (so the untouched, unevidenced `nvidia_nim/minimaxai/minimax-m3` route is left
alone) and to the tiers that route agent/paid work. This follows the same shape as the existing `kimi-k3`
entry in the same file (provider-scoped deny for a subscription-only model).

**Not independently verified against the live gateway** - this session has no working SSH/`pct exec`
route to LXC 104 (the only Proxmox access available resolved to an unrelated cluster/host). The fix is a
`providers.yaml` source edit; it takes effect once `model-plan` regenerates `config.yaml` from it on the
live host, which nobody in this session could trigger or observe. A person with host access should confirm
the deployment drops out of `code-fb4`/`reasoning-paid-value` (or wherever `model-plan` currently places
it) after the next regeneration.

## 2026-09-15 re-check: live-verified, and one narrow gap found

This session had working ssh to the gateway (LXC 104, 192.168.1.162), so the live-verification the
2026-09-14 closure above could not do was done now, while re-triaging the still-open overseer draft that
duplicated this same id in `docs/TASKS/proposed/` (a leftover from before the 2026-09-14 close - deleted as
part of this pass).

- `/etc/litellm/providers.yaml`'s `deny.minimax-m3` entry is live on the gateway exactly as the fix above
  describes: `# auto: rig-overseer-2026-09-13-remove-or-fix-openai-minimax-m3-deployment, re-verified
  2026-09-14`, `providers: [opencode-go]`, `tiers: [code, review, reasoning, plan, fast, bulk, plan-paid]`.
- Spend-log query for every `model = 'openai/minimax-m3'` row, any model_group, any time: the most recent
  is 2026-09-13 15:33:07 UTC. Zero calls since - a 52+ hour gap as of this check, across every tier
  including ones outside the deny's list (see below). The deny is working.
- One gap the 2026-09-14 close didn't have live config to check: `config.yaml`'s `reasoning-paid-value`
  tier still has `openai/minimax-m3` as its one deployment (`max_budget: 0.01`, `budget_duration: 1d`), and
  `reasoning-paid-value` is **not** in the deny rule's `tiers:` list. It has drawn zero traffic since the
  deny went in regardless - likely because that tiny-budget last-resort lane is rarely reached at all, not
  because it's covered - so there is no live harm today, but the gap is real.

Filed as a new, smaller task rather than fixed here (editing `providers.yaml`'s deny tier list and/or
`config.yaml` is the fallback-chain/config-generation layer, out of bounds for this triage pass - another
agent is working it today):
`docs/TASKS/proposed/rig-model-2026-09-15-reasoning-paid-value-is-outside-the-minimax-m3-deny.md`.

Nothing else changed here. Still closed.
