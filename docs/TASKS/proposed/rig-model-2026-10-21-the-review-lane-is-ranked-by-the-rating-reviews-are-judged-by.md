---
id: rig-model-2026-10-21-the-review-lane-is-ranked-by-the-rating-reviews-are-judged-by
project: free-llm
source: operator
severity: major
priority: P2
estimate_h: 4
depends_on: [rig-model-2026-10-21-the-planner-publishes-each-lanes-derived-floor]
evidence:
  - "2026-10-21 weak-reviewer rule (rig d7e281aa): an approval is strong only when the reviewer's `overall` reaches max(floor, author's overall). Measured on the live config: `review`/`reasoning`/`plan` heads are gemini-3.5-flash-lite at overall 61.0, `code` Qwen3.8-27B 70.5, `strong` step-5-preview 77.0."
  - "So the first reviewer pick now goes to the `strong` lane for 23 of 24 authors (91% of rounds): one model carries nearly every review on top of its room work, and for authors rated 77 (step-5-preview itself, 9% of rounds) no lane reaches the bar and the merge becomes an owner card."
  - "The planner ranks the review lane by the same agentic-weighted score as the work lanes; the rig judges reviews by `overall`. The two disagree a lot (deepseek-v4.1-flash 84.4 agentic / 66 overall, qwen3.8-27b 82.4 / 69, glm-5.3 78.6 / 64)."
acceptance: "(1) The planner ranks the `review` lane's chain by the rating reviews are judged by (`overall`, from the quality index), from data, no model names. (2) The review lane's head and its first links are distinct from the `strong` lane's head where an equally rated model exists, so reviews do not all land on one model. (3) model-plan --check on the live config shows the review lane's head overall and how many recent authors it reaches; the weak-review-report share of rounds that need a second review or a card goes down against the 2026-10-21 reading (9% card, ~9% second review). (4) No change to the work lanes' ranking."
generated_by: operator
proposed_on: 2026-10-21
---

# The review lane is ranked by the rating reviews are judged by

The rig now judges a review by the reviewer's `overall` rating against the author's. The planner still fills the `review`
lane by the agentic-weighted score, so the review lane's head (overall 61) is weaker than most authors, and the reviewer
pick falls through to the `strong` lane. One model then does nearly all reviews, and an author on that same model has no
reviewer at its level.

Rank the review lane by `overall`, keep it distinct from `strong` where the ratings allow, and measure the share of
second reviews and owner cards before and after.
