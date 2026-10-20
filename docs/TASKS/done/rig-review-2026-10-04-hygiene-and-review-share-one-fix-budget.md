---
id: rig-review-2026-10-04-hygiene-and-review-share-one-fix-budget
project: free-llm
source: measurement
severity: high
evidence:
  - "Goal records on LXC 109: 11 of 13 rooms have `auto_fix_rounds >= 1`, but only 5 have `fix_goals`. 0877cd56, a8d917b9, 50ab0d53, d26bb8f8, 030c6e08, 6f0a390a had the counter spent without a review fix. 92ef9061 and c262813d reached 2/2 with a single review round each (92ef9061: hygiene note 23:50 + review round 02:49; c262813d: regression reset + round 2)."
  - "Writers of `auto_fix_rounds`: `gate/hygiene.py:341-347`, `gate/rounds.py:367-369,437-441`, `review/reviewer.py:494-497,844,863,959`, `oh-telegram/bridge.py:5073`. Readers: `lanes.py:388`, `panel/states.py:59`, `panel/taskpage.py:200`."
acceptance: "Hygiene, pre-review, regression-reset, refused-done and build-fix rounds each have their own counter and cap; `AUTO_FIX_ROUNDS_MAX` applies to review fix rounds only and is what `Round N of M` in the fix goal and the lane ladder read. A room with one hygiene round and a first review `changes` gets review fix round 1/2, not a lane switch. The panel shows the counters separately. `handover.CARRY_KEYS` carries all of them."
generated_by: rig-triage
proposed_on: 2026-10-04
---

# Hygiene and review share one fix budget

The review loop is designed for two rounds. Other automatic nudges spend the same counter first, so the review
fix is either late, sent on a different lane than intended, or never sent. The message «рев'ю просило правки
(кіл: 2) ...» then hides that the review had only one chance.

## Outcome

Implemented in 3690fd8 (archive) (`fix: the rig bugs that kept reviews from ever approving a branch`, point 3), in
`devtools-stacks/rig-core/rigcore/common/fixbudget.py`:
- `auto_fix_rounds` now counts review fix rounds only, capped by `AUTO_FIX_ROUNDS_MAX`; hygiene, pre-review, regression-reset,
  refused-done and build-fix rounds each have their own field and a cap of `SIDE_CAP` (`SIDE_FIELDS`);
- the lane ladder reads `fixbudget.review_rounds()`; `handover.CARRY_KEYS` carries every counter (`COUNTER_KEYS`);
- the task page shows the counters separately (`panel/taskpage.py`: `fix_rounds` and `side_rounds`);
- a record written before the split reads as `min(auto_fix_rounds, len(fix_rounds_history))` review rounds, so no migration
  script ran. Pinned by `tests/test_fix_rounds_are_counted_per_kind.py`.

Moved here from `proposed/` on 2026-10-04 by the independent review of the orchestration ideas
(`docs/research/2026-10-04-orchestration-ideas-review.md`, "Task 1 (idea 1)": the shared-budget task is done, so idea 1's task
no longer waits on it). What the budget does on a live room after the install is not re-measured here: the review's own limit
section says the post-3690fd8 (archive: «fix: the rig bugs that kept reviews from ever approving a branch») rate of fix rounds that reach `ok` is the open measurement.
