---
id: rig-review-2026-10-04-review-diffs-are-two-dot-against-a-moved-base
project: free-llm
source: measurement
severity: high
evidence:
  - "agent-canvas, 2026-10-04: `git diff --name-only future..task/...pie-js-13...-0877cd56` = 28 files, `future...` (three-dot) = 6; base is 14 commits ahead of the fork. pie-js-24-s15 33 vs 11, pie-js-25 31 vs 8, vicus-e2e-60 120 vs 24."
  - "Reviewer findings on 4e0d1e92/262ab040: «The diff deletes the merged pie-js-12-s1 work», «reverts the merged pie-js-04 work»; d26bb8f8: 5 of 5 blockers are deletions of other tasks' work (SSR, TariffOrdersSeeder, settings tabs)."
  - "Code: `rigcore/review/static.py:92,110,236,238`, `gate/hygiene.py:120,122,129`, `gate/rounds.py:190`, `merge/policy.py:578`, `git.py:1019,1030` all use `\"$BASE\"..branch`; `review/brief.py:35` (agent reviewer) already uses `...`."
acceptance: "Every diff the rig builds for review, hygiene, pre-review, regression and merge-eligibility compares the branch with its merge-base with `$BASE`. On a branch whose base is 14 commits ahead, the changed-file list equals `git diff --name-only $BASE...branch`; a test fixture with a moved base produces no `deleted` entries for files the branch never touched. Re-running the review of 4e0d1e92's branch yields no finding about pie-js-12-s1 or pie-js-04."
generated_by: rig-triage
proposed_on: 2026-10-04
---

# Review diffs are two-dot against a moved base

A two-dot `git diff A..B` is a tree-to-tree comparison. When the base has moved on, everything it gained since
the fork shows as removed by the branch, so the reviewer and the hygiene gate report deletions and reverts the
room never made. The rooms then «fix» phantom problems or cannot fix them.

Do: add one helper next to `base_branch_cmd` that sets `$MB=$(git merge-base "$BASE" "<branch>")` and diff
`"$MB"..branch` (or `"$BASE"..."branch"`), and use it at the sites listed in the evidence. Consider rebasing the
task branch on `$BASE` before the first review as a separate change.

## Closed 2026-10-11

Fixed by 3690fd84 (archive: «fix: the rig bugs that kept reviews from ever approving a branch») (item 1): every branch-against-base diff takes its range from rigcore.git.diff_range (base...branch); tests/test_branch_diffs_use_the_merge_base.py.
