---
id: rig-bridge-2026-10-26-the-round-guard-reverts-test-files-the-branch-itself-added
project: free-llm
source: measurement
severity: major
evidence:
- 'room 38d600cf (components/vue-block-builder vbb-tests-schema-roundtrip-fixtures) goal record `round_regressions`: round 3 (from 2eaf8b5) and round 5 (from 2a77fdd) reset to round 1 edd65bc, reasons_en "test files deleted or emptied: tests/fixtures/roundtrip.spec.ts" (round 3 also "files outside the task (2): node_modules, vitest.config.ts")'
- 'vbb canonical repo: `git diff --name-status $(merge-base master edd65bc) edd65bc` shows `A tests/fixtures/roundtrip.spec.ts` - the file is the branch''s own, not on the base; both resets kept as refs/rig-backup/vbb-roundtrip-2a77fdd and -2eaf8b5'
- 'devtools-stacks/rig-core/rigcore/gate/rounds.py worse_reasons (installed 0752476e): `dead` = every deleted/emptied test of the best..current diff, with no look at the base; `_range_block` read every diff `--no-renames`, so a `git mv` of a spec was a D plus an A'
acceptance: worse_reasons counts a deleted or emptied test only when the round's own diff over the base also has it gone or empty, and parse_diff reads renames as no deletion; proven by tests/test_round_guard_branch_own_tests_2026_10_26.py (fails on 0752476e, passes after) and tests/test_gate_rounds.py unchanged.
generated_by: agent
proposed_on: 2026-10-26
touches: [rigcore/gate/rounds.py]
---

# The round guard reverts test files the branch itself added

## Why
The s1 guard (`round_regression_check`) compares a round with the best earlier one. It counted any test file the round deleted as a regression -
even one the branch itself had added in an earlier round and its own reviewer asked it to remove - and reset the branch twice (evidence 1-2).
The same diff was read with `--no-renames`, so a spec moved with `git mv` read as a deleted test.

## What changed
- `parse_diff` reads `R<n>\told\tnew` lines: both paths are changed, neither is a deleted test.
- `_range_block` reads the name-status with `-M` (the size rows keep `--no-renames --diff-filter=M`).
- `worse_reasons` counts a round's deleted/emptied test only when `current` (the round's own diff over the base) says the base lost it;
  `_snapshot` keeps `emptied_tests` beside `deleted_tests` for that.
- s2 (`pre_review_blockers`) already read the diff over the base; with `-M` a moved spec is no blocker there either.

## Out of scope
`gate.hygiene`'s mass-delete count (a different question: many files deleted in one top directory; a move within one directory already
balances there).

## Outcome (2026-10-26)
Branch `rig-fixes-1026`, commit "round guard: a deleted test counts only when the base has it, and a moved test is no deletion".
New tests 6/6 green on CT 109 slot `rig-fixes-1026`; 5 of them fail against 0752476e (slot `rig-fixes-1026-pre`). tests/test_gate_rounds.py and
tests/test_regression_check_ignores_the_rooms_own_docs.py unchanged and green. Not shipped. On the 38d600cf replay, round 5 would not be reset
(its only reason was the branch's own file); round 3 still would be (node_modules and vitest.config.ts outside the task).
