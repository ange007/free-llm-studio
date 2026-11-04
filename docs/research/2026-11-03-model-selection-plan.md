# Model selection: the plan after two independent reviews (2026-11-03)

Inputs: 2026-11-03-model-selection-independent-review.md (Opus) and a second-level review (Fable, read-only, checked against origin/main
a848229 and the live spend log; installed files md5-identical to origin/main).

## What the second review changed

1. Load-dependent evidence (429 share, timeout share) must not enter the planner's order: it is produced by being head (the head carries
   the load, collects the refusals, loses the head, the challenger inherits them) - a control loop with the plant inside it. Such signals
   live at call time as gateway holds; the planner sees load-independent facts only (rating, tool rate, context, p50/p95 when answering,
   learned day allowance, the 6 h Wilson timeout leg as a model x prompt-size property).
2. The gateway already owns the fast half and it works (quota_gate breaker with doubling hold, call_meter per-key bucket, room pins);
   every measured pathology is planner-side (222 replans/7 d, 44 proxy starts/7 d, 5 of 14 heads under 90 min old).
3. Keep the lane objectives lexicographic (quality band as a gate, seconds inside it - lane_roles.rank already has three objectives);
   unify only the measure (one expected_wait, one failure-share reading).
4. Exploration cures thin evidence: room_start over a non-empty fit set (inert today: every stamped request fit=0, no config row has a
   weight); later Thompson sampling per new room (never per call, so the cache is untouched).
5. Day buckets must be learned and paced at the gateway (google 429 on final rows 40-53 % at 13-14 UTC; the policy's `capacity: google
   14400` does not hold against per-model RPD).
6. For the agent class, queue up to ~10 s at a key hold for the pinned link instead of a cold fallback (~22k of 25k prompt tokens cached on code).

## Steps (each measured, each with a rollback)

| Step | Change | Metric | Rollback |
|---|---|---|---|
| S1 | quota-replan: no replan on slow-flag moves; drop ADAPT_SLOW from ordering.tail_of | replans/day 32 -> <= 2; proxy starts/7 d 44 -> ~24; head changes/day | revert 2 files |
| S2 | one route per (key, canonical model) via the identity layer | no chain with two rows of one model | revert |
| S3 | room_start_fit keeps may_lead, band, not failing/spent/kept-apart; drops lead-penalty-0, boxed and 120 s-timed legs | first calls with fit >= 2 on code/strong > 80 %; cache share >= 70 % | `room_start: off` |
| S4 | failing mark published as a gateway hold; delete the step-off replan path and the 30-min reorder gap | hours lost to failed links 72 h/7 d -> < 30 | `timeout_max: 0` / revert |
| S5 | paced learned day buckets; queue at key holds for the agent class | google 429 13-15 UTC 50 % -> < 10 %; room switches 9.8 -> < 5 per 100 | setting off |
| S6 | Thompson weights for room_start from live evidence; delete served demotion, standby copy, fast_second, slow_over_weak | steps answered within bound; cache share; A->B->A -> 0 | `mode: equal` |
| S7 | collapse the hysteresis stack to plan_gate.hold_members; BOOKED/HEAD_COUNT/keep_apart -> rpm-per-key head cap + apart_from | planner size; goldens unchanged on heads | revert |

Held: core fix/room-start-band-from-head (cb5ee97) is superseded by S3.
Open questions (to settle on the way): does LiteLLM 1.99 consult async_filter_deployments on every fallback hop (one live check with a
held link); which fit-set bar empties each lane (a verbose --check); pacing per role so a decisive 09:00 review batch is not starved.

## Status 2026-11-05

- S5 live (core 79f51f3): google 429 share 13-15 UTC predicted 88.4 % -> 5.2 %. Per-model 429 hold on router-opened streams fixed (d29afa4).
- S7 deferred with reasons: BOOKED/HEAD_COUNT feed many selection passes (heads cannot stay identical), keep_head_tenure was added on purpose (10-26: 222 changes, 89 flips), the per-key rpm cap needs several-keys first, and the replay must run with --replan-every 60 to judge the hold stack. Order when resumed: keep_head_tenure into hold_members (one dwell from head_since), then BOOKED, then HEAD_COUNT/keep_apart, each with its own replay.
