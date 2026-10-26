---
id: rig-review-2026-10-26-no-weak-first-reviewer-that-decides-nothing
project: free-llm-studio
source: owner
severity: minor
status: done
resolved_on: 2026-10-26
outcome: "independence.first_review_pick: with no non-author model at the bar the first review starts on the author's own model in a fresh room (pick.fresh_same, strong SAME_FRESH); an accidental fallback stays weak SAME_FIRST"
depends_on: []
evidence:
  - "Owner, 2026-10-26: too often a weaker model reviews first, and only after that the author's own model reviews again in a fresh room without context."
  - "independence.pick_for_task picked a lower-rated reviewer when none reached the bar; reviewstrength.assess called that round weak (BELOW_FLOOR/BELOW_AUTHOR), so its ok never merged alone, and start.second_review then asked the author's own model in a fresh room: the first round was pure cost."
acceptance: "No model at the bar: the first round is the author's own model in a fresh room, strong (SAME_FRESH), and no weak round runs. A model at the bar: picked as before. An accidental fallback to the author's model: still weak (SAME_FIRST). Run: rig/slot-test reviewpick tests/test_weak_reviewer_approves_alone_2026_10_21.py tests/test_reviewer_answered_by_a_fallback_2026_10_24.py tests/test_a_first_review_on_the_authors_model_is_weak_2026_10_25.py"
generated_by: agent
proposed_on: 2026-10-26
priority: P2
estimate_h: 1
---

# No weak first reviewer that decides nothing

When no non-author model reaches the bar (`reviewstrength.needed_rating`), the first review no longer starts a weaker reader whose `ok` cannot merge. `independence.first_review_pick`
asks `pick_for_task` for the author's own model (`allow_same=True`, `min_rating=need`) and marks the pick `fresh_same`; `note_strength` counts that deliberate fresh-room choice strong.
When the author's own model cannot serve either, the earlier path stands (weak round, `second_review`, the owner's card). See the rule in docs/OPERATOR.md.
