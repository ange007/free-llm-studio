---
id: rig-review-2026-10-10-the-reviewer-is-still-the-authors-model
project: free-llm
source: measurement
severity: low
evidence:
  - "b2316f73 (vicus-settings-59) round 1 and a3e0ad89 (foundation-test-14) round 2: author `nvidia_nim/z-ai/glm-5.3-flash`, reviewer `nvidia_nim/z-ai/glm-5.3-flash` (`review_rounds_history[].author_model/reviewer_model`). a1f3492c round 1: the same."
acceptance: "`review.independence.pick_for_task` never returns a lane whose current model is the author's model while another review lane is served; when none is, the round records `same_model: true` and the card says so. A replay over the three rounds above picks another model."
generated_by: rig-triage
proposed_on: 2026-10-10
---

# The reviewer is still the author's model

Three rounds in four days were judged by the model that wrote the code. Their findings were valid this time, but
an author's own model is the reader least likely to see what it missed.

## Closed 2026-10-11

Fixed by 964c80cb (archive: «fix: a review never goes to the author's own model while another…»): devtools-stacks/rig-core/rigcore/review/independence.py choose_reviewer_lane widens the pool to the other gateway lanes when every pool lane is headed by the author's model (lines 179-186), prefers any different model over the author's own (line 192), and records same_model / reason SAME_MODEL when no other lane is served (lines 203-209); tests/test_reviewer_independence.py gained the three-round case (b2316f73, a3e0ad89, a1f3492c).
