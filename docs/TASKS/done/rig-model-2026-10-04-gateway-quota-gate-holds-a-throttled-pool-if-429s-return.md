---
id: rig-model-2026-10-04-gateway-quota-gate-holds-a-throttled-pool-if-429s-return
project: free-llm
source: operator
severity: minor
status: done
depends_on: [rig-model-2026-10-04-gateway-p2-an-exhausted-lane-waits-for-its-earliest-return]
trigger: "ONLY if llm-stats --stall shows caller-visible 429s above 5% of /chat/completions for an hour outside an
  all-providers-out event, or any (key, model) pool above 20% 429 for 30 minutes (metric 2). Until then do not build it."
evidence:
  - "Review 2026-10-04 (docs/research/2026-10-04-gateway-no-stall-design-review.md, section 2 P1): NIM throttles per MODEL, not per
    key (in the 377 minutes where super had 5 or more failures the other NIM models made 637 attempts with 14 failures, all
    Timeouts), but no rate is known (465 ok of 598 attempts in one hour), so no bucket constant can be written down. The
    flood was one throttled model at the head of four lanes; widen_lane fixed that (caller 429s 39.3% -> 2.3%)."
  - "The 429s a held pool would save are wasted provider calls and the 12-allowed-failures-then-cooldown cycle they feed
    (allowed_fails_policy RateLimitErrorAllowedFails 12: nobody wrote down why; model-bootstrap sets 1 with the note about the
    21.5M tokens burnt at 100)."
acceptance: "(1) inside quota_gate.py, no new callback and no new Router wrap: on a provider 429 from a per-model-throttled
  provider (learn_429 in async_log_failure_event) the pool (api_key env NAME, upstream model) is held for h seconds - every
  deployment of the pool, in every lane, is filtered in async_filter_deployments, the native per-request seam - h doubles on a
  429 inside the hold's tail from 15 s up to cooldown_time and halves on a success; lane_wait already reads quota_gate as an
  'until'; (2) at most one wasted 429 per pool per hold, measured in tier 1b with six deployments of one model; (3) about 30 lines
  added to quota_gate.py; no edit to providers.yaml - or, if one is made, the `model-plan --dry-run` diff of by-name rpm is shown
  here; (4) optionally model-plan stamps model_info.allowed_fails_policy {RateLimitErrorAllowedFails: 1} on per-model-throttled
  rows (a native per-deployment override in 1.99.0, cooldown_handlers.py:90-176), leaving the global 12 alone; (5) llm-stats
  --stall metric 2 for the pool is back under 20% after a day."
generated_by: claude
proposed_on: 2026-10-04
---

# quota_gate holds a throttled (key, model) pool when 429s return

Trigger met 2026-10-04 (`llm-stats --stall`: caller 429 share 4.4% at 14 UTC and 8.6% at 15 UTC; `nvidia_nim/z-ai/glm-5.3` failed
43 of 48 attempts in 2 h while the other models on the same key failed none). Built as the review's minimal version.

## What to do

Add the hold to `quota_gate.py` as the review describes (acceptance 1-4). Pool identity is the deployment's `api_key` env NAME
and the upstream model; `(NAME, "*")` for a provider that counts per account. No rate constant: the hold backs off on its
own evidence.

## Risk

A wrong pool identity holds healthy deployments (mitigation: key by upstream model, test with six deployments of one model and
one of another); a hold that outlives the throttle (mitigation: halve on success, cap at cooldown_time).

## Rollback

Remove the code from `quota_gate.py` and `litellm-reload`; nothing on disk changes.

## Outcome

Built and tested on 109 (slot `gw-hold`), NOT installed. Install script `rig/.quota-gate-holds-a-throttled-model.py` (patches
`/etc/litellm/quota_gate.py` and `/usr/local/bin/llm-stats` only; its from-md5s equal origin/main 59bd11e (archive: «panel batch 5: a decision shows a lasting state, a reviewer room link…»)).

- Inside `quota_gate.py`, no new callback and no new Router wrap. A 429 from a model of `HOLD_PROVIDERS` (`nvidia_nim`) holds the
  pool (key env var NAME, upstream model) for 60 s, doubling to 900 s while the 429s continue (a 429 within one step after the
  hold ended doubles it; one already in flight when the hold began does not), forgotten at the first success. The owner's start of
  60 s replaces the 15 s of acceptance (1).
- Skipping: `provider_of` answers a held deployment with the hold's key and `spent_now` carries the hold, so `keep` drops it in
  every lane, and `lane_wait` (unchanged) reads the earliest hold end through the same two calls. The holds live in a module placed
  in `sys.modules`, because litellm loads a callback by file path and `lane_wait` imports a second copy of quota_gate.py.
- Journal: one line per hold change (`quota_gate: hold <KEY_NAME> <model> for N s until HH:MM:SS UTC (429)`, and `hold released
  ... after a success`); `llm-stats --stall` has holds / released columns.
- No older workaround became obsolete: the per-deployment cooldown (`allowed_fails_policy` 12) is untouched (acceptance (4) was
  optional).
- Tests: tier 1 `tests/test_quota_gate_hold.py` (8) and `tests/test_quota_gate_hold_install.py` (6); tier 1b, three cases in
  `tests/test_gateway_no_stall_router.py` against the real litellm: a real 429 holds the model and the head is asked once for three
  requests; one link held, the chain starts at the next; every link held, lane_wait waits for the earliest hold end, not the latest.
