# Runbook: cut a project over to the task store, and take it back

Design `docs/research/2026-10-23-rig-bookkeeping-off-project-branches-design.md` (steps 5-9). Code on the branch
`task/studio-taskstore-pilot-20261129`; measured on CT 109 on 2026-11-29/30. Nothing of this is installed anywhere yet and no live
project reads the store: `rig-taskstore cutover` refuses a project whose store is behind its branch, and the only way in is this runbook.

What a cut-over is: the project stops tracking `docs/TASKS` on its base branch and reads the same blobs from `refs/rig/tasks` of
its own repository. One commit on the base, one line in the rig's own conf, and no file's text changes - what a reader asked the base
a minute ago it now asks the store.

| Step | Door | What it writes |
|---|---|---|
| the pause | `rig/rig-layout quiesce --apply` | the rig-wide hold; every live room paused, resumable |
| the store | `rig-taskstore replay <project> [--incremental]` | the store ref |
| the dry run | `rig-taskstore shadow <project>` | nothing in the project (a scratch store) |
| the cut-over | `rig-taskstore cutover <project>` | ONE base commit + `/etc/rig.conf` (`rigconf.set_values`, the one door) |
| the check | `rig-taskstore status <project>`, `rig-taskstore sync <project>` | the copy on disk |
| the dispatcher | the panel's dry pass (`dispatch.mode` = `dry`) | nothing |
| back | `rig-taskstore rollback <project>` | ONE base commit + `/etc/rig.conf` |

`dispatch.mode` is `off | dry | on` (default `dry`): `dry` runs the pass and starts nothing, which is the only mode whose
`verdicts` map can be compared with the one from before the window. `off` runs no pass at all.

## Before (any day, the rig live)

1. `rig-taskstore shadow <project>`: 0 mismatches. A shadow that mismatches is a `replay` bug, not a cut-over problem - stop here.
2. `rig-taskstore replay <project>` (the last one, `--incremental` when the store exists). Then `rig-taskstore cutover`'s own
   refusal list is empty: it refuses a store that is behind the branch (a cut-over built on one would lose the branch's newest task
   writes), a canonical tree with uncommitted tracked changes, a tree that does not stand on its base branch, and a project that
   already reads the store. Every refusal answers **2** and writes nothing.
3. Write down `dispatch.mode`, the base branch and `git rev-parse HEAD` of the canonical tree, and the project's `docs/TASKS`
   blob ids (`git ls-tree -r HEAD docs/TASKS`): the rollback's commit is judged against them. Then, with the rig still live and
   `dispatch.mode` set to `dry`, take ONE dispatcher pass's `verdicts` map: the comparison after the window is against it.
   **Bind the map to the temperature it was taken at, or it is not a comparison** (measured 2026-11-30 on the pilot project):
   a dry pass reads the dispatcher's `check_base` cache, which is keyed `(project, base head, command, class)` and holds whatever
   was measured under whatever head stood when. A record warm under one head and a cold key under another are not the same
   measurement - that asymmetry moved exactly one of the pilot's 26 verdicts in the first window (its `npm run lint` had measured
   red under the old head, the cause an exit 127 - the call could not run - while the cutover commit's new key had no record).
   So each map is taken as an ISOLATED snapshot: an in-memory empty `check_base`, `run=False` (no ServerKit run) or `run=True`
   with the one base check asked once per head, no write into the dispatcher's state, the base head written down next to the
   map, and both maps at the same temperature (both cold, or both fresh). Exact equality on the normalized entries is kept.
   The method and the one moved pair, reproduced offline: `tests/test_cut_over_verdicts_taken_symmetrically_2026_11_30.py`.
4. A fresh `rig-backup`. The cut-over is one commit and reversible; the snapshot is for the case where the operator is wrong.

## The window

5. Panel: `dispatch.mode` = `dry`. Wait for no live room. Rooms that merge during a cut-over are the one real hazard: a merge reads
   the task file at `place_rev`, which flips under it the moment the conf is written.
6. `rig/rig-layout quiesce --apply` (ONE rig-wide hold, `/var/lib/rig/quiesce-hold.json` - no room of any kind starts or resumes,
   the owner's own run included - and every live room paused, resumable; both journaled with their undo), and again if it still
   reports a live room.
7. `rig-taskstore cutover <project>` (CT 109, as root, in the canonical tree or by name - it resolves the name under the projects
   root). In order, with nothing in between: the base commit (`tasks leave the branch`, authored `rig`: the rig commits, never the
   room), then `/etc/rig.conf`, then `sync`. The commit takes `docs/TASKS` and any tracked `docs/plans/PLAN-<task>*` out of the
   index with `git rm --cached` - the files STAY on disk as the store's copy - and writes `/docs/TASKS/` into the project's
   `.gitignore` (plus `docs/plans/PLAN-*` when the branch tracked a plan; the design said one line, and a plan that stays on disk
   after `rm --cached` would otherwise make the tree dirty on every `git status`).
8. `rig-taskstore status <project>` (the tip, the file count, the copy tip) and `rig-taskstore sync <project>` (expect no
   `restored`: a restored file is a room that wrote the copy while the pause was up, and `sync` puts its text aside under
   `docs/TASKS/outside/` and takes the store's bytes back).
9. The dispatcher's dry pass, then compare its `verdicts` map with the one from before the window. Equal: release.
   `rig/rig-layout unquiesce` and the panel's `dispatch.mode` back.
   The comparison is against a map of the SAME temperature, and the base head of the post-window map is now the cutover's own
   commit (`tasks leave the branch`, step 7): write it down next to the map. The two maps may differ over tasks whose only
   changed fact is the base head the cutover's index-only commit moved - that difference is the measurement temperature, not
   the tree, and the fix is a like-for-like re-measurement, never a relaxation of the exact equality (see step 3).
10. The owner's PC: `git fetch` brings the commit; `docs/TASKS` is now ignored there, so `git status` stays clean without
    `git rm -r -q --cached docs/TASKS`. Push nothing by hand.

## What a room sees after a cut-over

* The canonical copy under `docs/TASKS/` is READ-ONLY for every room: the three canvas guards
  (`deny-canonical-tree-writes`, `deny-main-tree-writes`, `deny-shared-checkout-writes`), the hook dispatcher's
  fail-closed rule (`refuse_main_tree_unjudged`) and `shared-checkout-write-watch` all read the project's own `.gitignore`
  line, so the one cross-project write those guards used to leave open (another project's `docs/TASKS/`) is now judged like
  any other main-tree write. Reads still pass.
* A room's own tree is seeded from the store at branch time (`git.seed_task_tree_script`): every store path the branch does not
  track is written from `refs/rig/tasks` through `git archive`, the index and HEAD untouched, and only the room's own task file,
  its plan and the map's notes are committed on the branch. The canonical `PROJECT-MAP.md` is copied, never committed.
* Writes go through the doors: the panel's form editor (`taskedit`), the panel's add-task door (`taskwrite`), the merge
  (`merge/finish`, `merge/conflicts`) and `taskclose` all commit to the store (`taskstore.commit_copy`), and the base never moves.
  A task the owner files is therefore ONE store commit of the new `proposed/<id>.md` plus the copy `sync` lays down. Measured on
  CT 109 on 2026-11-30 before the door was put on that path: it took the branch path, and `git add` refused the now-ignored
  `docs/TASKS` (HTTP 500) - or, had the ignore line not been there, it would have committed the bookkeeping back into the branch
  the project had just left. `dry_run` writes nothing and wakes no dispatcher pass.

## Rollback

`rig-taskstore rollback <project>`: the project's own door is what comes off. A project the cutover listed loses its
`RIG_TASKS_STORE_PROJECTS` name and is named in `RIG_TASKS_HISTORY_PROJECTS` (the history keeps being read from the store, and a later
`replay --incremental` resumes from the base), while a project that STARTED on the store (its own tracked `.freellm/taskstore`, first line the
word `store` - what a new project from the panel starts with, read from the base's committed tree) simply loses that file: it was never in the
rig's list. Either way the store's own
copy is written back onto the branch, `/docs/TASKS/` comes out of `.gitignore`, the marker's own `git rm` rides in the SAME commit, and ONE base
commit re-adds `docs/TASKS` from the store tip (`tasks back on the branch`) - no minute in which the tasks are back on the branch and the store
is still read, and no working-copy edit that could undo the reversal without a commit. The store ref is never removed, so nothing is lost and
nothing reads the base's history.

A refusal before anything is written answers **2**; one after the branch commit is in (the conf door failed) answers **1**,
because there is now a commit in the base that the operator must know about.

Exit codes, both doors: **0** it did what was asked, **1** it answered with data or half did it, **2** it declines to act on this
project and nothing was written.