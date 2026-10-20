---
id: rig-bridge-2026-09-28-apply-conflict-patch-still-refuses-on-any-dirt
project: free-llm
source: measurement
severity: moderate
evidence:
  - "rig-bridge-writeup-2026-09-28 fixed `git_finish_branch()`'s own dirty-tree refusal: it no longer
    blocks a merge on the owner's unrelated uncommitted work, only on a real file overlap
    (`owner_merge_overlap`), and builds the merge in a scratch integration worktree instead of the
    owner's own checkout (`devtools-stacks/oh-telegram/bridge.py`)."
  - "`apply_conflict_patch()` (bridge.py, ~line 16220 after that fix) is the sibling path a conflict
    resolver's proposed patch takes to actually land: it still does `git checkout \"$BASE\"` directly
    in the owner's main checkout (`root = CANVAS_PROJECT_ROOT/project`) and refuses outright on ANY
    line of `git status --porcelain` output (`if dirty: return False, \"дерево на %s незакомічене: %s\"`),
    exactly the blanket rule this task just removed from the ordinary merge path."
  - "Not fixed here on purpose: the brief for rig-bridge-writeup-2026-09-28 named `git_finish_branch`,
    `merge_allowed` and `automerge_conditions` explicitly; widening scope to a second, structurally
    different function (its own `git checkout` + `git apply --index` + commit, not a squash/merge) was
    judged a separate change worth its own review, not a drive-by."
acceptance: "apply_conflict_patch() builds its patch application away from the owner's tree the same
  way git_finish_branch() now does (a scratch worktree, or at least `owner_merge_overlap`-style
  overlap checking before touching `root`), proven by a scratch-repo test with the owner's tree dirty
  in an unrelated file."
generated_by: claude (rig-bridge-writeup-2026-09-28 session)
proposed_on: 2026-09-28
---

# apply_conflict_patch() still refuses a merge on any owner dirt, not just a real overlap

`git_finish_branch()`'s own dirty-tree gate was just rebuilt (rig-bridge-writeup-2026-09-28) so that
the owner's unrelated uncommitted work never blocks a ready room's merge again - only a file the
branch and the owner's own edit both touch does, and the merge itself is built in a throwaway
integration worktree, never inside the owner's own checkout.

`apply_conflict_patch()` is the other place a merge actually lands: when a conflict resolver room
proposes a patch and the owner presses "apply" on it (the `cfapply` button / `/api/decide` path
through `card_act`'s conflict-apply branch), this function runs the patch directly against
`CANVAS_PROJECT_ROOT/project` - `git checkout "$BASE"` there, `git apply --index` there, `git commit`
there - and refuses the whole apply if that tree has *any* uncommitted line in `git status
--porcelain`, exactly the blanket rule the ordinary path no longer has.

This is a narrower, less frequently hit path (it only fires once a real conflict already happened and
a resolver already proposed a fix), so it was left alone this round rather than folded into an already
large change. Out of scope for this task, worth its own look: whether it should reuse the same
integration-worktree machinery, or a lighter-weight overlap check specific to a single patch apply.

## Outcome (2026-09-28)

`apply_conflict_patch()` now uses the same integration-worktree machinery, not a lighter-weight
check: it builds the patch application in a temporary, detached worktree
(`CANON_ROOT/.worktrees/_cfapply-<cid8>`), never touching the owner's tree (`root`) to get there,
then advances the target the safe way - `git update-ref` (compare-and-swap) when it is not checked
out in `root`, or `git merge --ff-only` there when it is. Only a file the patch (or the task-file
move that now rides along with it, folded into the same worktree the way `git_finish_branch()`'s own
design item 4 does) actually touches, and the owner has real, uncommitted work in, still refuses -
named (`OWNER_OVERLAP_PREFIX`). Every git call whose output is parsed runs under `LC_ALL=C`. Helpers
are reused, not duplicated: `owner_real_dirt`, `crlf_only_dirt`, `tree_checkout`, `project_on_host`,
`base_branch_cmd`, `_task_file_slug_for`. The caller (`handle_callback`'s `cfapply` branch) no longer
calls `_close_task_file_after_merge` afterwards - doing so would still run directly against `root`,
defeating the fix for the one case (target not checked out in `root`) where `root` stands on a
different branch entirely - so that now-dead function was removed.

Acceptance proven by three new scratch-repo tests (`tests/test_apply_conflict_patch_safe.py`), driving
the real `apply_conflict_patch()` against real, throwaway git repositories: a non-overlapping owner
edit (an unrelated file dirty in `root`) survives byte for byte and the apply lands
(`test_non_overlapping_owner_dirt_survives`); an overlapping edit (the same file the patch touches)
refuses named and touches nothing (`test_overlapping_owner_dirt_refuses_named`); a CR-only dirty tree
(MEGA/Windows CRLF drift on the very file the patch touches) still applies
(`test_cr_only_dirty_tree_still_applies`). Confirmed against the pre-fix code (`git show
ec31538 (archive: «file: apply_conflict_patch() has the same blanket-dirt refusal…»):devtools-stacks/oh-telegram/bridge.py`) that the non-overlap case used to refuse too - the
exact bug this fixes.

`rig/run-tests`: 998 passed on Windows (Git Bash). On Linux (a scratch clone on 109 via `pct exec`,
removed after), 981/981 passed once `tests/test_model_plan_selection.py` is excluded - its 10
failures there pre-exist on unmodified `origin/main` (`ec31538` (archive: «file: apply_conflict_patch() has the same blanket-dirt refusal…»)) on the same host, unrelated to this
change.

Installed live, reverted, then reinstalled once the real cause was found: `rig/.rig-bridge-2026-09-
28-apply-conflict-patch-safe-worktree.py`, the idempotent installer, was first run against
`/opt/stacks/oh-telegram/bridge.py` on 109 (live md5 87d4db66, matching `origin/main` - parity
checked immediately before install), followed by `docker restart oh-telegram` (clean restart, no
errors in `docker logs --since 2m`, live md5 4eb3954a).

That restart coincided with the panel's decision queue no longer draining (a "merge" decision for
room d7f3fbf3, written 14 minutes after the restart, sat unprocessed). Restoring origin/main's own
unmodified bridge.py (md5 87d4db66) and restarting again reproduced the identical stall, proving it
was not caused by this change (`git_finish_branch()`, `take_reviews()`, `events_loop()` were not
touched by it) - so the live bridge was left on the reverted 87d4db66 while
`docs/TASKS/proposed/rig-bridge-2026-09-28-the-decision-queue-stops-draining-after-a-restart.md` was
filed. The operator then found the real cause with `py-spy` (`prune_dead_topics` -> `topic_alive` ->
`tg` -> `_tg_pace`, blocking `MainThread` before `events_loop` ever started) and fixed it in
`508900a` (archive: «fix: the bridge starts its work loop before probing every Telegram…») (origin/main), unrelated to this task. On top of that fix: rebased, parity re-checked (live
md5 12cd73c6, matching origin/main's `508900a`), the same installer re-run (still anchor-correct
against the new base, verified byte-for-byte before touching the live file), `docker restart
oh-telegram` again - live md5 now 2f3c7424, matching this repo's
`devtools-stacks/oh-telegram/bridge.py` byte for byte, and the decision queue confirmed draining
normally afterward (`take_reviews()`'s own periodic activity resumed within ~1s of listen-on-port).
