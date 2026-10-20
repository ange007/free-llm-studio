---
id: rig-split-2026-10-12-an-unreadable-split-answer-parks-a-task-for-a-person
project: free-llm
source: measurement
severity: major
evidence:
  - "2026-10-12 rig-autodispatch on 109: `kontrl-e2e-61-six-feature-specs-red` blocked_on `wants a split by a person: the answer holds no JSON object`, `kontrl-ts-16e-vue-components-lang-ts` blocked_on `... the answer is not valid JSON (Expecting ',' delimiter: line 1 column 821 ...)`; both are never dispatched while the mark stands"
  - "gateway spend log, caller rig-autodispatch-split, 2026-10-10..11: 14 of 30 calls ended at 4996-5000 completion tokens - the `max_tokens=5000` of `rigcore.split.gateway_complete` - on the lane's reasoning models (muse-glimmer-30b, gemini flash); the plan was cut off mid-JSON"
  - "`/var/lib/review-server/plans/<task>.plan.json` keeps only `attempts: 2` and the parse reason, never the raw answer"
acceptance: "an unreadable answer (fenced, prose-wrapped, cut off, invalid) is parsed or repaired, asked once more with a short JSON-only prompt, then once on another lane; only then is the task parked and its blocked_on names the attempts; old `wants a split by a person: the answer ...` marks are lifted by the next autodispatch pass; tests/test_task_split.py covers each"
generated_by: measurement
---

# An unreadable split answer parked two tasks for a person

Root cause: the token limit (5000) was spent by the reasoning model before the JSON ended; two such answers in a
row (the same ask twice, same lane) parked the task. Fixed in `rigcore.split`: wide limit (12000), the first
decodable object with a `stages` list is taken wherever it sits, a cut-off answer is worded as such, attempt 2 is a
repair prompt with the schema (shorter when cut off), attempt 3 goes through `complete_alt` (the `strong` lane), and
the mark reads `no usable plan after 3 attempts (1: ...; 2: ...; 3: ...)`. `rig-autodispatch` lifts the old
`the answer ...` marks (`rigcore.split.unpark`) once per pass, live mode only.

Not done: a gateway JSON mode (`response_format`) - no other rig caller uses one and the lane is mixed-provider.
The raw unreadable answer is still not kept; a later change could store it in the plan record.

- [x] parse, repair, other lane, park-with-attempts, un-park, tests
