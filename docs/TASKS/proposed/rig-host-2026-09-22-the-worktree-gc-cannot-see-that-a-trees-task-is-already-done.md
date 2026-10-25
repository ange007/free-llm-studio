---
id: rig-host-2026-09-22-the-worktree-gc-cannot-see-that-a-trees-task-is-already-done
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "`sk-worktree`'s gc decides per tree from three facts, all about the *tree*: what it holds that its
    branch does not (`st_changed`), whether its branch is ahead of anything (`st_ahead`), and whether its
    key is on the live roster. Live `/usr/local/bin/sk-worktree` on 192.168.1.247, `keep_note` at :519 and
    the judgement at :523-559. Nothing in it looks at the task the tree was created for."
  - "Measured 2026-09-22: of the nine trees the gc kept, **two were kept only because their task is
    already closed and the gc could not know it**. `3c5e6555-9fa3-4371-90f6-cf01513fb261` (vicus, 29 MB)
    held `M app/Console/Commands/TariffExpiryCheck.php` + `M docs/TASKS/index.json`; its task
    `vicus-billing-58-tariff-expiry-check-finds-nothing` sits in `docs/TASKS/done/`.
    `3931ac24-1a2c-4468-8226-5afdb6d4e220` (pie-js, 75 MB) held `M docs/TASKS/pie-js-01-node-sass-eol.md`
    + `M package.json`; its task `pie-js-01-node-sass-eol` sits in `docs/TASKS/done/`. 104 MB between
    them, kept and re-reported on every pass."
  - "Worse than merely stale: `3c5e6555`'s held change is a variant that was **considered and explicitly
    rejected** in the closing note of the task that superseded it. `docs/TASKS/done/vicus-billing-61-renewal-warnings-never-fire.md`
    says, of exactly the edit that tree holds: *\"Rewriting it as `whereDate(... '<' ...)` - as one attempt
    did - is behaviourally identical but wraps the column in `DATE()` for no gain.\"* And its `index.json`
    change would *replace* master's `vicus-billing-61` entry with a `vicus-billing-58` one, i.e. applying
    it would delete a live index entry."
  - "`3931ac24`'s held `package.json` is the pre-monorepo single-package file (`\"name\": \"pie-js\"`);
    the shared checkout is now `\"name\": \"@pie-js/root\"` with a `workspaces` array. Its base commit is
    `1046e15` (\"The editor as it stood before the refactor\"). So the tree predates the refactor entirely
    and nothing in it can apply."
  - "Both trees' held changes were, however, not *entirely* worthless: `3931ac24` carried an 11 KB working
    log against a 2.5 KB closing note, with the real node-gyp failure output in it. Committed as pie-js
    `69633d3` before the tree was collected. So the rule must not be \"task done → delete silently\"."
acceptance: "the gc's report names, per kept tree, whether the task its branch/held files belong to is in
  `docs/TASKS/done/`; a tree whose task is done is reported in a separate group from a tree whose task is
  open, and the report says what in it is not already in the shared tree. Proven by re-running the gc
  against two fixtures - one tree on an open task, one on a closed task - and reading the two groups."
generated_by: measurement
priority: P2
estimate_h: 3
triage: "sk-worktree has no `TASKS/done` lookup (2026-10-13)"
---

# The gc asks whether a tree holds changes, never whether the changes still matter

The judgement `sk-worktree`'s gc makes is a good one and it is deliberately conservative: a tree that
holds work is **kept and reported, never silently removed** (`sk-worktree:523`). That conservatism is
right — it is why `bf532be6`, whose `.git` pointer was dangling and which git could not read at all, was
kept rather than collected (`keep_note … "git cannot read this tree"`, :542), and that tree turned out to
hold four files of real, unrecovered work.

But "holds changes" and "holds changes that could still be applied" are different questions, and the gc
can only answer the first. The answer to the second is sitting in the same repository, one directory
away: `docs/TASKS/done/`.

## What it cost, measured

Nine trees survived the last audit. Two of them — 104 MB — were kept for changes belonging to tasks that
had been closed for a fortnight, and one of those changes is a variant the closing note of the superseding
task explicitly calls out as worse than what shipped. The gc had no way to know either thing. A human had
to open both trees, find the task file, read the closing note, and only then delete.

That is the manual step this should remove: not the deletion — the *reading*.

## The shape of the fix

The tree already knows its task. The branch is named `task/<project>-<task-id>-<key>`, and the held files
are frequently the task file itself. So for a kept tree the gc can:

1. Derive the task id from the branch name (or from the held `docs/TASKS/*.md` path when there is no
   branch — `3c5e6555` and `bf532be6` had none).
2. Ask one question of the shared checkout: is `docs/TASKS/done/<id>.md` present?
3. Group the report accordingly: **"kept, task still open"** versus **"kept, but its task is already in
   done/ — read and collect"**.

Deliberately *not* proposed: deleting on that basis. `3931ac24`'s task was done and its tree still held
the only copy of an 11 KB working log worth committing. The rule that pays is "tell me which kept trees
are certainly dead", not "delete the trees you think are dead".

## Two neighbouring things this pass also measured, worth their own tasks if they are not already known

* **Two trees can share one worktree admin directory.** `5ff61f5c` and `93547f2e` both carried
  `.git` = `gitdir: ../../../vicus/.git/worktrees/vicus`. `git worktree list` therefore showed only one of
  them, and `git -C <either> status` answered about whichever work-tree it was pointed at — so the gc sees
  one tree where there are two, and the 544 MB one was invisible to `git worktree list` entirely.
* **A room's `.git` can point into a container path that never existed on this host.**
  `gitdir: /workspace/vicus/.git/worktrees/vicus` — three trees had it (`3c5e6555`, `93547f2e`,
  `bf532be6`). The gc handles this correctly today (keeps, reports "git cannot read this tree"), but
  nothing repairs it, so such a tree is permanently unreadable in place and its contents can only be
  recovered with a throwaway index. A `git worktree repair` at room teardown, or writing the pointer as a
  relative path the way `5ff61f5c` and `ec726fc7` have it, would remove the whole class.
