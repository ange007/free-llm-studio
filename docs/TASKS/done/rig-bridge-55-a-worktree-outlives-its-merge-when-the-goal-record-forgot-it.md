---
id: rig-bridge-55-a-worktree-outlives-its-merge-when-the-goal-record-forgot-it
project: free-llm
source: measurement
severity: major
evidence:
  - "Found by an independent review agent auditing bridge.py, verified live against the real
    `pie-js-15-a-placed-object-is-a-dead-end` room."
  - "git_finish_branch() (bridge.py) only releases a room's worktree when `recall_goal(cid).get(
    'worktree')` is set - and that field is written in exactly one place, inside `if rebased:` on the
    native-tree creation path. drop_empty_branch() has no such dependency and always finds the tree
    correctly, because it derives the path from the conversation id directly (`WORKTREE_ROOT/<cid>`),
    which is always right."
  - "Live: room 14d01450's worktree is registered and holds its branch - `git worktree list` in
    components/pie-js shows `.worktrees/14d01450-.../pie-js  bef9d95 [task/components-pie-js-pie-js-15-
    ...-14d01450]` - but its goal record (run-snapshots/14d01450....goal.json) has no `worktree` key.
    Pressing merge for this room would merge the branch, then run only `git branch -D <branch>`, which
    git refuses while that branch is checked out in the still-registered worktree - the exact symptom an
    earlier fix (fc85911 (archive: «rig-bridge-45: the bridge releases a tree by the name git wrote down»)) was written to close, closed for one of the two ways the tree is found and not
    the other."
acceptance: "merging a room whose goal record never got a `worktree` key still releases its worktree
  cleanly - proven by merging pie-js-15 (or a room in the same state) and confirming git worktree list no
  longer shows it and the branch deletes without a 'used by worktree' refusal."
generated_by: measurement
---

# The release path trusts a field only one of its two writers sets

`git_finish_branch()`'s worktree release is gated on `recall_goal(cid).get("worktree")`, a field that
`drop_empty_branch()` proves is not actually needed to find the tree - it derives the same path from the
conversation id alone, which is always correct because that is how the tree is named. Whatever reason
`git_finish_branch()` has for preferring the goal-record field, it needs the same fallback
`drop_empty_branch()` already has, or a room whose record never carried `worktree` (this rig's own
current `pie-js-15`, live, right now) merges cleanly and then fails to release its tree - `git branch -D`
refused while a worktree still checks it out - reproducing the exact "merged work stays looking unfinished
because its branch would not delete" symptom `fc85911` (archive: «rig-bridge-45: the bridge releases a tree by the name git wrote down») set out to close.

## What to check before fixing

Read `git_finish_branch()` and `drop_empty_branch()` side by side - the second already has the right
derivation (`WORKTREE_ROOT/<cid>`) this task needs the first to fall back to when the goal record is
silent. Use `pie-js-15` as the live reproduction: its worktree is registered right now and its goal record
lacks the field, so this does not need a synthetic setup.

## Closed, 2026-09-13

Confirmed exactly as reported, read-only, before touching anything:

* `git worktree list` in `/opt/data/cloud/mega/Domains/components/pie-js` (VM 105, app host) shows the
  registration: `.worktrees/14d01450-fade-4d18-b7ff-2db9c0517c15/pie-js  bef9d95
  [task/components-pie-js-pie-js-15-a-placed-object-is-14d01450]`.
- `/opt/stacks/oh-telegram/data/run-snapshots/14d01450-fade-4d18-b7ff-2db9c0517c15.goal.json` on LXC
  109 has `branch`, `merged_head`... no, has `branch`, `merge_ok: false` (a live pending review, four
  rounds, not approved) and **no `worktree` key anywhere** - confirmed by reading the raw file, not by
  inference.
* `grep -n '"worktree"\] ='` across `bridge.py` turns up exactly one write site: inside `if rebased:` on
  the native-tree creation path in `start_conversation()`. Everywhere else in the file only reads the
  field.
* The second finding (handover) also checked out: `maybe_auto_handover()`'s parent-release loop set
  `parent_home = task_home(cid, row)` once, outside `for project in projects:`, and `task_home()`
  resolves to *one* project's own checkout (`tree_checkout(root, projects[0])`) - reused unchanged for
  every project in the loop. Not reproducible live (no multi-project room exists in current records),
  but the code shape matches the report exactly.

### Fix

`rig/.worktree-release-when-goal-record-forgot-it.py` (idempotent, `ast.parse`-checked, `.bak-<slug>`
backup, mode-preserving) - two edits in `bridge.py`:

* `git_finish_branch()`: `home = (recall_goal(cid) or {}).get("worktree")` becomes
  `... or ("%s/%s" % (WORKTREE_ROOT, cid))` - the exact derivation `drop_empty_branch()` already
  trusted unconditionally, used here only when the goal record is silent; the recorded field, where
  present, still wins.
* `maybe_auto_handover()`: `parent_home = task_home(cid, row)` (a single project's checkout) becomes a
  tree ROOT (`row.get("worktree")` or the same `WORKTREE_ROOT/<cid>` fallback), with `tree_checkout()`
  now called per project inside the loop - the same shape the merge cleanup and `drop_empty_branch()`
  already use. A single-project room takes the identical path as before.

### Verified live

Deployed to LXC 109: patched `/opt/stacks/oh-telegram/bridge.py` in place (mirror and live now both
md5 `7285f9f5...`), `python3 -m py_compile` clean, `docker compose restart oh-telegram` - container
came back up, `docker exec oh-telegram python3 -c "import bridge"` succeeded, no new errors in the
log beyond pre-existing `datetime.utcnow()` deprecation warnings.

`pie-js-15` itself was **not** used for the destructive half of the test - it has a live pending
review with real findings. Instead, reproduced the exact failure and the exact fix on a disposable
worktree on the app host (VM 105), same repository shape (`vicus`), never touching any real room:

1. `git branch task/rig-bridge-55-probe master && git worktree add
   .worktrees/probe55-fake0001/vicus task/rig-bridge-55-probe` - a registered worktree with nothing in
   the goal-record machinery pointing at it, i.e. exactly the "goal record forgot it" shape.
2. **Old behavior, reproduced**: `git branch -D task/rig-bridge-55-probe` (what used to run when `home`
   was empty and the whole cleanup block was skipped) ->
   `error: cannot delete branch 'task/rig-bridge-55-probe' used by worktree at
   '.../.worktrees/probe55-fake0001/vicus'` - the exact symptom this task describes.
3. Confirmed the running container derives the same paths the fix relies on:
   `docker exec oh-telegram python3 -c "import bridge; ..."` against `cid='probe55-fake0001'`,
   `project='vicus'` reproduced `canon=/opt/data/cloud/mega/Domains/vicus` and
   `checkout=/opt/data/cloud/mega/Domains/.worktrees/probe55-fake0001/vicus` - the same values
   `git_finish_branch()` now builds via `worktree_on_host()`/`tree_checkout()` when `home` comes from
   the new fallback.
4. **Fixed behavior**: ran the derived cleanup for real - `git worktree remove --force
   .../probe55-fake0001/vicus`, `git worktree prune`, then `git branch -D task/rig-bridge-55-probe` ->
   `Deleted branch task/rig-bridge-55-probe (was 770f9a0).` `git worktree list` afterwards shows only
   `vicus` on `master`; `.worktrees/` holds no `probe55-fake0001` residue; `vicus/.git/worktrees/` is
   gone entirely (pruned).

`pie-js-15`'s worktree, branch and goal record are unchanged (re-checked after the probe:
`git worktree list` still lists it, goal-record md5 unchanged from before this task started).
