---
id: rig-model-2026-10-21-no-second-model-of-the-top-band-can-lead-a-room-lane
project: free-llm
source: measurement
severity: major
priority: P2
estimate_h: 3
depends_on: [rig-model-2026-10-21-the-review-lane-is-ranked-by-the-rating-reviews-are-judged-by]
evidence:
  - "model-plan --check on LXC 104, 2026-10-21 evening, with the review lane kept apart from strong's head: `review: stepfun-ai/step-5-preview (rated 77.0) heads strong as well and no other model of its rating band may lead here - left alone`. The band (within 5 points of 77.0) holds minimax-m3.1-flash:free 74.0 (p95 151 s against the 60 s head bound of a long-bound lane), deepseek-v4.1-flash 72.5 (nim: no health record, no answer seen in 24 h), gemini-3.8-flash 75.0, gemini-3.7-flash 74.6 and gemini-3.6-flash (google: 20 requests a day, a room lane needs 300). qwen3.8-max 78.6 and kimi-k3 77.0 are served only by the marked `lead` providers (single-shot, not a room lane)."
  - "Over the 321 review rounds with a known author on record, a review head rated 77.0 reaches 18 of the 24 authors (271 rounds); one model, step-5-preview, is that head for `code`, `strong`, `reasoning` and `review` in the planner's next write."
acceptance: "(1) Read, per lane the planner leads with step-5-preview, which models of its rating band are blocked from leading and by which rule (daily allowance, p95 bound, no answer seen, provider headroom) and what each would take to lead: a probe that gives deepseek-v4.1-flash an answer on record, a measured p95 for minimax-m3.1-flash:free inside the bound of the lane or a time-box for it, the allowance of google's flash models. (2) Where a block is a measurement gap (an answer never asked for), the planner or `model-probe` asks for it; where it is a real limit, it stays. (3) After it, `model-plan --check` shows a model other than the `strong` head leading `review` and the weak-review-report reading is repeated."
generated_by: operator
proposed_on: 2026-10-21
status: done
resolved_on: 2026-10-22
outcome: "Core 4dd32af (and 5f2bc0a) (free-llm-core, branch feat/lane-needs-by-role): the three bars that kept the top band out are the lane's ROLE now, data in lane_roles.py (overridable by the policy's `roles:`, no lane's or model's name in code): `head_p95_max` (plan, review, lead, arbiter, review-static, plan-paid 300 s; strong, reasoning 120 s; code the policy's 60 s), `needs_calls_per_day` (plan and review: what the lane is really asked for over a week with headroom, 191 and 74 a day instead of 300; code, strong, reasoning: the room bar as before) and `short_quota` (plan and review: a model with a smaller allowance may lead, the gateway's quota gate hands the lane on). Acceptance 1 met (below). Acceptance 2: no measurement gap needed asking for - the blocks were bars, and they were the role's to set; the probe of gemini-3.8-flash (20 s over one word) no longer sends it to the tail on a lane with a longer bound. Acceptance 3 met on a copy of the planner staged on LXC 104 (--check, nothing written): `review` is headed by gemini-3.8-flash (75.0, 20 a day) with minimax-m3.1-flash:free (74.0) as its first link, not by step-5-preview; `plan` and `arbiter` by minimax-m3.1-flash:free; `code`, `strong`, `reasoning` unchanged. NOT installed: the weak-review reading cannot be repeated before the core pin, a `--apply --write` and a read of --check after it. Not done: the room lanes (`code`, `strong`, `reasoning`) still need volume - no second model of the top band can lead them."
---

# No second model of the top band can lead a room lane

`review` is now ranked by `overall` and kept apart from `strong`'s head, and says `left alone` because no other model rated within 5 points of the best may lead a room lane today. The rule cannot make a model able to lead; the supply can. Read why each model of the band is blocked, ask for the evidence that is only missing, and leave the real limits.

## Outcome (2026-10-22)

Core 4dd32af, branch `feat/lane-needs-by-role` of free-llm-core (with 5f2bc0a, a crash it found in `keep_apart`). Owner's decision of 2026-10-22: gemini-3.8-flash (75), gemini-3.7-flash (74.6)
and minimax-m3.1-flash (74) are not weak; for a planner, a reviewer or any lane that needs reasoning a low daily allowance or a slow answer is fine.

- **(1) What blocked each model of the band, per lane** (`model-plan --check` on LXC 104, 2026-10-22, before the change; the lanes step-5-preview led: `code`, `strong`, `reasoning`, `review`):
  - gemini-3.8-flash 75.0, gemini-3.7-flash 74.6, gemini-3.6-flash: **20 requests a day** against the 300 a room lane needs (`below_room_floor`: they could not lead, and sat deep in the chain behind
    the models of their provider with an allowance); gemini-3.8-flash also **did not answer the probe in 20 s** (a thinking model: p50 5.6 s, p95 47 s on real calls) and went to the tail as unproven; gemini-3.7-flash
    was refused by the provider at the moment of the check (HTTP 503, high demand: a real limit of that minute).
  - minimax-m3.1-flash:free 74.0: **p95 151 s (p50 86 s) against the head bound**: 120 s on `strong`, `review`, `reasoning` (half the chain's clock), and the 60 s the report said because `fast_second`
    and `single_shot_order` read the policy's bound and not the lane's.
  - deepseek-v4.1-flash 72.5 (nim): no answer on record in 24 h - a measurement gap that stays (it is a link of `review`, not a head).
  - qwen3.8-max 78.6, kimi-k3 77.0: served only by the marked `lead` providers (not a room lane).
- **What changed** (data, `lane_roles.py`; the policy's `roles:` overrides it; nothing names a lane or a model in code): `head_p95_max`, `needs_calls_per_day`, `short_quota`.
  | role | head p95 | head must afford | a short allowance |
  |---|---|---|---|
  | code | 60 s (policy) | the room bar, 300 | behind |
  | strong, reasoning | 120 s | the room bar, 300 | behind |
  | plan, review | 300 s | the week's demand with headroom (83 -> 74, 213 -> 191 a day) | may lead |
  | lead, arbiter, review-static, plan-paid | 300 s | one call (a few a day) | - |
  Measured (spend log, 30 days, calls a day, mean / busiest): code 1137 / 3898, strong 803 / 2722, reasoning 715 / 5005 (last 7 days 161), review 591 / 2158 (159), plan 290 / 2015 (70), lead 55 / 152,
  arbiter 10 / 41, review-static 22 / 97, plan-paid 6 / 19; per task `plan`, `lead`, `arbiter`, `review-static`, `plan-paid` are one call at the 90th percentile, `strong` 79, `reasoning` 19, `review` 13, `code` 10.
- **(3) The live reading** (a copy staged on LXC 104, `--check`, nothing written; installed planner against the branch back to back):

  | lane | head before | head after | first link after |
  |---|---|---|---|
  | review | step-5-preview 77.0 (nim, 57,600 a day, p95 108 s) | **gemini-3.8-flash 75.0** (google, 20 a day, p95 47 s) | minimax-m3.1-flash:free 74.0 (1000 a day, p95 151 s) |
  | plan | gemini-3.5-flash-lite 70.9 (500 a day, p95 14 s) | **minimax-m3.1-flash:free 79.8 (reasoning)** | Qwen3.8-27B |
  | arbiter | gemini-3.5-flash-lite | **minimax-m3.1-flash:free** | gemini-3.5-flash-lite |
  | code, strong, reasoning | step-5-preview | step-5-preview (unchanged, with the same links) | |

  The 20-a-day model heads `review` until its allowance is spent and the gateway's quota gate hands the lane to minimax-m3.1-flash:free. `review-static` and the `lead` lane's free tail keep their heads
  (the tail of `lead` now orders step-5-preview ahead of the slow ones: its bound is 300 s).

## Not done

- The room lanes (`code`, `strong`, `reasoning`) still need volume: no second model of the top band can lead them (`strong` 877 calls a day over 91 rooms, `reasoning` 205: a 20-a-day model is spent
  in minutes, a p50 of 86 s is a slow room). They keep the room bars; when the rig's «strong plan before the first room» step has a lane of its own, give that lane the planner's bars
  (`roles: {strong: {head_p95_max: 300, needs_calls_per_day: demand, short_quota: head}}`, or a new lane: it needs no code).
- One model still heads several lanes: minimax-m3.1-flash:free heads `plan` and `arbiter` (step-5-preview carries a lead penalty of 4: tool rate 0.67, marked slow by `--adapt`).
  `roles: {plan: {apart_from: [strong]}}` keeps a lane's head off another's where the band allows; not set by default.
- Installing: the core pin, an `--apply --write` and a read of `model-plan --check` after it. The weak-review reading (`rig/weak-review-report`) is repeated after it.
- deepseek-v4.1-flash needs an answer on record before it may lead anything (a probe, a call).
