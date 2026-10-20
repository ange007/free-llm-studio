---
id: rig-model-2026-09-30-nobody-draws-conclusions-from-the-failure-data
project: free-llm
source: owner
severity: important
evidence:
  - "Owner, 2026-09-30: 'who draws the conclusion from this?', 'is it needed at all, how do we use this data?',
    'can we correct the internal rating from this data, or first gather some statistics?'"
  - "4eeb589 (archive: «feat: the rig records and classifies why a room failed») records and classifies every badly-ended room (35 of 58 in 14 days) and model-outcomes scores
    them, but nothing reads either: grep on origin/main finds model-outcomes/room-failures only in their own
    scripts and timers. model-plan does not see them."
  - "Samples are small per model x lane: gpt-oss-20b 17 bad, nemotron-3-super 9, gemini-flash-lite 4,
    nemotron:free 3. Only the first two are large enough to act on. One provider/model string is 4-5 deployments with different timeout, max_tokens, rpm and key, so the rating is keyed by deployment, not by model."
acceptance: "Part A, the rating (main value, no LLM): (1) model-outcomes emits, per deployment (provider/model@lane#settings-fingerprint, from the spend-log model_id), room count n,
  bad count, success rate and a smoothed rate (Beta prior from the lane mean, weight 10 rooms); (2) model-plan
  reads it as an additive outcome term, bounded to +-15% of the model's score, and only where n >= 10; below
  that the term is 0 and the panel shows 'collecting (n/10)'; (3) the first 14 days it runs in shadow: the
  term is computed and model-plan logs and shows 'would move X from lane L', but the assignment does not
  change; after that the owner switches it on by one flag; (4) infra-caused failures (breaker, gateway, canvas
  restart) are excluded from the term; (5) tests with a fixture: n below threshold -> 0, bound holds, infra
  excluded. Part B, the analyst (secondary, weekly): one completion on a free lane over the same fact JSON
  writes at most 10 findings, each number checked against the facts (unverifiable ones dropped); findings
  that suggest a change become proposal files (source: analyst); it never changes lanes itself; it is folded
  into the weekly digest instead of a separate daily job."
generated_by: owner
proposed_on: 2026-09-30
---

# Nobody draws conclusions from the failure data

The data is worth having only if it changes which model gets which lane. That is arithmetic, not
judgement: the outcome term goes into model-plan, bounded, smoothed, and in shadow first, because most
model x lane pairs have fewer than 10 rooms today.

The model-written conclusion is secondary. It is for patterns the numbers do not name, such as "big-file
failures are all on tasks over 3,000 lines". Weekly is enough at about 4 rooms a day. It sits beside the
hourly overseer (rig-panel-2026-09-30-an-hourly-overseer-says-how-the-work-is-going).

## Closed 2026-10-13 (triage): merged into rig-model-2026-09-29-the-rig-does-not-rate-models-by-what-their-rooms-achieve

Every requirement and acceptance item was carried to the target under `## Merged from rig-model-2026-09-30-nobody-draws-conclusions-from-the-failure-data.md (2026-10-13)`.
