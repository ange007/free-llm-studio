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
---

# No second model of the top band can lead a room lane

`review` is now ranked by `overall` and kept apart from `strong`'s head, and says `left alone` because no other model rated within 5 points of the best may lead a room lane today. The rule cannot make a model able to lead; the supply can. Read why each model of the band is blocked, ask for the evidence that is only missing, and leave the real limits.
