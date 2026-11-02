---
id: rig-review-2026-11-02-a-reviewers-fix-is-a-find-and-replace-not-a-diff
project: free-llm-studio
status: proposed
priority: P1
severity: major
source: measurement
estimate_h: 5
files: devtools-stacks/rig-core/rigcore/review/patchapply.py, devtools-stacks/rig-core/rigcore/findings.py, devtools-stacks/rig-core/rigcore/review/brief.py, devtools-stacks/rig-core/rigcore/review/verdict.py, tests/test_review_fix_find_replace_2026_11_02.py
check: rig/slot-test <slot> tests/test_review_fix_find_replace_2026_11_02.py
evidence:
  - "project.review_fixes went live 2026-11-02 (1a1f709b, on by default, patches up to 40 lines). In the next ~6 h: 17 rooms reviewed, 1 round carried patches (1 of 4 agent findings), and both patches were judged not_clean - review_patch_log of room 5e9b2c8c (pie-js-touch-object-gestures-s1): 'error: packages/element/src/pie-editor/selection-overlay.ts: patch does not apply' and the same for selection-overlay.test.ts; nothing was applied"
  - "in the 7 days of shadow before it: clean 7, not_clean 3, no_patch 2 of the patches that came at all; agent findings carried a patch 12 of 94 times, static ones 0 of 68 (rig/review-rounds-report on CT 109)"
  - "a model writes a unified diff with wrong line numbers or context lines far more often than an exact before/after snippet; editing tools (Claude Code, aider) use find-and-replace for that reason"
acceptance: "tests/test_review_fix_find_replace_2026_11_02.py: a finding or improvement that carries {file, find, replace} with `find` occurring exactly once in the reviewed head becomes a clean patch (the rig builds the diff itself and git apply --check passes) and is applied by the existing path; a `find` that occurs 0 or 2+ times is not_clean with that reason; a unified-diff patch is still read; fails before the change and passes after it, and tests/test_review_fixes_applied_by_project_2026_11_02.py stays green."
---

# A reviewer's fix is a find-and-replace, not a diff

The reviewer now may have its small fixes applied by the rig, but its unified diffs do not apply (evidence 1): line numbers and context
are what models get wrong. Ask for {file, find, replace} edits instead - an exact snippet of the reviewed head and its replacement - and
let the rig build the diff, check it with `git apply --check` and apply it by the existing rules (task's files only, the line cap,
one commit, re-review of that commit).

## What changes

1. `findings.py`: a finding/improvement may carry `edits: [{file, find, replace}]` (keep reading `patch`).
2. `review/patchapply.py`: build the diff from the edits on the reviewed head (find must occur exactly once in that file), count its lines
   for the cap, then the existing judge/apply path. Verdict reasons: `find_missing`, `find_ambiguous`.
3. Reviewer brief + tool schema (bump the tool name, e.g. submit_review_v6 - the canvas caches tool schemas by name), agent and static
   reviewers: ask for `edits` for every small exact fix.
4. rig/review-rounds-report: count edits verdicts.

## Out of scope

The cap's value, the re-review step, the project setting.
