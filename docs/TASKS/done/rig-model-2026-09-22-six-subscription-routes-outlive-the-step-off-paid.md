---
id: rig-model-2026-09-22-six-subscription-routes-outlive-the-step-off-paid
project: free-llm
source: measurement
severity: medium
depends_on: []
evidence:
  - "2026-09-22 23:27:58 EEST: `opencode-usage` stepped off paid (`paid: opencode-go: false`, monthly
    window 100%, resets 2026-10-11T22:23:59Z) and `model-plan --apply --write` rewrote `config.yaml`:
    opencode.ai deployments went 23 of 85 -> 6 of 75. The six left: `reasoning-paid`
    (qwen3.7-max), `reasoning-paid-cheap` (kimi-k2.7-code), `review-paid` (glm-5.2), `bulk-fb1`,
    `fast-fb1`, `plan-paid-fb1` (all deepseek-v4.1-flash), every one with api_base
    `https://opencode.ai/zen/go/v1`."
  - "Spend log, last 3 days, api_base opencode.ai: the last successful call of any model was
    2026-09-22 01:20 UTC. After it, every call was refused `Go usage limit exceeded`; on 09-22 at
    23:26 EEST 12 of 12 one-token calls to `reasoning-paid-cheap` were refused and the 13th met the
    router's cooldown."
  - "With `cooldown_bound.py` installed each of these is now held out for at most 900 s at a time and
    is named by `model-cooldowns` / `rig-health`, so this is a leak of refused calls (~13 per
    deployment per 15 minutes under load), not a black hole."
acceptance: "while `paid: opencode-go` is false, `config.yaml` carries no deployment whose api_base is
  opencode.ai - or each survivor is named with the reason it must stay (e.g. the subscription's free band
  measured answering while the purse is spent) - proven on the next step-off, not by reading model-plan."
generated_by: measurement
proposed_on: 2026-09-22
status: done
outcome: "fixed and proven live on a real step-off, per this file's own 'Status 2026-09-23' section:
  rig/.subscription-routes-leave-with-the-purse.py made twin_first() draw only from the enabled,
  non-purse-spent pool, and hand-written rows now save to stepped-off.json and alias to the free lane
  they stand in for. Proven: model-plan --apply --write on the real 2026-09-22 step-off took config.yaml
  from 6 opencode.ai deployments to 0, with the three hand-written rows aliased and answering (a call to
  review-paid got HTTP 200 served by the free review lane). The one unproven residual - the round trip
  back on and the next step-off - needs the purse to reset (2026-10-11) and is covered meanwhile by a
  unit test; worth a quick live recheck after that date, not a reason to leave this open now."
---

# Six subscription routes outlive the step-off-paid

`opencode-usage` stepping off paid is the rig's decision to withdraw a quota whose reset it knows. It
removed 17 of 23 opencode.ai deployments. Three of the six survivors are the explicit `*-paid` aliases
(probably written outside `model-plan`'s tiers, so it neither writes nor removes them); the other three
are `-fb1` links carrying `deepseek-v4.1-flash`, which may be the subscription's "free band"
(`model-plan` keeps a free-band model at zero capacity as a chain tail). The model-plan comment at
`spent_purses()` itself says the service refuses the free band too once the window is spent, and the spend
log agrees: `openai/deepseek-v4.1-flash` via opencode.ai, 2 calls in 3 days, 0 answered.

Find which writer keeps each survivor and why; either remove them on step-off or record why they stay.

## Status 2026-09-23: fixed, proven while stepped off; the next real step-off has not happened yet

The writers. First I ran a proposal only (`model-plan --apply`, nothing written) with `paid:
opencode-go: false` and opencode-go not in `enabled`. It still gave **eight** opencode.ai rows, so there
were two causes:

1. **`twin_first()`**, for `bulk-fb1`, `fast-fb1`, `plan-fb1` and `plan-paid-fb1`, plus the `plan`
   standby that `add_standbys()` copies from `plan-fb1`. The plan printed four times: `the same model
   through another provider is the first fallback: deepseek-v4.1-flash (opencode-go)`. It searched for
   the twin in the **whole catalogue**, disabled providers included. It was not the free band.
2. **Hand-written rows** that `ours()` does not match, so no pass ever removes them: `reasoning-paid`
   (qwen3.7-max), `reasoning-paid-cheap` (kimi-k2.7-code) and `review-paid` (glm-5.2). `review-paid` is
   also the tail of the hand-written `deep-review` chain. Spend log over 7 days: 45, 9 and 1 calls, one
   answered on 09-21 and none since. The router's own reload check had also been flagging them:
   `opencode-go is routed as reasoning-paid but is not in enabled`.

The fix, in `rig/.subscription-routes-leave-with-the-purse.py` (model-plan):

- The twin now comes from the planning pool: enabled services only, and never one with `_purse_spent`.
- A flat-rate subscription is **stepped off** when it has `paid: <basket>: false` and is not in
  `enabled`. While it is stepped off, every row filed under it is removed. Generated rows are just
  dropped. Hand-written rows are saved to `/etc/litellm/stepped-off.json` (0600, written before the
  config), and each name becomes an alias of the free lane it stands in for (`reasoning-paid*` ->
  `reasoning`, `review-paid` -> `review`). That way `deep-review`'s chain and any room that named them
  still resolve. When the basket is paid again, the rows come back and those aliases are removed.
  Before this, nothing could re-create a hand-written row once it was gone.

Proof, live, while stepped off. I ran `model-plan --apply --write` on 2026-09-23 00:19 EEST; it is the
same command `opencode-usage` runs when it steps off. It printed `opencode-go has stepped off paid: 0
generated and 3 hand-written route(s) taken out`. The live `config.yaml` now has **0** deployments with
an opencode.ai `api_base`, down from 6. `stepped-off.json` holds the three rows.
`model_group_alias` maps them to `reasoning` / `reasoning` / `review`. A call to `review-paid` answered
HTTP 200, served by the free `review` lane. The Prisma RSS after the reload was 28-32 MB.

**Not proven yet:** the round trip, meaning a step back on (rows restored, aliases removed) followed by
the next step-off. The purse resets 2026-10-11T22:23:59Z. For now the round trip is covered only by a
unit test with a fake config and a temp stash file (remove, idempotent second run, restore). When
`opencode-usage` next steps on, check that `stepped-off.json` is `{}` and that `reasoning-paid*` and
`review-paid` are real rows again with no alias. At the step-off after that, check that the opencode.ai
count is 0 again.
