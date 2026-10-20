---
id: rig-panel-2026-09-27-one-review-item-per-task
project: free-llm
source: owner
severity: important
evidence:
  - "Owner complaint, 2026-09-27: 'In review I see 2 items per task. It is not clear why; the UI
     does not explain it; the items look almost the same (the parenthood is visible), and it is not
     clear what to merge in which order.'"
  - "Measured: pie-js-15 had two independent ATTEMPTS on two different branches - room 902c23b8
     (branch task/...-902c23b8, 2026-09-23, 1 commit, 'чекає на рев'ю') and room 0c6429f5 (branch
     task/...-0c6429f5, 2026-09-24, 2 commits, 'рев'ю просило правки (кіл: 4)', its worktree broken
     with `.git` as a directory - rig-canvas-19's own failure mode). Neither branch was an ancestor
     of the other; both rendered as full separate top-level rows before this task, with the
     parenthood visible (groupByProject()'s `siblings`) but no order between them and no
     recommendation."
  - "Measured: pie-js-18 had a hand-over CHAIN on ONE branch, ea78bf37 -> 61d5eee1 (tag `inheritof`)
     - already one card by `tasks()`'s (project, branch) fold, but rendered with no visible timeline
     saying so."
  - "Owner decision, 2026-09-27 (binding, mid-task): ONE BRANCH PER TASK going forward - a
     re-dispatch, a fix round or a hand-over all continue the task's one branch in a fresh
     worktree; a second branch for the same task must not be minted again. Existing duplicates
     (pie-js-15's pair) are legacy, left alone, shown with the recommendation rule."
  - "Proven live on 109: `/api/tasks` returns 16 top-level cards (was more before the fold), exactly
     one with `attempt_count: 2` (pie-js-15) - 0c6429f5 labelled 'outdated' (broken tree), 902c23b8
     'recommended'; pie-js-18 shows `chain: [ea78bf37, 61d5eee1]` and no `attempt_count`."
  - "Proven by replay inside the oh-telegram container (copies of records, never the real ones):
     sibling_attempts()/supersede_sibling_attempts() mark exactly the sibling of the same task on a
     different branch, skip an already-merged sibling, a different task, and a reviewer room; the
     sibling's card gets outcome.state=='superseded' naming the winner's cid8, its goal record's
     `branch` is popped, `parked` keeps it, `superseded_by` is set."
  - "Proven by replay on a scratch git repo (never a real project): `existing_task_branch()` finds
     a previous attempt's own branch; `continue_task_branch()` switches a freshly-cut worktree onto
     it and deletes the throwaway native branch - never mints a second one - including when the
     previous attempt's own worktree is registered but broken (`.git` a directory): the
     uncommitted file inside it is tarred to /root/salvage-<branch>-<cid8>.tgz before the broken
     worktree registration is removed."
  - "Proven by replay on a scratch git repo: `reset_task_branch()` ('з нуля') tags the branch's old
     head `attempt/<task>/<n>` (next free n) before resetting the branch to base - the old head
     stays reachable through the tag, a second reset never overwrites the first tag."
acceptance: >
  One row per task in the review list (verified: pie-js-15 and pie-js-18 each count once in their
  project group's own total, `groupByProject()`'s per-project header n). A task with independent
  attempts shows a "Спроби" section listing each one (room, date, branch, commits, ±lines, reason,
  tree health, preview) with exactly one marked "рекомендована" by the stated rule (mergeable first;
  then reviewer ok; then healthy tree over broken; then most recent; then more work), shown in a
  tooltip; the rest "альтернатива" or "застаріла". A hand-over/continuation chain collapses into one
  attempt with its own room-chain timeline. Clicking any attempt switches the diff/card panel and the
  merge button to that attempt (proven: clicking pie-js-15's "застаріла" row switches `files-sub` to
  its own branch). Merging warns that the task's other attempts will be marked superseded, and a
  stated but unmerged `depends_on`/`parent` warns "зливати після <task>" without blocking. Going
  forward, a re-dispatch/fix-round/hand-over continues the task's one existing branch instead of
  minting another (proven by replay, not by a live re-dispatch - see "Not done" below for what a live
  proof would still need). Zero console errors introduced (the one console error observed,
  `favicon.ico` 404, is pre-existing and unrelated). All three live files (review-server, bridge.py,
  review.css) show identical md5 between the repo and the host after deploy.
generated_by: agent (Claude Opus 5.5, session rig-panel-2026-09-27)
proposed_on: 2026-09-27
---

# One review item per task

## The rule (owner, 2026-09-27, binding): one branch per task
The branch name is chosen once, at a task's first dispatch (`rig_branch_name()`, unchanged). Every
later room for that same task - a re-dispatch by autodispatch or a person, a fix round, a hand-over -
is started **on that same branch**, in a fresh worktree, the way a hand-over already works. There are
never several branches for one task again.

- **A broken tree is not a broken branch.** If the previous room's worktree is broken (`.git` a
  directory, `rev-parse` failing - rig-canvas-19's own three failure modes), the new room still gets a
  fresh worktree cut from the task's one branch. Its uncommitted files are tar-salvaged to
  `/root/salvage-<branch-slug>-<cid8>.tgz` first - never dropped silently.
- **"Start over" stays on the same branch.** Normally the agent reverts or removes the bad work with
  commits, so history is kept. A full reset is an explicit owner choice ("з нуля"): the old head is
  tagged `attempt/<task-id>/<n>` first (the next free `n`), then the branch is reset to its base.
  Nothing is lost - the tag keeps it reachable.
- **Existing duplicates are legacy.** pie-js-15's 902c23b8/0c6429f5 pair predates this rule and is
  left exactly as it is - not merged, not deleted - shown by the panel as two attempts of one task
  with a recommendation, same as any future legacy pair would be.

Where this landed (`.claude/skills/rig-architecture/SKILL.md`, "Room lifecycle" step 1, one added
bullet) and where the mechanism actually lives is below.

## What changed

### 1. One review item per task (review-server, `tasks()`)
`fold_task_attempts()` runs once per `/api/tasks` build, after cards are otherwise formed. It groups
top-level cards by `(project, task)`; a group of two or more is folded into the recommended card's own
`attempts` list (each a full copy of its own card, annotated `tree_health`/`preview`/`label`), and every
other card in the group is removed from the top-level list outright - so a project group's own count
and the page's own totals need no second accounting for a task that happens to have more than one
attempt.

`pick_recommended_attempt()` is the stated rule as a sort key: mergeable first (`merge_ok`), then the
reviewer's own ok (`reviewed`), then a healthy tree over a broken one (`tree_health() != "broken"`),
then most recently updated, then more work (`ahead`). The panel's own tooltip
(`recommendedWhy`) states the same rule in words, so the two can never quietly drift apart from each
other.

A hand-over or same-branch continuation was already one card (`tasks()`'s `(project, branch)` fold);
what it lacked was saying so. `card["chain"]` is now built from same-branch `kind == "task"` children,
rendered as `cid8 -> cid8 · продовження`.

`unmerged_prereq()` reads a card's own `parent_task`/`depends_on` against `docs/TASKS`'s `done/` -
"" once merged/closed, else the task id - and the card shows "зливати після `<task>`"; the merge
confirmation adds a warning line, never a hard block (`askMergeAfter`).

### 2. The panel (review-server's own embedded JS, `cardHtml()`/`attemptsHtml()`)
A card with `attempt_count > 1` gets a small badge (`N спроби`) and a "Спроби" section: one row per
attempt with a `pill` (рекомендована/альтернатива/застаріла), the room id, date, branch, commits,
±lines, reason, a "дерево зламане" tag when `tree_health == "broken"`, and the preview state. Clicking
a row calls the same `pickTask()` every other row already uses - `taskByCid()` now also searches a
task's own `attempts` array, so an attempt that is no longer a top-level `TASKS` entry still resolves
to a real card (branch, base, verdict, findings - the copy carries every field a top-level card does).
The merge/park confirmation (`decide()`/`act()`) reads `attempt_count`/`merge_after` off whichever
attempt is currently picked and appends the two warnings above.

### 3. The bridge marks siblings superseded on merge (`bridge.py`)
`git_finish_branch()` is the one function every merge path (the panel's button, the review-to-fix
loop, auto-merge) funnels through. At its very end, once any project's result says `злито`/`вже
злито`, `supersede_sibling_attempts()` finds every other still-open goal record naming the same
`(project, task)` on a **different** branch (`sibling_attempts()`, reading `*.goal.json` off disk
directly - not the canvas, so a deleted room's record still counts), and for each: marks its card
`outcome.state == "superseded"` naming the winner's cid8, releases its project claim, stops it if it
is still active, and **keeps its branch** (parked, never deleted) - proven by replay above, never run
against pie-js-15's real pair (the owner said not to touch it).

### 4. Re-dispatch continues the branch (review-server, `dispatch_task()`)
Where the branch used to be created: `dispatch_task()` always minted `rig_branch_name(project, task,
cid)` and renamed the canvas's own fresh native branch to it, every single dispatch, task first-time
or not - the direct cause of pie-js-15's second branch (dispatched again 24h after the first never
merged).

The diff: `existing_task_branch(project, task)` looks for a still-open previous attempt's branch
(the bridge's own `*.goal.json` first, a live but not-yet-adopted canvas conversation's tags second).
When found, `continue_task_branch()` switches the fresh worktree onto it instead - salvaging and
clearing a broken old worktree registration first when one is in the way (`worktree_path_for_branch()`,
`salvage_broken_worktree()`) - and deletes the throwaway native branch. Only when nothing exists yet
does the old rename-to-a-new-name path run, unchanged. `reset_task_branch()` is the owner's explicit
"з нуля" - reachable today through `POST /api/dash/task {action:"dispatch", from_scratch:true}`, see
"Not done" below for what is still missing to make it a button.

## Not done
- **No owner-facing "з нуля" control.** The mechanism (`reset_task_branch()`) is implemented, proven
  by replay, and reachable via the API's own `from_scratch` flag - but review-server's pages carry no
  dispatch button at all today (dispatch is driven by `rig-autodispatch` or a Telegram command, not a
  panel click), so there is nothing existing to add a checkbox to. Building that surface is a
  separate, larger UI task.
- **The re-dispatch/continue-the-branch path was proven by replay only** (a scratch git repo, the
  bridge/panel's own functions, never a real task) - never exercised through a live re-dispatch of a
  real task, per the owner's own instruction that a dry-run/replay is acceptable proof here. The next
  task genuinely re-dispatched after this deploy is the first live case; worth a look when it happens.
- **The merge-order warning (`merge_after`) was implemented but not exercised live** - no task in the
  current fleet has an open `parent`/`depends_on` to click merge on and see the warning fire.
- **pie-js-15's own pair is untouched**, as instructed - neither merged nor deleted; it is legacy from
  before the one-branch rule and stays exactly as measured.

## Proof
- Live parity (`md5sum`, repo vs 109): `devtools-stacks/host-scripts/review-server`,
  `devtools-stacks/oh-telegram/bridge.py`, `devtools-stacks/review-panel/review.css` - all three equal.
- `/api/tasks` on 109: 16 top-level cards, pie-js-15 alone carries `attempt_count: 2`
  (0c6429f5 outdated/broken, 902c23b8 recommended), pie-js-18 carries `chain: [ea78bf37, 61d5eee1]`.
- Bridge replay (`sibling_attempts`/`supersede_sibling_attempts`, five synthetic goal records, inside
  the oh-telegram container, on a scratch `/tmp` tree): 4/4 assertions pass.
- Redispatch replay (`existing_task_branch`/`continue_task_branch`, a scratch git repo on 109): 4/4
  assertions pass, including the broken-tree salvage case.
- Reset replay (`reset_task_branch`, a scratch git repo on 109): 4/4 assertions pass, including the
  second-reset-does-not-overwrite-the-first-tag case.
- Playwright, `http://192.168.1.232:8099/` (redirects to :8100), 1440x900 and 390x844, `grpOpen:`
  cleared before and after, viewport reset to 1440x900 at the end: screenshots in
  `docs/TASKS/evidence/rig-panel-2026-09-27-one-review-item-per-task/` (six PNGs: collapsed landing,
  desktop and mobile, pie-js-15 recommended and outdated-selected, pie-js-18's chain, mobile
  pie-js expanded showing both). Console errors after each interaction: zero (the one error seen on
  first load, `favicon.ico` 404, is pre-existing and unrelated to this change).

## Closed 2026-10-11

Built by 98470403 (archive) ('one review item per task, and re-dispatch continues the task's own branch'), with a04b3378 (archive: «docs: rig-architecture names the owner's one-branch-per-task rule») (one-branch-per-task rule) and later 6af1b816 (archive: «fix: a reviewed room gets its fix round - recommend the attempt with…») / b6b5aa30 (archive: «fix: a task's review state follows the task - heirs keep the budget…») (a task's review state follows the task). The review list groups by project and task (5d9d01e0 (archive: «feat: the review list groups by project/task, says why a card waits…»)) and the task page lists the attempts with one recommended (rigcore/panel/taskpage.py attempt_of, default_room).
