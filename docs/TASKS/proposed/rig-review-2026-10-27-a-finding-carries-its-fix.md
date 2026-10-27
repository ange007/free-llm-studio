---
id: rig-review-2026-10-27-a-finding-carries-its-fix
project: free-llm-studio
status: proposed
priority: P1
evidence:
  - "Owner, 2026-10-27: the review at the end of a room should write detailed fixes, or fix at once since it already knows the problem."
  - "Today a finding reaches the author room as `path:line - what` (rigcore/review/fixround.py review_text); the room rebuilds the context and fixes it; rounds are often reset as worse than an earlier one (e.g. pie-js-30 notes: round 4 worse than round 2, round 1 worse than round 0)."
  - "Some reviewers are static reads on lanes without tools (review-static, lead): they cannot edit."
acceptance: "(1) a measurement over 14 days: share of rooms with >= 1 fix round, rounds to approval, rounds reset as worse, by reviewer kind; (2) a reviewer may attach a suggested patch to each finding (unified diff against the reviewed head), carried to the fix round as a patch to apply, not prose; (3) findings whose patch applies cleanly and touches only the task's files and at most N lines are applied by the rig itself, then the gate runs and a short re-check reads only that diff - no author round; (4) the measurement repeated after 14 days shows fewer rounds and fewer reset rounds; independence kept: whoever wrote a change is never its only reviewer."
---

# A finding carries its fix

The reviewer understands the defect; the author room gets a line of text and has to rediscover it. Making the reviewer the
fixer would break independence (the fixer becomes the author and needs a review of its own) and is impossible for static
reviewers. Instead: the finding carries a suggested patch; small clean patches are applied by the rig and re-checked
narrowly; the rest go to the author room as patches to apply. Measure first (rounds, resets), then build, then measure again.
