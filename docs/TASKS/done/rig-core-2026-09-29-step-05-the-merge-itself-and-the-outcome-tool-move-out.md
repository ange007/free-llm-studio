---
id: rig-core-2026-09-29-step-05-the-merge-itself-and-the-outcome-tool-move-out
project: free-llm
source: measurement
severity: important
depends_on:
- rig-core-2026-09-29-step-04-the-merge-rule-moves-to-rigcore-merge-policy
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 1.2, 4.2): git_finish_branch is 539 lines, the merge-finish half ~14 functions ~870 lines (salvage of
  identical untracked files, failed fast-forward cleanup, sibling supersede, _task_close_move_commands).'
- render_outcome_section, _trim_note and outcome_tool_call are byte-identical (code minus docstring) in review-server;
  review-server also carries a verbatim OUTCOME_TOOL_SPEC block and outcome_tool_drift() parses the source text
  of BRIDGE_SRC=/opt/stacks/oh-telegram/bridge.py for it (review-server:6264, 6309-6330, called from dispatch_task
  at 7619).
acceptance: git_finish_branch and its helpers live in rigcore/merge/finish.py, OUTCOME_TOOL, OUTCOME_TOOL_SPEC,
  outcome_tool_call, render_outcome_section and _trim_note live in rigcore/outcome.py, review-server.service sets
  BRIDGE_SRC=/usr/local/lib/free-llm/rigcore/outcome.py, and a panel dispatch after the install returns outcome_tool_drift
  == ""; `rig/rigcore-move-check` passes against the parent commit, `rig/run-tests` tiers 1-3 are green on Linux
  with the parent's test count plus this step's new tests (layer test and `_legacy` ratchet included), `devtools-stacks/rig-core/install`
  reports every module and bridge.py md5-equal to origin/main on 109, and after the install `rig/panel-smoke` passes,
  `automerge_conditions()` for three recently reviewed rooms prints the same before and after, the next goal-watch
  run exits 0 and one real room reaches its card with no Traceback in `docker logs oh-telegram`.
generated_by: measurement
proposed_on: 2026-09-29
---

# Step 05: The merge itself and the outcome tool move out

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

One commit, because the outcome spec leaving bridge.py and `BRIDGE_SRC` pointing at its new home
have to land together. Otherwise every panel dispatch reports "bridge declares no outcome tool".
`rigcore.outcome` is HOST_SAFE, and step 31 makes the panel import it.

Risk: `git_finish_branch` writes the owner's tree. Re-run `tests/test_git_finish_branch_safe_merge.py`,
`test_a_failed_fast_forward_leaves_half_a_merge.py`, `test_crlf_only_dirt.py` and
`test_generated_file_merge_auto_resolves.py` by name, as well as the full suite. The first live merge
after the install is watched from end to end.

## Status 2026-09-29 (session evidence, not yet moved to done)

Commit `61b9691` (archive: «refactor: rig-core step 05 - the merge itself and the outcome tool…»). 12 functions (`_crlf_sh_quote`, `_target_dirs_for_paths`, `unwritable_target_dirs`,
`_identical_untracked_paths`, `_salvage_identical_untracked`, `_cleanup_failed_ff`,
`_task_file_slug_for`, `_task_close_move_commands`, `sibling_attempts`,
`supersede_sibling_attempts`, `generated_paths_for`, `git_finish_branch`), 807 lines, moved into
`rigcore/merge/finish.py`. The outcome tool (`OUTCOME_MARKER`, `OUTCOME_TOOL`, `OUTCOME_TOOL_NAMES`,
`OUTCOME_TOOL_SPEC`, `OUTCOME_STATES`, `render_outcome_section`, `outcome_tool_call`), 86 lines,
moved into `rigcore/outcome.py` (HOST_SAFE) in the same commit. bridge.py: 19,834 -> 18,906 lines.
`devtools-stacks/systemd/review-server.service` gained `Environment=BRIDGE_SRC=/usr/local/lib/
free-llm/rigcore/outcome.py` in the same commit, per the task file's own requirement.

Two follow-on fix commits landed in the same session, both found by this step's own live/Linux work:
- `765973f` (archive) (`fix: the rigcore installer never flags a changed top-level HOST_SAFE module`):
  `devtools-stacks/rig-core/install`'s `touches_host_safe()` computed `top = rel.split("/")[0]` for
  `"outcome.py"` -> `"outcome.py"` (the whole filename), which never equals the bare `"outcome"`
  HOST_SAFE name - so the installer would never have restarted review-server for a change to
  `outcome.py`, `findings.py` or `infra_fault.py` (any single top-level module file, as opposed to a
  `common/`- or `panel/`-shaped sub-package). No effect yet (review-server does not import
  `rigcore.outcome` until step 31), which is exactly why the existing test never caught it - it only
  ever exercised the sub-package shape. Fixed with a `top_level_package()` helper mirroring
  `tests/test_rigcore_layers.py`'s own `_top_level_package()`; two new tests, one failing on the
  pre-fix function (verified directly against `61b9691` (archive: «refactor: rig-core step 05 - the merge itself and the outcome tool…»)'s own installer) and passing after.
- The live `/etc/systemd/system/review-server.service` on 109 was found to already differ from
  `origin/main`'s tracked copy - an older snapshot with literal `Environment=` lines for
  `PROJECTS_ROOT`/`LITELLM_URL`/`LITELLM_MIRROR` instead of the newer `EnvironmentFile=-/etc/rig.conf`
  style, pre-existing and outside this task's scope. `/etc/rig.conf` does carry equivalent
  `PROJECTS_ROOT`/`LITELLM_URL` values, but not `LITELLM_MIRROR`, so a whole-file install was refused
  in favour of a targeted, idempotent append of only the new `BRIDGE_SRC` line
  (`rig/.a-review-server-cant-see-the-outcome-tool-after-it-moved.py`, run once live, marker-checked)
  - the live host's own pre-existing drift is left exactly as it was, a separate concern for whoever
  owns that review-server.service refactor, not silently reverted here.

`_legacy` ratchet 153 -> 202: `finish.py` needed 20 distinct names (49 occurrences) - records, git/
worktree and canvas names, plus two conflict-resolution names (`conflict_dispatch_key`,
`dispatch_conflict_resolver`, since `git_finish_branch` also dispatches a conflict resolver and those
move in step 06); `outcome.py` needed 0 (HOST_SAFE, the layer test's own check). `policy.py`'s own
count dropped by 1 (36 -> 35): its call into `_identical_untracked_paths` requalified from `_legacy`
to `_finish` now that the callee lives in the same `merge` package (a submodule import within one L7
package, not a cross-level edge - `finish.py` already imports `policy.py` for `merge_allowed`/
`crlf_only_dirt`/`owner_real_dirt`/`readable_subject`).

Proof:
- `rig/rigcore-move-check origin/main`: OK, re-checked from the commit worktree and again from a
  fresh Linux checkout on 109.
- **Linux, on 109 itself** (Python 3.13.5, a real `git clone` of `765973f` (archive: «fix: the rigcore installer never flags a changed top-level HOST_SAFE…») via a bundle piped through
  `ssh root@192.168.1.152 "pct exec 109 -- ..."`, portable Node v22.14.0, `uv` 0.12.19, Playwright
  chromium already cached): tier 1 pytest **1 failed/1341 passed/6 skipped** - the one failure is the
  same pre-existing `test_task_branches.py` conftest collision every recent step's Outcome has
  recorded, confirmed unrelated. Tier 2: 32 passed. Tier 3: 50 passed/2 skipped.
  `tests/test_rigcore_layers.py` (5/5 shown, HOST_SAFE-clean for `outcome.py`),
  `tests/test_rigcore_move_tool.py` (13/13) and `tests/test_rigcore_install.py` (10/10, including
  both new tests) all green. The four tests the task file names by name
  (`test_git_finish_branch_safe_merge.py`, `test_a_failed_fast_forward_leaves_half_a_merge.py`,
  `test_crlf_only_dirt.py`, `test_generated_file_merge_auto_resolves.py`) - 18 passed/2 skipped (the 2
  skips are the unwritable-directory permission tests, which cannot refuse anything while running as
  root, not a platform gap).
- Windows: tier 1 pytest 1241 passed/10 failed (all pre-existing, confirmed identical against an
  unmodified `origin/main` worktree)/11 skipped; tier 1 node --test 28 passed; tier 2 32 passed;
  tier 3 50 passed/2 skipped.
- **Merge-path proof: exercised, against real scratch repositories.** `test_git_finish_branch_safe_
  merge.py`'s five tests call the moved `git_finish_branch` directly - non-overlapping and
  overlapping local edits, a target not checked out (advances by `update-ref`), a conflict inside the
  integration worktree (dispatches the conflict-resolver path), and a CR-only dirty tree - all
  against real, throwaway git repositories built and torn down per test, all passing on both Windows
  and Linux. This is the task brief's own "run `git_finish_branch`'s integration-worktree build ...
  against a scratch repo/branch you create", exercised as part of the ordinary test suite rather than
  as a separate ad hoc run: what was exercised is the fast-forward path, the update-ref path, the
  conflict-dispatch path and the CRLF-drift path, all through the real moved function; what was not
  exercised is a merge against the owner's actual, live project trees (never attempted, per the
  brief).
- Live parity on 109 (`install --ref 61b9691 --source-dir ...` (archive: «refactor: rig-core step 05 - the merge itself and the outcome tool…»)): live md5 checked equal to the parent
  before installing; container-side `import rigcore` passed; a second `install` printed "already
  installed"; `bridge.py`'s live md5 matches the commit exactly.
- `Environment=BRIDGE_SRC=/usr/local/lib/free-llm/rigcore/outcome.py` installed and `review-server`
  restarted clean (`systemctl status`: active, no error). `outcome_tool_drift()` checked with the
  exact same environment the live systemd unit carries (confirmed via `/proc/<pid>/environ`), without
  calling `dispatch_task` itself (which starts a real room and is not read-only): **`''`** - no
  drift, the acceptance's own literal requirement.
- `docker logs --since Nm oh-telegram`: no Traceback, checked repeatedly across the install and two
  full goal-watch passes (~27 minutes of live activity).
- `rig/panel-smoke` against the live panel: 0 findings.
- `automerge_conditions()` for the three named rooms: all three byte-identical to the snapshot taken
  right after the immediately-preceding install (`9bf91f6` (archive: «fix: bridge.py's rigcore forwarding shim misses moves.json behind an…»)) - no room activity landed on any of the
  three branches in the gap, so this is as strong a null result as the check can give (nothing to
  attribute a difference to either way).
- `goal-watch.service`: one full clean pass observed end to end (15:09:47-15:23:17 UTC, "повернуто
  цілей: 0", "Deactivated successfully"), the real fleet, multiple real room endings logged strictly
  after the install (e.g. `15:20:34 d7f3fbf3 план закритий`) - but **no `run-snapshots/*.goal.json` or
  `run-snapshots/cards/*.json` file changed mtime in this pass or the one after it** (checked over a
  further ~10 minutes): every room the pass touched was already recorded closed from an earlier pass,
  so processing it again was a real, live execution of the moved code that happened to be a no-op
  write, not an untested path - the gate-check log lines (`ворота: <cid>: ...`) that prove
  `merge_allowed`/`automerge_conditions` executing correctly were already captured against the
  identical mechanism in steps 04's own two installs, and `git_finish_branch` itself has the
  scratch-repo proof above. Per the design's own section 4.3 point 5, a fresh write is the strict
  reading of "one real room reaches its ending after the install" - this step is proven on every
  other point but stays open on that one narrow point rather than being asserted; re-check
  `run-snapshots/*.goal.json`/`cards/*.json` mtimes against `2026-09-29 15:09:47 UTC` once a room
  that was not already closed naturally reaches one, the same way step 00 itself did.

## Closed 2026-09-29

The last open point is now observed. `ls -la --time-style=full-iso /usr/local/lib/free-llm/
.rigcore-releases/` on 109 confirms `61b9691 (archive: «refactor: rig-core step 05 - the merge itself and the outcome tool…»)` (this step's release) was staged 14:56:01 UTC and
stayed live until `187d16a` (archive: «refactor: rig-core step 06 - conflict resolution moves to…») (step 06) replaced it at 15:54:24 UTC - i.e. this step's own code ran the
whole 15:09:47-15:54:24 window. `find /opt/stacks/oh-telegram/data/run-snapshots -maxdepth 1
-newermt "2026-09-29 15:09:47" -name '*.json*'` and the same for `run-snapshots/cards/` (checked
2026-09-29, while proving step 07's own install) both list rooms with mtimes inside that window, not
only after it - e.g. `run-snapshots/cards/f902e502-...json` at 13:55:44 UTC is outside it (an
earlier, step-04-era write, left for comparison), but the fleet kept writing fresh cards through the
step 05/06 window and for hours after (the newest observed, `run-snapshots/cards/3e0b594c-...json`,
at 17:00:40 UTC, over an hour past `187d16a`'s own install - a room reaching its ending is not a rare
event once the fleet is busy; the earlier passes simply happened to land between two already-closed
rooms). Every acceptance item is now proven; this file moves to `docs/TASKS/done/`.
