---
id: rig-review-2026-11-02-a-project-applies-the-reviewers-own-fixes-by-default
project: free-llm-studio
status: done
priority: P1
severity: major
source: owner-report
estimate_h: 6
depends_on: []
evidence:
  - "Owner, 2026-11-02: add a project setting, on by default, 'automatically accept the reviewer's improvements' - the reviewer that knows what to do right now should do it at once"
  - "rig/review-rounds-report --days 7 on CT 109 (2026-11-02): 212 rooms reviewed, 26 fix rounds sent (median 91 changed lines, quartiles 27/210), 54 rounds reset as worse (46 for files outside the task); findings that carried a patch: agent 12 of 94, static 0 of 68; patch verdicts in shadow: clean 7, not_clean 3, no_patch 2; 8 patch rounds, author_round_saved 6"
  - "docs/OPERATOR.md 'A finding may carry its fix' (rigcore.review.patchapply, rig-wide setting review.patch_apply = shadow since 2026-10-27): clean small patches of BLOCKING findings only; non-blocking improvements become one improvement task per merged task (rigcore.review.improvements, panel.improvefile)"
acceptance: "tests/test_review_fixes_applied_by_project_2026_11_02.py: with the project setting on (the default), a review round whose blocking findings and non-blocking improvements carry clean small patches gets ONE rig-review commit with all of them, the findings and improvements are marked applied (no author round, no improvement task for them), the gate and a re-review of that commit run; with the setting off nothing is applied and today's behaviour stands; a patch that is not clean, too big or outside the task's files is never applied and goes the old way; fails before the change and passes after it, and tests/test_a_finding_carries_its_fix_2026_10_27.py stays green."
---

# A project applies the reviewer's own fixes by default

The reviewer often knows the exact fix, yet a blocking finding becomes an author round of ~91 changed lines and a non-blocking improvement
becomes a separate task after the merge. The mechanism to apply a reviewer's small clean patch exists (in shadow, blocking findings only).
Make it a per-project setting, on by default, and extend it to improvements.

## What changes

1. Settings: `project.review_fixes` (on/off, default on) in the settings registry's project keys, shown in each project's settings on the
   Projects page (en + uk). It replaces the rig-wide `review.patch_apply` mode (a replacement deletes what it replaces); keep the shadow log
   (`review_patch_log`) for every round either way.
2. `rigcore.review.patchapply`: read the project's setting; apply clean patches of blocking findings AND of improvements in one commit by
   `rig-review` (same rules: task's files only, at most `review.patch_max_lines` per patch, `git apply --check --recount` on the reviewed
   head, room not working). Mark applied improvements so `rigcore.review.improvements` does not file them.
3. The reviewer's brief (`brief.PATCH_RULE`, submit_review tool): ask for a patch with every finding and improvement whose fix is small and
   exact (today 12 of 94 agent findings and 0 static ones carried one); the static reviewer too.
4. The reviewer is still never the fixer of record: the rig applies, the reviewer is recorded as the patch's author and excluded from the
   next pick (existing rule).
5. docs/OPERATOR.md: the rule and the register row (section 8) - the shadow row closes; measure 14 days after with
   `rig/review-rounds-report --days 14`.

## Out of scope

Patches bigger than the cap; changing the review verdicts; projects' other settings.

## Built (branch `feat/review-fixes`, 2026-11-02)

- `project.review_fixes` (bool, project scope, default on, stored in the project's entry only when off) is the one switch; `review.patch_apply` is gone
  from the registry, the i18n catalogue and the operator card. The Projects page shows it as a flag beside "parallel-safe" (en + uk).
- `rigcore.review.patchapply.apply_round` runs for every landed `ok` or `changes` round, BEFORE the verdict is saved and the gate published: it judges
  the blocking findings' patches and the patches of the improvements that round gave, applies the clean ones in ONE `rig-review` commit when the project
  is on (off: shadow, the same log), marks them `applied`; an improvement's patch text is dropped once judged. An `ok` round whose improvements were
  applied sends no verdict card and asks no second review: the approval stays bound to the head it judged and the re-check of the rig's commit speaks.
- `improvements.to_file` (read by `panel.improvefile`) leaves applied improvements out of the improvement task; `recheck.state` tells the re-check
  which improvements the rig applied; `fixround.review_minors` leaves applied notes out.
- The reviewer is asked for a patch with every small exact fix: `brief.PATCH_RULE` ("Give it whenever..."), a `patch:` line in `brief.FINDING_RULE`
  (agent brief and static prompt), `patch` on both lists of the static JSON and of the tool, now `submit_review_v5` (v4 to v1 still read).
- `rig/review-rounds-report` counts an improvement's verdict as `improvement_<verdict>`.
- Tests: `tests/test_review_fixes_applied_by_project_2026_11_02.py`, `tests/tier3/test_projects_page.py` (the flag), and the existing tests updated
  where the rig-wide mode became the project setting and the tool became v5.
