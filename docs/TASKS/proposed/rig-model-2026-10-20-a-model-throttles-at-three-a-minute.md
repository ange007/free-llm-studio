---
id: rig-model-2026-10-20-a-model-throttles-at-three-a-minute
project: free-llm
source: operator
severity: major
priority: P1
estimate_h: 3
depends_on: []
evidence:
  - "Measured 2026-10-19 15:50 to 2026-10-20 12:20 UTC (read-only, 104): 207 quota_gate holds 'hold NVIDIA_NIM_API_KEY stepfun-ai/step-5-preview (429)', 206 of them 60 s. All are on that one model, none on any other model of the same account."
  - "No hold followed a high rate: every one was preceded by 10 or fewer step-5 calls in the prior 60 s (median 3). The account as a whole peaked at 20-21 a minute against its 40. So this is a per-model throttle or capacity limit at the provider, not our rate."
  - "Effect on the code lane: its head answered 57% of requests. While the head was held, 41 of 41 answers of code-fb5 came after about 134 s of lane wait, so step p95 was 141 s."
  - "Spend-log rows never show the 429: retries and holds absorb it, so the only record is the journal."
acceptance: "(1) When a 429 arrives, record per model the calls in flight and the calls in the last 60 s, so the limit can be read from data. (2) A per-model concurrency or rpm limit learned from those readings, as data in the learned-limits store, never a constant for a named model. The gateway holds the model under it instead of sending into a 429. (3) A held head falls to its next link at once rather than waiting about 134 s in lane_wait when the hold is longer than the lane's step bound. (4) A live read after a day: step-5 429 holds and the code lane's step p95 both down, with numbers."
generated_by: operator
proposed_on: 2026-10-20
---

# A model throttles at three calls a minute

The head of the code lane gets a 429 at a median of 3 calls a minute, while its account has room for 40. Each 429 holds it for 60 s, and the lane waits about 134 s before it falls back.
