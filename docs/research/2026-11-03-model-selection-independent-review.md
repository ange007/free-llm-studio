# Model selection and switching: independent review (Opus, 2026-11-03)

Read-only review of the free-llm core (origin/main a848229) and the live gateway (LXC 104, 7 days to 2026-11-03 18:40). Two claims
re-verified by the operator: quota-replan runs `model-plan --apply --write` when a slow mark moves (core/litellm/quota-replan ~284-296,
ordering.tail_of reads ADAPT_SLOW), and `openai/Qwen3.8-27B` / `openai/Qwen/Qwen3.8-27B` are the same hetzner endpoint and key.

## Summary

About 25 rules in 6 processes decide the same few questions on different evidence windows; each fix added a rule. The planner changes
the heads of the 11 main lanes ~27 times a day; on review and plan the change swaps between the same two models, neither of which works.

## 1. Rule map

| Decision | Owners today (file:function) | Inputs, cadence |
|---|---|---|
| Is a route a candidate | eligibility.eligible; deny/pause entries from model-guard, model-refusals, model-daily-cap, model-prune, quota-watch, litellm-unpin; a probe each plan run (chain.candidates) | policy, bench, probe (36 h), quota-state (changed 908 times in 7 d) |
| Order of the chain | chain.select (weighted score), then chain.PASSES: spread_providers, quality_order, one_head_per_provider, fast_second, busy_fallback, single_shot_order, settle_ties, slow_over_weak, widen_lane, add_auditions | rating, p95 ~3 d, capacity, reliability |
| Which head is kept | hold_head, keep_head_tenure, measured_head_first, clearly_better/clearly_faster/within_bound, plan_gate margin and dwell | live head, head_since, 5-point margin, 24 h dwell |
| Is the head healthy | latency_plan failing mark (60 min + 6 h timeout leg); latency_plan slow flag (30 min vs own 24 h median); head_failed; served.demote_non_serving_head (24 h); model-health rests; LiteLLM cooldown + cooldown_bound; quota_gate holds; --urgent from model-guard/model-repair | up to 6 windows, 5 min to 30 d |
| Rules across lanes | heads_taken/HEAD_COUNT, keep_apart, BOOKED (daily booking in lane order) | lanes planned earlier in the same run |
| First link of a call | room_sticky, room_start, the weight-0 standby copy (writer.add_standbys) | per call |
| Skip or cut a link | quota_gate, call_meter, stream_deadline, chain_deadline, live_timeout, adapt growth/hang cap, time-box, lane_wait | per call |
| How often the plan is rewritten | quota-replan every 5 min (--adapt; full replan when a slow flag moves), model-guard, model-repair, model-watch, rig-ship | see below |

## 2. Measurements (7 days)

- config.yaml snapshots that changed 659 (57 %); adapt writes 805; full replans on slow-flag moves 221 (~32/day); reorders held back by the 30-min gap ~1,100.
- Head changes: review 42 (6 heads, 23 A->B->A, median life 3.2 h), lead 36, plan 35 (23 A->B->A), reasoning 24, condense 17, strong 16, code 12; total 224 (26-37/day), not reduced by keep_head_tenure (10-26), soft bounds (11-01) or the timeout leg (11-02/03). 50 of 143 head-change snapshots moved 2+ lanes at once.
- Head share of successful calls (7 d): code 83 %, strong 88 %, reasoning 88 %, review 41 %, plan 55 %, lead 12 %; answered only after a failed link: review 33 %, plan 28 %; prompt-cache share: review 25 %, plan 16 % (code 71 %, strong 77 %). Inside rooms the model changed 2,746 times in 26,498 code+strong calls; 145 of 365 rooms switched 5+ times.
- Per link: review step-5-preview 1,926 attempts, 70.5 % ok, 17.9 % timeout; review gemini-3.6-flash 734, 10.9 % ok, 87.7 % 429; code gemini-3.5-flash-lite 49.7 % ok, 48.6 % 429; strong hetzner Qwen 9,629, 91.2 % ok, 7.7 % timeout; cohere north-mini-code audition 283, 0 % ok.
- Per provider: hetzner 20,600 attempts, 91.7 % ok, 6 % timeout, one key held at 10 rpm shared by 9 lanes (led 3+ lanes at once in 283 of 659 snapshots); google ~3.8k, 26 % ok, 67 % 429; NIM ~12.4k, ~86 % ok.
- Time lost waiting on failed links: 72 h (timeouts ~60 h: step-5 on review 14.3 h, Qwen on strong 13.0 h, step-5 on lead 6.2 h, Qwen on code 4.8 h).
- Room outcomes (30 d): merged share per model 0.46-0.64, Wilson lower bounds 0.35-0.45 overlap - the outcomes cannot tell the main models apart.

## 3. Root causes (ranked)

1. A 5-minute feedback loop rewrites the plan: quota-replan --adapt and a full replan when a slow flag moves; the slow flag is relative to the model's own 24 h median, but ordering.tail_of counts it as "over the lane's bound" (arbiter demoted gemini-3.5-flash-lite at p95 6.8 s).
2. ~10 owners answer "is the head healthy?" with different windows and repairs; timeouts belong to latency_plan, 429/5xx to model-health, so a timing-out head is replaced by rating with a 429 head, which is rested, and the first returns: the A->B->A cycle. Stability passes run before _step_off/_serve/_apart and are undone.
3. Head bars and runtime limits do not match: short_quota: head lets a 15 rpm model lead plan/review; served.py:99 keeps a head serving 2-4 % "left as planned"; capacity is booked per day while the binding limit is per key per minute.
4. Lanes are coupled in planning order (heads_taken, HEAD_COUNT, keep_apart, BOOKED): one change cascades to 4 heads.
5. Thin or stale evidence: a head led on a p95 from 2 calls; one probe failure (DNS, top_p) rejects a route for the run; the 24 h served share judges a head that took over hours ago.
6. Duplicate identities: openai/Qwen3.8-27B and openai/Qwen/Qwen3.8-27B (same key) as separate routes in one chain.
7. Several owners pick the first link (router weights, weight-0 standby, room_sticky, room_start): 10 model switches per 100 room calls.

## 4. Target design (one owner per decision)

1. Eligibility (planner, daily or on events): hard yes/no per lane and route; no single-failure probe veto (2 consecutive).
2. One score per (lane, route): expected seconds per successful answer, Bayesian prior from rating and probe, updated from real calls over one decayed ~24 h window, combining quality, success share, timeout share x its cost, 429 share, p50 latency; replaces the failing mark, slow flag, served demotion, head_failed reliability, rests as head input, fast_second, slow_over_weak, within_bound, clearly_faster, measured_head_first.
3. One order with one hysteresis: the incumbent stays unless the challenger is better by a margin at posterior confidence >= 0.9; delete keep_head_tenure, the dwell stack, settle_ties, step_off_failing_head; planner hourly + events; adapt writes only timeouts and never triggers a replan.
4. One capacity owner (gateway): per-key/per-provider rpm and day buckets (quota_gate, call_meter, quota-state); cross-lane rules collapse to "expected load on a key fits its headroom"; apart_from only as explicit policy.
5. One first-link owner (gateway): a room's home by rendezvous among the top-k by score within the band, weighted by live key headroom; pin/return/fall as one state machine; remove the weight-0 standby copy.

Recent changes in this design: the timeout leg measures the right thing but is a third health owner - fold the timeout share into the score; room_start's diagnosis is right but does nothing live (1 stamped request, fit set from the head's own bars) and weights by daily booking - keep it as the one first-link rule weighted by headroom; the 5-point band is used by ~6 rules with different anchors - one band, in the hysteresis only.

## 5. Step plan

| Step | Change | Expected effect |
|---|---|---|
| S1 | Stop quota-replan replanning on slow-flag moves; drop ADAPT_SLOW from tail_of | 221 replans -> ~0; chain changes fall sharply; small, reversible |
| S2 | Resolve duplicate identities through the identity layer: one route per (key, canonical model) | real fallback diversity; one outcome row per model |
| S3 | A route whose 429 share on a lane is over ~30 % cannot lead it (until the score exists); remove the "volume limited, left as planned" exemption | review stops trying gemini first |
| S4 | The score of section 4 in shadow for a week, then switch; delete the ~12 functions it replaces | |
| S5 | Replace heads_taken, HEAD_COUNT, keep_apart, BOOKED with the per-key headroom constraint | |
| S6 | room_start weighted by headroom; merge room_sticky into it; delete the standby copies | |

Measure each step: head changes per lane per day, A->B->A count, head share, hours lost to failed links, cache share.

## Unsure

10-minute snapshots hide shorter flaps; some changes come from rig-ship deploys (24 reloads in 7 days); per-provider numbers merged by hand; the share of head changes per pass is inferred; whether one score keeps up with allowances that run out during the day is unproven (hence S4 in shadow).
