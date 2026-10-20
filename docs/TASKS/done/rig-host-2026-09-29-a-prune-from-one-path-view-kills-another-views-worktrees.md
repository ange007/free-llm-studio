---
id: rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees
project: free-llm
source: owner
severity: major
depends_on: []
evidence:
- 'Room 5ef39913 (components/pie-js, task pie-js-17-line-and-curve-record-every-drag-sample), still
  running, lost its worktree registration between 16:28:26 and 16:28:43 UTC on 2026-09-29: sk-run''s
  own self-measurement pass logged "worktree /opt/data/cloud/mega/Domains/.worktrees/5ea30d19/pie-js
  does not exist" at 16:28:26 (a DIFFERENT, already-finished pie-js room) and "worktree
  .../5ef39913/pie-js does not exist" at 16:28:43 - both during a serial task-close loop that logged
  "план закритий" (plan closed) for pie-js rooms 5c0b134a (16:27:16) and 5ea30d19 (16:28:10)
  immediately beforehand, then for 5ef39913 itself at 16:28:37. review-server''s own actions.log has
  no matching prune/release-worktree line for any of them - review-server''s four `git worktree
  prune` call sites (a bare, whole-project prune, never scoped to one entry) are
  usr/local/bin/review-server:~2514 (`_task_close_scratch_checkout`''s own `_prune()`, run on every
  task close - the strongest match, timing-wise), ~4670 (a worktree-release fallback), ~5631 (the
  timed-out-create sweep) and ~5742 (`drop_room()`). bridge.py has no matching log line either; its
  own `agent-canvas` container restarted at 2026-09-29T16:28:52Z (`docker inspect --format
  StartedAt`), independently, triggered by canvas-watch.service ("Сторож canvas: перезапуск, коли
  список розмов гальмує" - stalled conversation list, unrelated to the prune) - this explains why
  5ef39913''s OWN `.git` was found, post-incident, replaced by a fresh, empty `git init` (branch
  master, no commits) rather than merely a dangling gitlink: whatever resumed the room after the
  restart, finding its worktree gone, ran `git init` in the orphaned directory rather than repairing
  or refusing.'
- 'The three path views this rig''s tree is read under, confirmed live: 109''s own PROJECTS_ROOT
  (/mnt/mega), the application host''s CANON_ROOT (/opt/data/cloud/mega/Domains - what `git worktree
  add` run there records, and what canonical `git worktree list --porcelain` reports), and the
  canvas container''s own (/workspace, /projects - already aliased to CANON by sk-worktree''s
  `ensure_path_aliases()`, but only those two, not /mnt/mega). A bare `git worktree prune` trusts a
  registration''s recorded spelling in exactly ONE of these; a live worktree recorded under a
  spelling the pruning process cannot resolve is deleted from the admin list even though its
  directory is fully intact under a different view.'
- 'devtools-stacks/host-scripts/rig-worktree-gc:301-304 (pre-fix) and
  devtools-stacks/app-host-scripts/sk-worktree:774 (pre-fix) both called a bare `git worktree prune`
  after their own salvage/sweep passes - unscoped to the one entry each pass itself decided to
  remove. Reproduced directly on 109 (fixture, disposable repo): a healthy, uncommitted worktree
  whose admin `gitdir` names a foreign, unresolvable prefix is deregistered outright by a bare `git
  worktree prune -v` ("Removing worktrees/demo: gitdir file points to non-existent location"), while
  its own directory - and the uncommitted work in it - survives untouched on disk, now
  unrecoverable through git alone.'
- 'kontrl-tariff-34''s worktree 16e641ba (mentioned in the same incident class, measured earlier
  2026-09-29) is now gone from the canvas roster entirely and its directory holds only `.git` and
  `node_modules` - no source - consistent with the same loss, from an earlier pass, for a room this
  task file cannot rescue (no evidence of its real changes survives on disk).'
acceptance: rig-worktree-gc and sk-worktree never call a bare `git worktree prune` again (both now
  remove only registrations confirmed dead under every known path view, proven by
  tests/test_rig_worktree_gc.py::test_worktree_prune_never_deletes_a_live_registration_recorded_in_another_view
  and tests/test_sk_worktree_safe_prune.py::test_safe_prune_never_deletes_a_live_registration_recorded_in_another_view,
  both shown failing against the pre-fix scripts and passing against the fixed ones); review-server's
  four prune call sites (~2514, ~4670, ~5631, ~5742) and bridge.py's own worktree-prune call
  (~9216) are changed by their owner to the same "dead in every view" rule, or to call the same
  scoped-removal approach, and a regression test in review-server's/bridge.py's own suite proves a
  registration alive in one view survives a prune triggered from another.
generated_by: owner
proposed_on: 2026-09-29
---

# A prune from one path view kills another view's worktrees

## What happened, today, to a live room

Room 5ef39913 was still running a real task (`pie-js-17-line-and-curve-record-every-drag-sample`,
components/pie-js) when, between 16:28:26 and 16:28:43 UTC, its `git worktree` registration
disappeared from the canonical `components/pie-js` repository - not because the room's directory was
gone (it was not: `sk-run`'s own self-measurement kept finding it, and the room itself kept writing
to it for another 28 minutes), but because *some other room's* task-close, in the same minute,
happened to prune the *whole project's* worktree list, and 5ef39913's own admin entry was recorded
under a path spelling that pruning process could not resolve.

The room's own agent, resumed after `agent-canvas`'s own restart at 16:28:52Z (a coincidence in
timing, not the cause - `canvas-watch.service` restarts on a stalled conversation list, and its own
log line says so), found its worktree gone and did the only thing it could: ran `git init` in the
now-orphaned directory it was still sitting in. That is why the directory's `.git` was found, hours
later, as a fresh, empty, single-branch repository holding no history at all - not a dangling
gitlink, which is what a bare `prune` alone would have left behind.

This was rescued by hand (see the session record / commit this task file ships with): the room's real
work - removing the `continuous` gate so line and curve tools, not only freehand and erase, record
every drag sample - was recovered by diffing the orphaned directory's disk content against the
branch's last real commit (`e64b0c6`), and a fresh, correctly-registered worktree was rebuilt at the
same path with that diff re-applied. The room resumed and landed its own commit (`6402321`) on top of
the rescue within the hour - proof the repair was complete, not just cosmetic. Not every room is this
lucky: kontrl-tariff-34's worktree 16e641ba, lost earlier the same day by the same class of bug, no
longer exists in any form that can be diffed - its directory holds `.git` and `node_modules` only.

## The actual mechanism

`git worktree prune` decides a registration is dead by checking whether its own recorded absolute
path resolves as a directory, using whichever filesystem view the process calling it happens to run
under. This rig's tree is read under (at least) three: `/mnt/mega` (109's own mount), `/opt/data/
cloud/mega/Domains` (the application host's, and what `git worktree add` run there records), and
`/workspace`/`/projects` (the canvas container's). A registration written by one view and read by
`prune` from another looks exactly like a registration whose tree really is gone - `prune` cannot
tell the difference, and it does not check anything else. The three affected scripts' own comments
already documented three earlier incidents in this same shape (rig-host-2026-09-14, rig-canvas-
2026-09-23, rig-bridge-2026-09-28); this is the fourth, and the first one measured to have actually
cost a live room its work while it was still running.

## What changed here (rig-worktree-gc, sk-worktree - my own files)

Both scripts' own bare `git worktree prune` call is replaced with a scoped removal: read every
registration `git worktree list --porcelain` reports, and remove - one at a time, by its own recorded
spelling, via `git worktree remove --force` (proven live to clear an admin entry cleanly even when
the directory named is entirely missing, with no special case needed) - only the entries whose
recorded path resolves under *none* of a configured list of known path-view roots
(`RIG_WORKTREE_GC_VIEW_ROOTS` / `SK_PRUNE_VIEW_ROOTS`, defaulting to all four spellings measured
live). A locked entry, or the project's own primary checkout, is never a candidate either way.

No shared Python/Bash module was introduced for this: `infra_fault.py` (the existing shared-module
precedent) is not currently installed on 109 at all (`import infra_fault` fails there today, silently
- see docs/TASKS/proposed/rig-host-2026-09-29-the-shared-python-modules-install-to-three-different-places.md),
and depending on the same not-yet-fixed install path for a new safety-critical check would have made
this fix only as reliable as that gap. Each script carries its own self-contained copy of the same
logic instead; a shared helper can follow once that install path is fixed, without weakening this fix
in the meantime.

Tests: `tests/test_rig_worktree_gc.py` gained
`test_worktree_prune_never_deletes_a_live_registration_recorded_in_another_view` and
`test_worktree_prune_still_clears_a_registration_dead_in_every_view`; `tests/test_sk_worktree_safe_prune.py`
is new (`sk-worktree` had no test coverage at all before this). All shown failing against the pre-fix
scripts (the first two errored "command not found" for the not-yet-existing safety function; the
underlying mechanism was independently reproduced on a disposable fixture repo - a bare `git worktree
prune -v` removes a live, uncommitted worktree registered under an unresolvable foreign path) and
passing against the fixed ones. `rig/run-tests`-equivalent run on 109 (Linux): the two files' own 20
tests green; the full `tests/` suite shows 43 failed / 225 errored elsewhere, all pre-existing
`ModuleNotFoundError`-shaped environment gaps in this scratch venv (missing `playwright` etc.),
none touching rig-worktree-gc or sk-worktree.

Deployed live: `/usr/local/bin/rig-worktree-gc` (109) and `/usr/local/bin/sk-worktree` (105), each
backed up first (`*.bak-a-prune-from-one-path-view-kills-another-views-worktrees`), md5-verified equal
to the repo copy after install, and dry-run-proven against real production data (`rig-worktree-gc`:
49 directories scanned, 5ef39913 correctly read as "skip - room is running"; `sk-worktree gc
--dry-run`: completes cleanly, "no tree needed keeping").

## Out of scope here (named for the owner of those files)

- **review-server**'s four `git worktree prune` call sites (`_task_close_scratch_checkout`'s
  `_prune()` at ~2514 - the one whose timing matches this incident - plus ~4670, ~5631, ~5742) and
  **bridge.py**'s own worktree-prune call (~9216, run via the canvas) are not touched here -
  ownership of both files belongs to the refactor agent per this rig's own file-ownership rule. They
  need the same "dead in every view" treatment, or to call into whatever scoped-removal helper this
  fix's approach turns into once shared.
- The `sk-worktree gc` step that drops a project's own test databases, and the un-fixed prune/db-drop
  calls this task touched only incidentally, run for real even under `--dry-run`/`SK_GC_DRY_RUN`
  (confirmed live: `sk-worktree gc --dry-run` on 105 actually dropped `vicus_test_decbf9ea` and
  `vicus_test_479478ed` - harmless here, both already gone in the real run earlier the same day, but
  a real action under a flag named `--dry-run` is its own bug). Not fixed here - out of scope for a
  worktree-registration safety fix; worth its own task file.
- kontrl-tariff-34's worktree 16e641ba is not recoverable by this task - its directory holds no
  source to diff against its branch. Left as-is; nothing here should touch it further.

## Status 2026-09-29 (review-server's own part, not yet closed)

review-server's four call sites are fixed, same rule as rig-worktree-gc/sk-worktree above: no bare
`git worktree prune` anywhere in the file any more (checked: every remaining `worktree.*prune` match
is now a comment). No shared rigcore helper for this existed on origin/main at the time this ran
(`devtools-stacks/rig-core/rigcore/` carries no worktree-prune-safety module) - each site keeps a
self-contained fix, same reasoning the rig-worktree-gc/sk-worktree fix above gives for not depending
on the not-yet-installed `infra_fault.py` shared-module path.

Three of the four sites already called a scoped `git worktree remove --force <that one path>` right
before their own bare prune - the bare prune was pure collateral risk and is simply deleted:
- `move_task_file_committed()`'s own `_prune()` (task-close path, now ~2619) - the site whose timing
  matches the 5ef39913/5ea30d19 incident.
- `sweep_initializing_worktrees()` (now ~5758): the per-entry `worktree remove --force` inside the
  loop already handles each leaked entry; the bare prune that used to run once after the loop is gone.
- `drop_unguarded_room()`'s own remote shell script (now ~5873): `worktree remove --force <workdir>`
  stays, `; git -C <repo> worktree prune` is cut from the script text.

The fourth, `_release_worktree()` (now ~4729), genuinely needed the prune to clear a registration
after `rm -rf`ing a directory too corrupted for `worktree remove` to read on the first pass - replaced
with a second, scoped `worktree remove --force <path>` (same call, naming only that one path) rather
than dropped outright, since this one has no earlier scoped call already covering it.

Tests first, failing against the pre-fix code for the right reason in each case (a live registration
recorded under a foreign/other-view spelling disappeared from `git worktree list --porcelain`
entirely), passing after:
`tests/test_review_server_worktree_prune_safety.py` (new, 4 tests) -
`test_task_close_prune_never_deletes_a_live_registration_in_another_view`,
`test_release_worktree_removes_only_its_own_registration`,
`test_sweep_initializing_worktrees_never_bare_prunes`,
`test_drop_unguarded_room_script_never_bare_prunes` (this last one captures the remote script text
rather than driving a real canvas, and asserts the string `worktree prune` is gone from it while
`worktree remove --force` is still there).

`rig/run-tests` tiers 1-3 on Linux (109, a real git clone): see this session's own commit for the
exact before/after counts.

**Not yet closed**: bridge.py's own worktree-prune call belongs to the parallel bridge-track agent
(this session's ownership rule: bridge.py, goal-watch.py and the rest of `devtools-stacks/rig-core/*`
are explicitly not mine to touch). Checked origin/main before starting: `rigcore/merge/finish.py` and
`rigcore/merge/conflicts.py` (bridge.py's own worktree-cleanup code, moved there by steps 05/06) both
still carry a bare `git -C %s worktree prune` (finish.py:486,809; conflicts.py:438,549) - no shared
rigcore helper for this landed yet either. This file stays in `proposed/`, not `done/`, until that
side is fixed too and both halves are proven together, per this task's own acceptance.

## Closed 2026-09-30 (bridge-track half)

The bridge-track side, named above as not yet closed: bridge.py's own two call sites
(`release_task_worktree`, `drop_empty_branch`) plus two more the review-server agent's own search did
not cover, because steps 05/06 of the rig-core split had already moved that code out of bridge.py
before this session started - `rigcore.merge.finish`'s `git_finish_branch` (its own
`_prune_merge_worktree()` closure, and a second `cleanup.append("git -C %s worktree prune" % canon)`
in the same function) and `rigcore.merge.conflicts`'s `apply_conflict_patch` (its own
`_prune_merge_worktree()`) and `_cleanup_merged_branch` (its own `cleanup.append(...)`). Six call
sites in total, all fixed the same way.

Unlike review-server's own fix (deleted three of four bare prunes outright, since a scoped
`worktree remove --force <path>` right before already covered them), bridge.py's four surviving
sites all run through the canvas's own `execute_bash_command` - there is no local process to run
Python safety logic in, only a shell command string - so the fix is a new shared implementation,
`rigcore.git.safe_prune_command(repo, view_roots=None)` (new module, `devtools-stacks/rig-core/
rigcore/git.py`, the design's own pre-declared L4 `git` layer, empty until now): the same rule
49441df (archive: «fix: never a bare git worktree prune in rig-worktree-gc/sk-worktree») already proved for rig-worktree-gc (Python)/sk-worktree (shell), reimplemented as a
self-contained POSIX shell script text, splicable into the `;`-joined command strings these call
sites already build. Default view roots (`VIEW_ROOTS_DEFAULT`): `/workspace /projects
/opt/data/cloud/mega/Domains /mnt/mega` - the same four sk-worktree's own `PRUNE_VIEW_ROOTS` and
rig-worktree-gc's own `VIEW_ROOTS` default to, overridable by `RIG_BRIDGE_PRUNE_VIEW_ROOTS` (the same
override point those two give). All six call sites now read `_git.safe_prune_command(repo)` /
`_rigcore_git.safe_prune_command(repo)` in place of a bare `"git -C %s worktree prune" % repo`.

Tests, failing against the pre-fix code for the right reason, passing after:
- `tests/test_rigcore_git_safe_prune.py` (6 tests) - the shared implementation itself, against real,
  throwaway git repositories: a registration alive in another view survives
  (`test_safe_prune_never_deletes_a_live_registration_recorded_in_another_view`), the same fixture
  proven to lose that registration under the OLD bare prune
  (`test_a_bare_worktree_prune_would_have_dropped_this_same_registration`), one dead in every view is
  still cleared, a locked one is never touched, and the view-roots default/override.
- `tests/test_release_task_worktree_safe_prune.py` (1 test) - `release_task_worktree` end to end
  (real `bash`, the `oh_post` seam wired to run it for real, same technique
  `test_git_finish_branch_safe_merge.py` uses): a different, unrelated room's worktree survives while
  the predecessor's own is released. Shown against the pre-fix `bridge.py` (via
  `conftest.load_bridge_from_source()` + `git_show("HEAD:...")`) to actually lose the unrelated
  room's registration - the exact incident shape - before the fix, and to keep it after.
- `tests/test_merge_cleanup_prune_safe.py` (1 test) - `rigcore.merge.conflicts._cleanup_merged_branch`
  end to end, same shape: a different room's worktree in the same project survives its cleanup.
  `git_finish_branch`/`apply_conflict_patch` share the identical `_prune_merge_worktree()` shape and
  the identical `_git.safe_prune_command()` call, proven directly by the shared-implementation tests
  above; not re-driven end to end a third and fourth time.
- `tests/test_rigcore_layers.py` (existing suite, re-run): `git` is already in `rigcore.LAYERS` at L4
  from step 00 (pre-declared, unused until now) - imports point only downward from `merge` (L7), the
  `_legacy` ratchet did not grow, no module crossed a size limit.

Proof: `rig/rigcore-move-check` does not apply (no function moved - this is a `fix:`, not a
`refactor:`). Windows (this session's own machine): 36/40 targeted tests green; the 4 failures are a
pre-existing, environment-specific git/filesystem quirk on this one Windows machine unrelated to this
change (`git worktree remove --force` on a hand-written, never-real POSIX admin path answers "is not
a working tree" instead of clearing the entry the way it does on Linux; 2 of the 4 failures are in
`test_sk_worktree_safe_prune.py`/`test_rig_worktree_gc.py`, files this task never touched, confirming
the quirk pre-dates this change). Linux (109, real git, packaged and shipped over `ssh root@<hyper
visor> "pct exec 109 -- ..."` per this session's own access route): all 16 targeted tests green,
including the one Windows could not prove
(`test_safe_prune_still_clears_a_registration_dead_in_every_view`), plus the full existing merge-path
suite (24 passed, 2 skipped: `test_git_finish_branch_safe_merge.py`,
`test_apply_conflict_patch_safe.py`, `test_a_failed_fast_forward_leaves_half_a_merge.py`,
`test_generated_file_merge_auto_resolves.py`) unaffected by the new import. bridge.py: 16,119 ->
16,126 lines (net +7: one import line, two call-site rewrites, one local-variable extraction, six
comment lines). Live install and its own proof are in this session's own commit message.

Both halves (review-server above, bridge-track here) are now fixed and proven - acceptance met.
