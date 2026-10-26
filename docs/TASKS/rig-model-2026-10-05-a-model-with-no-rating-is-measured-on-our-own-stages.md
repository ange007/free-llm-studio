---
severity: moderate
priority: P1
estimate_h: 12
triage: "Built (415346d1 (archive: «measured rating: free models with no public rating are measured on…») 420070df (archive: «measured rating: measure unrated models a subscription account…») 4982fb95 (archive: «measured rating: newest first, chat by data not by name, free-marked…») 669a2977 (archive: «model-plan: a measured pass reaches its lane when the provider is…»)): measured_rating.py, rating-set, providers.html:224 chip, test_measured_rating. Out of shadow LIVE since 2026-10-18 (providers.yaml:863 on 104 measured_rating_shadow: false, owner): space-bunny passed 7/7 checks and 11/12 review items and sits as a late link on lead-fb2, review-fb4, plan-fb7. Open: OPERATOR.md:118 still says shadow default true and does not record the flip, no normalised scale or public-vs-measured flag, no outcome check of the audition links (2026-10-18)"
---

# A model with no public rating is measured on our own stages, not ranked last

Owner, 2026-10-05: OpenCode Zen lists 11 free models, among them Space Bunny Free (a stealth test model that is said to be among the smartest right now), LongCat 2.5 Preview Free and Ling-3.1-Flash. The rig never used them: Zen was merged with Go, the free list was a hand table from August, and free was decided per provider (fixed by the pricing change, 4033e6a (archive: «rig: the install scripts of the pricing change and the models fold…»)).

A second gap remains. The planner orders candidates by the quality index (benchlm, Artificial Analysis, ...). A stealth or brand-new model has no public rating, so even a strong one lands last or is not placed. It was seen before: `stealth/space-bunny-alpha` on OpenRouter, gone again after 47 h.

## Acceptance
- A usable model with no public rating, a confirmed tool call (capability_carry probe) and a free price gets a measured rating. The rig runs it on a small fixed set of our own stages that have a `check:`: the small-model experiment's set, `docs/research/2026-10-05-small-models-on-concrete-stages.md`. Three short stages are enough, at most once per model per week, and only within the provider's free allowance.
- Score = check green, calls and wall time, the same measures the daily health snapshot uses. It is stored as `rating_source: measured-on-rig` beside the public ones. A measured rating ranks against public ones on one normalised scale, and the method is documented.
- When a public rating appears later, both are shown and the public one is used for ordering, unless the measured one is newer and far apart (flag that for the owner).
- `/providers` shows "оцінка: виміряна на наших задачах (дата)" in the model row.
- No model or provider names in code. Runs only in the test or room infrastructure (no local runs).

## Audit 2026-10-26 (PARTLY)

Built and live (measured_rating.py, rating-set, providers.html chip, test_measured_rating; measured_rating_shadow false since 2026-10-18). Remains: OPERATOR.md:335 still says the shadow default is true and does not record the flip, no normalised scale or public-vs-measured flag, no outcome check of the audition links.
