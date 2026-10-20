---
id: rig-model-2026-10-04-gateway-p3-a-slow-model-gets-more-time-and-a-later-place-never-removal
project: free-llm
source: operator
severity: minor
status: done
depends_on: [rig-model-2026-10-04-gateway-p4-the-no-stall-invariant-is-a-test-and-three-live-numbers]
evidence:
  - "7 days, Timeout-class rows: kimi-k3 125 of 805 attempts (15.5%), glm-5.3 30 of 560 (5.4%), gpt-oss-20b 59 of 4,375
    (1.3%), others under 20; 256 in all, about 19k NIM-class calls. Latency of successes (7 d): kimi-k3 p50 40 s, p95 208 s,
    p99 327 s; glm-5.3 p50 30 s, p95 100 s; super p50 3.3 s. 24 h to 2026-10-04 12:00: kimi-k3 p50 31.7 s / p90 106 s,
    glm-5.3 p50 30 s / p90 75 s, nemotron-super p50 2.3 s / p90 4.9 s."
  - "Journal 24 h: 411 chain_deadline stops, 280 of them after only two attempts: two slow links spent the budget."
  - "Review: the runtime overlay lane_adapt is DROPPED. Its reorder seam (_get_fallback_model_group_from_fallbacks) is not on
    the normal fallback path (litellm calls the module-level get_fallback_model_group), and its timeout wrap order is
    backwards (a wrapper imported after chain_deadline multiplies AFTER the cap). model-plan already demotes slow routes by
    p95 (slow_tail, fast_second): a second order mechanism and a second state file would be a sixth writer of the config
    (rig-model-2026-10-03-five-policy-writers-share-no-lock)."
  - "Owner refinement: providers are often fast in general but degrade under load, so a fixed timeout is wrong; and a
    latency-driven change must not reload the gateway every 5 minutes (a reload can cut requests in flight)."
acceptance: "(1) every planner run (model-plan --adapt, every 5 minutes through quota-replan; the full planner carries the
  state across) reads each deployment's last 30 minutes of the spend log - successful calls, p90 when there are at least 5
  samples, else the previous value stands - and sets the row's timeout to clamp(max(base, 2 x p90), base, ceiling); base is
  the row's configured timeout, ceiling the lane's per-call cap, never above the chain budget (240 s, lead 900 s) or the room
  client's 300 s; each Timeout since the last change raises it x1.25 up to the ceiling; every 5 clean successes step it
  /1.25 back toward base; (2) the final timeout is never above the remaining chain budget: the live value is read INSIDE
  chain_deadline's _get_timeout wrap, so its cap is the last step (tier 1b); (3) a deployment whose 30-minute p90 is over 2 x
  its own 24 h median (from 10 calls, and over its own 24 h p90, and over 10 s) or that timed out twice in 90 minutes is
  marked slow and moves LATER through slow_tail/fast_second (slow_tail reads the mark; nothing else orders lanes); it
  returns to its quality position on positive evidence (p90 under 1.5 x median, no timeout in 90 minutes) or after 6 h with
  no calls; (4) never removed: no input removes a row or a link or zeroes a timeout (property test), a lane's last link is
  untouched; (5) the config row is the state (litellm_params.timeout + model_info.adapt) - no state file, no new writer of
  lane order; a regenerated lane row carries its previous timeout and mark; (6) material changes only: a timeout moves by at
  least 25% (or snaps to base / the ceiling), hysteresis 2.0 / 1.5 x, a mark flips at most once per 30 minutes (one batch
  per run) and one deployment's not within 2 h; (7) no gateway reload for a timeout: applied in place (live_timeout.py),
  litellm-reload ignores timeout and model_info.adapt; (8) no model is called: the planner reads the spend log only."
generated_by: claude
proposed_on: 2026-10-04
built_on: 2026-10-04
---

# A slow model gets more time and a later place, and is never removed

## What was built (as the review and the owner changed it)

- `devtools-stacks/litellm/latency_plan.py` (pure rules + the two read-only SQL queries) and `model-plan` (`--adapt`,
  `adapt_main`, `slow_tail` reading the mark, `snapshot`/`restore` across a regenerated lane row).
- `quota-replan` runs `model-plan --adapt` on every 5-minute tick; exit code 10 (a slow mark moved) runs the planner once
  (`model-plan --apply --write`, the planner's own path, no probe unless `--verify`), asked again after 15 minutes if it fails.
- **In place, no reload (coordinator's constraint 3).** LiteLLM 1.99.0 has no hot update of a row: `/model/update` needs
  `store_model_in_db` (False here) and `Router.set_model_list` re-registers every deployment (new ids - the id hashes every
  litellm_param, `timeout` included - and cooldowns forgotten). The method used is a callback that reads the planner's
  file: `live_timeout.py` looks the row `(group, litellm model)` up in config.yaml (mtime-checked, at most every 20 s) inside
  `chain_deadline._get_timeout` (and `stream_deadline`), BEFORE chain_deadline's cap. `litellm-reload`'s digest drops
  `timeout` and `model_info.adapt`, so a timeout-only write never restarts anything, not even after SOFT_MAX (6 h).
- Reload budget (constraint 2): the only latency input that can reorder a lane is a slow mark flipping, so
  `latency_plan.REORDER_GAP = 1800` s (one constant, commented) lets at most one batch of flips through per 30 minutes.
- Judgement calls the owner can overrule (named in latency_plan.py): TIMEOUTS_TO_DEMOTE = 2 within QUIET (90 min) - one
  timeout in 90 minutes is noise and demoting on it flapped; a p90 marks only from 10 calls and only above the deployment's own
  24 h p90 (kimi-k3's normal p90 is 3.4 x its median: the rule as first written marked it slow every time it behaved
  as usual, 16 flips a day); a mark with no calls is kept 6 h (a demoted deployment is asked less), DWELL 2 h per deployment.

## Outcome

Built and tested on 109, NOT installed. Dry run on LIVE data (read-only, a script piped to python3 on 104, nothing written):
the last 24 h of the spend log (8,043 rows) replayed through `adapt_cfg` every 5 minutes against a copy of the live config
(82 adaptive rows, 33 models):

- 25 config writes (all soft), 114 row timeout moves, **7 slow-mark flip batches in 24 h** (kimi-k3 4, nemotron-ultra 1,
  glm-5.3 2), so **at most 7 gateway reloads in 24 h** from latency, and only those where the planner then really changes a lane
  order (it only breaks ties); **0 reloads for timeouts**. Before the dwell, the TIMEOUTS_TO_DEMOTE and p90-guard refinements the
  same replay gave 16 batches: the numbers are in the commit message.
- The top 10 deployments by calls in 24 h (p90 over the last 30 minutes needs 5 calls; at 12:00 EEST traffic was low so most
  said "keep"): nemotron-3-super 2,031 calls p90 24 h 4.9 s -> timeout 120 (base); mistral-code-latest 1,195, p90 2.9 s (30 min) ->
  120; kimi-k3 584, p90 24 h 106 s -> 213 s (rows of 120; the lead row stays 300) and 240 after the replay's timeouts; glm-5.3 519, p90
  24 h 75 s -> 151 s (replay 122-171 s); nemotron-ultra 503, p90 7.5 s -> 120; gemini-3.5-flash-lite 494, p90 2.1 s -> 60/90
  (base); codestral-2508 31 -> 60/120; ministral-14b 25 -> 120; gemini-3.8-flash 20, p90 8 s -> 300 (base above the
  ceiling stays); nemotron-3-nano-omni 16 -> 120.
- Tests: `tests/test_latency_plan.py` (27: derivation, 5-sample rule, clamp, ceiling, x1.25, decay, materiality, hysteresis, one
  reorder per 30 min and dwell, property test that nothing is removed, restore across a regenerated row, `--adapt` writes /
  exit codes / no network and no subprocess, `slow_tail` + `fast_second`), `tests/test_lane_wait.py` (live_timeout, the digest
  ignoring timeout and adapt, the quota-replan adapt tick) and tier 1b (the live timeout read inside the chain cap).
- The same dry run an hour later (12:45 EEST, 8,226 rows): 26 config writes, 125 row moves, 7 flag batches; the planner's
  decision for the run "now": kimi-k3 14 calls in 30 minutes, p90 125.9 s (24 h p90 106.7 s, median 32.9 s) -> timeout 240 s and
  marked slow; every other top-10 deployment kept its value (fewer than 5 calls in the window, or p90 inside its base).
- Callback count: unchanged by this part (no new callback, no new Router wrap: the live read rides on chain_deadline's
  existing `_get_timeout` wrap).

## Pre-install review fixes

- A slow mark clears symmetrically with entering: back at the deployment's own 24 h p90 also counts as calm (kimi-k3 can lose it).
- A timeout the chain's own budget caused is not charged: `chain_deadline` tags the attempt `spend_logs_metadata.rig_capped`
  (every spend-log row carries that dict) and the `--adapt` query skips tagged timeouts.
- The database URL (password) reaches psql through PG* environment variables, never the command line.
