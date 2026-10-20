---
id: rig-review-2026-10-20-a-weaker-reviewer-approves-alone
project: free-llm
source: operator
severity: major
priority: P1
estimate_h: 3
depends_on: []
evidence:
  - "pie-js-40 (2026-10-18): the heir room 6a396b94 merged head 457af4b on its own round-2 review. That review came from the last-chance lane (a lower-rated reviewer) at 01:29. The predecessor a4094f83 had rejected an earlier head, f43716b, with a blocker at annotate-object.ts:225. The blocker was in the heir's review brief and was still open, and the weaker reviewer did not see it. The operator later rewrote the task with the defects that had merged (segment vs infinite line, ellipse not centred, rounded corners)."
  - "The 2026-10-20 heir gate (dc6845d5) cannot catch this: the approval was the heir's own and bound to the merged head. The record cannot tell a weak 'ok' from a correct one."
  - "Today an approval counts the same whichever lane and model gave it: the review lane's head, or a last-chance fallback rated far below the review lane's floor."
acceptance: "(1) A review answered by a model rated below the review lane's own floor (tier min_quality, derived) cannot let a merge through alone. Its approval is recorded as weak, with the model and rating. (2) A weak approval goes either to a second review on a model at or above the floor, when the lane has one available within the room's budget, or to the owner's card as a decision, with the reviewer's model and the open findings shown. (3) A rejection from a weak reviewer still counts: a weak 'no' blocks, a weak 'yes' does not merge. (4) The rule is data: the floor comes from the planner's tier, no model names. (5) Tests: a weak approval does not auto-merge; a strong one does; a weak rejection blocks. (6) A read of the last 30 days: how many merges rested on a reviewer below the floor, named."
generated_by: operator
proposed_on: 2026-10-20
---

# A weaker reviewer approves alone

A merge can rest on an approval from a fallback model rated well below the review lane's floor. That is how pie-js-40 merged with a blocker still open.
