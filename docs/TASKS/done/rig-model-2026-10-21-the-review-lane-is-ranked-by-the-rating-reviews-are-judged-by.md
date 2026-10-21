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
status: done
resolved_on: 2026-10-21
outcome: "Core 193bb94: two role fields in lane_roles.py, both data (the policy's `roles:` overrides them, no lane's or model's name in code): `weights` (the review role: the rating alone, `RATING_ONLY`) and `apart_from` (the review role: [strong]); `lane_order.keep_apart` is the pass. Acceptance 1 met: the review chain is ranked by `overall` alone (live --check: glm-5.3-flash 71.3 leaves the chain, deepseek-v4.1-flash 72.5 enters). Acceptance 4 met: the golden diff changes only the review lane's scores and the published floors; no other lane's score or order. Acceptance 2 is met in rule and NOT in the live reading: no other model of the review band (within 5 points of step-5-preview 77.0) may lead a room lane today, so the head stays step-5-preview, the model that heads `strong`, and the report says `left alone`. Acceptance 3: the head's rating is on a line in the report; 18 of the 24 authors on record (271 of 321 rounds) are reached by a head rated 77.0, 7 (108 rounds) by the live config's head rated 61.0. The weak-approval share is measurable only after the install. Not installed."
---

# The review lane is ranked by the rating reviews are judged by

The rig now judges a review by the reviewer's `overall` rating against the author's. The planner still fills the `review`
lane by the agentic-weighted score, so the review lane's head (overall 61) is weaker than most authors, and the reviewer
pick falls through to the `strong` lane. One model then does nearly all reviews, and an author on that same model has no
reviewer at its level.

Rank the review lane by `overall`, keep it distinct from `strong` where the ratings allow, and measure the share of
second reviews and owner cards before and after.

## Outcome (2026-10-21)

Core 193bb94 (free-llm-core, branch feat/review-lane-overall; the floors it needs are 0533578, see rig-model-2026-10-21-the-planner-publishes-each-lanes-derived-floor).

- **(1) Ranked by `overall`, from data.** The role table of `lane_roles.py` gives the `review` role `weights: RATING_ONLY` (rating 1, speed/capacity/price/reliability 0) and `category: overall`; `scoring.weighted_score` lays a role's weights over the tier's `want`. Nothing else in the planner knows the lane. Before, the lane scored like a work lane: rating beside allowance, speed and reliability, so the lane's pool held `glm-5.3-flash` (71.3) in its chain while `deepseek-v4.1-flash` (72.5) stood outside it. The index's `agentic` does not enter the review lane (it never did: the lane's category was `overall`; what differed was the weights).
- **(2) Distinct from `strong`'s head where an equally rated model exists.** `apart_from: [strong]` and `lane_order.keep_apart`, a pass after the served check: the band is the planner's own (`head_order`: within 5 points of the best rating, nothing blocked from leading); the model of `strong`'s head, on any provider, gives the head to the best other model of the band that meets the role's measured requirements and carries at most 4 more lead penalty than the head it replaces; it stands behind the band's other models and stays in the lane. The lanes keep the demand order (a draft that planned `review` after `strong` moved reasoning, plan and strong in the golden through the capacity booking, and was dropped): a lane not planned yet is read from the live config.
- **(3) The live reading** (`model-plan --check` on LXC 104, installed planner against the branch, back to back, 2026-10-21 evening): the head of `review` is step-5-preview, overall 77.0, with and without the change. The rule found no other model of the band able to lead and said so (`review: stepfun-ai/step-5-preview (rated 77.0) heads strong as well and no other model of its rating band may lead here - left alone`): minimax-m3.1-flash:free 74.0 has a p95 of 151 s against the 60 s head bound, deepseek-v4.1-flash 72.5 has no answer seen in 24 h, gemini-3.8-flash 75.0 and gemini-3.7-flash 74.6 have 20 requests a day against the 300 a room lane needs. The chain behind the head changed (above). Reach, over the 321 rounds with a known author on record (24 authors, 5 of them unrated = 21 rounds): a head rated 77.0 reaches 18 authors and 271 rounds (84%); the review head the LIVE config holds, gemini-3.5-flash-lite 61.0, reaches 7 authors and 108 rounds (34%). The planner's next write moves the head from 61.0 to 77.0 whether or not this change is installed. The share of rounds that need a second review or a card (9% and ~9% on 2026-10-21) cannot be read before the install; `rig/weak-review-report` is the reading to repeat.
- **(4) No change to the work lanes.** The golden diff of the planner (7 cases) changes: the review lane's score column and the scores of its fallbacks (the order is the same in the fixture), and, in the two `--write` cases, `guard.json` with the published floors. Not one other lane's line moves. No other shipped role has `weights` or `apart_from` (a test holds it).

## Not done

- The concentration on one model stays: with step-5-preview at the head of `review` and `strong` and the other models of its band unable to lead a room lane, one model carries every review it can. The rule is in place and gives way as soon as a model rated within 5 points of the best can lead (a daily allowance of 300 or more, a p95 inside the bound, an answer seen in the day). Filed: rig-model-2026-10-21-no-second-model-of-the-top-band-can-lead-a-room-lane.
- Authors rated 77 (step-5-preview itself, kimi-k3: 44 rounds) have no reviewer at their level in `review`; unchanged by this.
- Not installed: it needs the core pin, an `--apply --write`, and a read of `model-plan --check` after it.
