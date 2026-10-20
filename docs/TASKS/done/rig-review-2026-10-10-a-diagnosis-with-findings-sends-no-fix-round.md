---
id: rig-review-2026-10-10-a-diagnosis-with-findings-sends-no-fix-round
project: free-llm
source: measurement
severity: medium
evidence:
  - "1575f99c (pie-js-24-s18): verdict `diagnosis` with one blocker (`packages/element/src/__tests__/display-resolution.test.ts` does not exist); merge_why says «рев'ю просило правки (кіл: 1)», but `land_review_round` runs `auto_fix_round` only for `changes` (`rigcore/review/reviewer.py`, `if verdict == VERDICT_CHANGES and prow.get('review_findings')`), so nothing was sent. a1f3492c round 4: `diagnosis` with 3 findings."
  - "5 `diagnosis` verdicts in the window; 2 carried blocker/major findings."
acceptance: "A `diagnosis` that carries blocker/major findings goes through the fix loop exactly like `changes` (or `verdict_by_rule` records it as `changes`); a `diagnosis` with no findings (wrong branch checked out) still goes to the owner. `test_review_that_converges.test_diagnosis_passes_through_unchanged` and `test_reviewer_independence.test_a_diagnosis_is_not_filtered` updated to the rule."
generated_by: rig-triage
proposed_on: 2026-10-10
---

# A diagnosis with findings sends no fix round

The reviewer brief uses `diagnosis` for "the diff and the task describe different things" - which is the strongest
"changes" there is - but the loop treats it as a stop. The merge card then says the review asked for changes.

## Closed 2026-10-11

Fixed by 6af1b816 (archive: «fix: a reviewed room gets its fix round - recommend the attempt with…») (commit subject: 'a diagnosis with a blocker is changes'); a diagnosis with no findings still goes to the owner. Verified from the commit.
