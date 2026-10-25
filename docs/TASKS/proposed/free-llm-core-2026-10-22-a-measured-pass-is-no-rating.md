---
id: free-llm-core-2026-10-22-a-measured-pass-is-no-rating
project: free-llm-studio
source: measurement
severity: low
priority: P3
estimate_h: 6
depends_on: [free-llm-core-2026-10-22-measured-rating-spends-calls-on-ids-that-are-not-chat-models]
evidence:
  - "LXC 104, 2026-10-22: four free models have a measured PASS (nex-agi/Nex-N2.5-Pro 11/12 + 7/7, longcat-2.5-preview-free 10/12 + 7/7, beam-free 11/12 + 7/7, space-bunny 11/12 + 7/7) and the planner still reads each as unrated: `measured_rating` places an audition (a late link of lead, review, plan), it writes no rating. beam-free sits in code-fb5 with `coding ~ 25%` only because the planner's backfill read it as the base of a BenchLM quantization family (beam1.0501ba23b 68.0)."
  - "The design (cited by measured_rating.py: docs/research/2026-10-18-measured-rating-design.md, not in this repo) kept `placement without calibration`: pass = 80% of the review items and 5 of 7 checks and the tool call, with no mapping to the index's scale. A model that passes by 12/12 and one that passes by 10/12 are the same to the planner."
  - "Cost of a calibration: the same 25 calls on N models the index already rates. 12 free models spread over ratings 30..75 are 300 calls once (NIM carries it in 0.5% of a day)."
acceptance: "(1) `measured_rating --calibrate` runs the set on up to 12 free models that have a published `overall` and stores their pairs (pass score, rating) in the store; it refuses a provider whose share cannot afford it. (2) With at least 8 pairs and a monotone fit, a measured model gets `quality` = the fitted rating x 0.85 (`rating_source: measured-on-rig`, `imputed` like an AA-only row) in the catalogue, for the lanes whose category the set speaks for (`overall`, `reasoning`); fewer pairs or a non-monotone fit leave the audition as it is. (3) A measured figure never outranks a published one for the same id, and is dropped when the model is measured again and passes less. (4) Tests: the fit on a made-up set of pairs, the 0.85, the refusal, the rule that a published figure wins. The planner's goldens are re-recorded only if a measured row enters a lane in the fixture."
generated_by: the agent that audited why served models have no rating
proposed_on: 2026-10-22
---

# A measured pass is an audition, not a rating

The planner ranks by a number. A model nothing publishes a number for (the stealth and free ids that live two days, the private ones) has none after a pass either: it is a late link
of three lanes and never a head. That is a safe default and it is the right one while nothing is calibrated; it also means the rig learns nothing about how good a passing model is, and
the panel keeps showing an empty rating for models the rig has measured seven ways.

Proposal, to be decided by the owner (it changes what a rating means in the panel and in `lane_floors`): calibrate the set once on the free models the index rates, fit pass score to
rating, and let a measured model carry the fitted rating at the same 0.85 an imputed score carries. Nothing is switched on here; `measured_rating_shadow` is already `false` and stays as it is.
