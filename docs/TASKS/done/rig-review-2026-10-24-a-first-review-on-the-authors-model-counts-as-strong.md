---
id: rig-review-2026-10-24-a-first-review-on-the-authors-model-counts-as-strong
project: free-llm
source: review
severity: minor
status: done
resolved_on: 2026-10-25
outcome: "reviewstrength.note_strength: a first round whose reader is the author's own model (same_model, no review_second_same) is weak, clause SAME_FIRST, and goes to the second review; SAME_FRESH stays the second review's last resort"
depends_on: []
evidence:
  - "rigcore/common/reviewstrength.py `assess`: a pick with `same_model` is strong with clause SAME_FRESH. The module docstring reserves that for the SECOND review's last resort (a fresh room on the author's own model). independence.judged_pick sets `same_model` again when a lane falls to a link that is the author's model, so a FIRST review answered by the author's own model through a fallback is judged strong too (found 2026-10-24 while fixing the fallback re-ask)."
acceptance: "SAME_FRESH counts as strong only for a round asked as the second review's same-model fallback (`review_second_same`); a first round answered by the author's model through a fallback is weak (`below_author` or a new clause) and goes to the second review. Test next to tests/test_reviewer_answered_by_a_fallback_2026_10_24.py; run: rig/slot-test <slot> tests/test_reviewer_answered_by_a_fallback_2026_10_24.py tests/test_weak_reviewer_approves_alone_2026_10_21.py tests/test_rigcore_layers.py."
generated_by: agent
proposed_on: 2026-10-24
priority: P3
estimate_h: 1
---

# A first review that falls to the author's own model counts as strong

The "same model, fresh room" clause was meant for the second review's last resort only. A first review that a lane hands to the
author's own model via a fallback link is now judged strong by the same clause, so the author effectively approves its own work.
