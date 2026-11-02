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

## Measurement before (2026-10-27, 14 days, `rig/review-rounds-report --days 14`)

Read-only, from the bridge's goal records on CT 109 (`/opt/stacks/studio-bridge/data/run-snapshots`, live `*.goal.json` and retired
`*.goal.json.gone`, task rooms only) and `git diff --numstat` of the project trees (`/opt/data/projects`). A record keeps the last five review
rounds and five fix rounds of a room, so a long room's early rounds are not seen.

| measure | value |
|---|---|
| task rooms with a review round | 198 (92 tasks) |
| rooms with >= 1 review fix round | 45 of 198 (23 %); tasks: 32 of 92 (35 %) |
| review fix rounds sent | 40 |
| rounds to the first approval, per room | 104 rooms approved: 96 at round 1, 6 at 2, 1 at 3, 1 at 4 (mean 1.11); 94 rooms never approved in the room |
| rounds to the first approval, per task (over its rooms) | 62 tasks: 47 at 1, 9 at 2, 3 at 3, one each at 4, 5, 6 (mean 1.44) |
| rounds reset by the round guard as worse | 163 in 51 rooms: files outside the task 145, tests deleted or emptied 29, more failing tests 5 |

By reviewer kind (landed rounds in the window; static = `review-static`, `lead`; agent = a reviewer room):

| | rounds | `changes` | findings | `changes` then another round in the room | ... that was `ok` | ... repeated a finding | a reset between |
|---|---|---|---|---|---|---|---|
| agent | 250 (+10 void) | 107 (43 %) | 212 | 34 | 18 (53 %) | 6 (18 %) | 21 of 107 |
| static | 70 (+4 void) | 43 (61 %) | 128 | 16 | 7 (44 %) | 8 (50 %) | 7 of 43 |

By finding kind (340 blocking findings): blocker 157, major 183; code 198, test 87, doc 55. `changes` rounds by their number of findings:
1: 58, 2: 37, 3: 26, 4+: 28, 0: 1.

How often a finding is small and mechanical:
- proxy on the finding: it names one line (`path:N`) and a short exact fix after `->` (at most 160 characters): 101 of 340 (30 %; agent 70 of
  212 = 33 %, static 31 of 128 = 24 %);
- measured on what the author's fix round really changed (its sent-at head to the next round's head, the room's own plan and task notes left
  out): 31 readable rounds, 3 changed one file and at most 12 lines, 3 more stayed within 12 lines over several files, 25 were bigger;
  median 172 changed lines (quartiles 31 and 452). The author rebuilds far more than the finding asks: a patch carried with the finding is the
  lever, and a rig-applied patch is for the 30 % the reviewer can write in a few lines.

## Built (branch `finding-fix`)

- Contract: the review tool is `submit_review_v4` (v3, v2 and v1 still read). A finding may carry `patch`, a unified diff against the head
  read (`brief.PATCH_RULE`, stated by the tool's schema and the static prompt; the text form is a ```patch N``` block). `findings.clean_patch`
  keeps only a diff `git apply` can read (a/ b/ prefixes added, prose and fences dropped, no binary, at most 6000 characters); the finding is
  stored with it on `review_findings`; the round history keeps `patch_lines` only. A finding without a patch works as before.
- The author's round (`fixround.review_fix_note`, carried by `review_text`) names "the reviewer's patch Pn below" on the item and appends the
  patches as ```diff blocks to apply with the file editor (3500 characters at most; a longer one is named, not cut).
- The rig applies a small clean patch (`rigcore.review.patchapply`, setting `review.patch_apply` off | shadow | on, default `shadow`;
  `review.patch_max_lines`, default 12): a patch that writes only the task's files (`gate.rounds.outside_task`, the round guard's own rule), at
  most N added plus removed lines, and passes `git apply --check --recount` on the reviewed head in the room's own clean tree (room not working,
  one project). `shadow` records the verdicts (`review_patch_log`, `author_round_saved`) and applies nothing. `on` applies them in one commit
  of `rig-review`, marks the findings `applied`, names the reviewer as the patch's author (`review_patch_by`): the re-check reader may not be
  it (`independence.pick_for_task` excludes it), the room's ending pass runs the gate and the re-review reads only the commit
  (`review.recheck`, which tells it which findings the rig applied). Only the other findings go to the author. At most `SIDE_CAP` (2) such
  rounds a task (`fixbudget` kind `patch`).

## Switch on

Shadow is the default from the install. After 7 days read `rig/review-rounds-report --days 7`: `patch_rounds` / `patch_verdicts` say how many
`changes` rounds carried a patch and how many would have needed no author round (`author_round_saved`). Switch `review.patch_apply` to `on`
on the panel's operator card when at least 10 rounds carried a patch and the `clean` share is a third or more; then repeat this measurement
14 days later (acceptance 4) and compare with the table above.

Superseded 2026-11-02: the rig-wide `review.patch_apply` is gone; each project's `project.review_fixes` (on by default) applies the clean patches of
findings and improvements (`docs/TASKS/done/rig-review-2026-11-02-a-project-applies-the-reviewers-own-fixes-by-default.md`). Acceptance 4 is that
task's measurement on 2026-11-16.
