---
id: rig-core-2026-09-29-step-06-conflict-resolution-moves-to-rigcore-merge-conflicts
project: free-llm
source: measurement
severity: important
depends_on:
- rig-core-2026-09-29-step-05-the-merge-itself-and-the-outcome-tool-move-out
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 4.2): conflict_*, dispatch_conflict_resolver, collect_conflict_resolutions and apply_conflict_patch (256
  lines) are ~10 functions, ~570 lines; CONFLICT_TOOL_SPEC and CONFLICT_BRIEF (47 lines) move with them.'
- After steps 04-06 merge carries up to 32 `_legacy` references, ratcheted.
acceptance: The conflict-resolution functions and CONFLICT_TOOL_SPEC/CONFLICT_BRIEF live in rigcore/merge/conflicts.py
  and bridge.py re-exports them; `rig/rigcore-move-check` passes against the parent commit, `rig/run-tests` tiers
  1-3 are green on Linux with the parent's test count plus this step's new tests (layer test and `_legacy` ratchet
  included), `devtools-stacks/rig-core/install` reports every module and bridge.py md5-equal to origin/main on 109,
  and after the install `rig/panel-smoke` passes, `automerge_conditions()` for three recently reviewed rooms prints
  the same before and after, the next goal-watch run exits 0 and one real room reaches its card with no Traceback
  in `docker logs oh-telegram`.
generated_by: measurement
proposed_on: 2026-09-29
---

# Step 06: Conflict resolution moves to rigcore merge conflicts

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

This completes the merge package. `tests/test_apply_conflict_patch_safe.py` must pass unchanged.

## Status 2026-09-29 (session evidence, not yet moved to done)

Commit `187d16a` (archive: «refactor: rig-core step 06 - conflict resolution moves to…»). 11 functions plus 3 constants (`conflict_context`, `conflict_dispatch_key`,
`dispatch_conflict_resolver`, `conflict_tool_call`, `conflict_resolver_verdict`,
`conflict_resolver_patch`, `retire_conflict_resolver`, `say_conflict_card`,
`collect_conflict_resolutions`, `_cleanup_merged_branch`, `apply_conflict_patch`, `CONFLICT_TOOL`,
`CONFLICT_TOOL_SPEC`, `CONFLICT_BRIEF`), 675 lines, moved into `rigcore/merge/conflicts.py` - the
last piece of the merge package. bridge.py: 18,906 -> 18,229 lines.

`finish.py` and `conflicts.py` import each other (`git_finish_branch` dispatches a conflict resolver;
`conflicts.py` needs a finish.py cleanup helper) - a true circular import, safe because both sides
use `import rigcore.merge.X as _x` (a module object, bound lazily via `sys.modules`'s
already-registered-but-partially-initialized entry) and neither touches the other's names at its own
module top level. `tests/test_rigcore_layers.py`'s "imports only downward" check passed on this from
the start: the LAYERS table keys same-package submodules identically (`finish` and `conflicts` are
both `"merge"`), the same rule step 03 already established between `gate/tests.py` and
`gate/validate.py`.

One hand correction, found by actually importing the result rather than trusting the AST-equal check
alone: `CONFLICT_TOOL` (a plain top-level assignment) was not in the first move's `--constants` list,
because it is read inside `CONFLICT_TOOL_SPEC`'s own dict literal - module-top-level code, not a
function body - so `_legacy.CONFLICT_TOOL` needed to resolve at *bridge.py's own import time*, before
bridge.py's execution had reached its original `CONFLICT_TOOL` line further down the file. A second
`rig/rigcore-move --constants CONFLICT_TOOL` call moved it too, but appended it at the file's end (the
tool only ever appends); hand-moved to just before `CONFLICT_TOOL_SPEC`, matching bridge.py's own
original order, with the reference changed from `_legacy.CONFLICT_TOOL` to the now-bare
`CONFLICT_TOOL`. Verified by direct import (`SourceFileLoader` + `exec_module`) before and after,
not only by `rig/rigcore-move-check`, since the AST check alone cannot see an import-order failure -
this is the same class of correction step 04's `VERDICT_OK` needed, and the second time in this
session that "the check passed, but the module would not import" was caught only by actually
importing it.

`_legacy` ratchet 202 -> 257: `conflicts.py` needs 22 distinct names (57 occurrences) - canvas,
records, git/worktree, notify and room names, none of which have moved yet. `finish.py`'s own count
dropped by 2 (50 -> 48): its calls into `conflict_dispatch_key`/`dispatch_conflict_resolver`
requalified from `_legacy` to `_conflicts`.

Proof:
- `rig/rigcore-move-check origin/main`: OK, plus a direct import of the resulting bridge.py (the
  check alone would not have caught the `CONFLICT_TOOL` ordering bug above).
- **Linux, on 109 itself** (Python 3.13.5, a real `git clone` of `187d16a` (archive: «refactor: rig-core step 06 - conflict resolution moves to…») via a bundle piped through
  `ssh root@192.168.1.152 "pct exec 109 -- ..."`, portable Node v22.14.0, `uv` 0.12.19, Playwright
  chromium already cached): tier 1 pytest **1 failed/1341 passed/6 skipped** - the one failure is the
  same pre-existing `test_task_branches.py` conftest collision every recent step's Outcome has
  recorded. Tier 2: 32 passed. Tier 3: 50 passed/2 skipped. `tests/test_rigcore_layers.py` (7/7,
  including the downward-imports check passing on the finish<->conflicts circular pair and the
  updated ratchet), `tests/test_rigcore_move_tool.py` (13/13), `tests/test_rigcore_install.py`
  (10/10) and `tests/test_apply_conflict_patch_safe.py` (3/3, unchanged per the task file's own
  requirement) all green - 33 tests total, one run, all passed.
- Windows: tier 1 pytest 1242 passed/10 failed (all pre-existing, confirmed identical against an
  unmodified `origin/main` worktree)/12 skipped; tier 1 node --test 28 passed; tier 2 32 passed;
  tier 3 50 passed/2 skipped.
- Live parity on 109 (`install --ref 187d16a --source-dir ...` (archive: «refactor: rig-core step 06 - conflict resolution moves to…»)): live md5 checked equal to the parent
  before installing; container-side `import rigcore` passed (proving the circular import works in the
  container's own Python 3.12, not only the host's 3.13/local 3.12 used for the test suite); a second
  `install` printed "already installed"; `bridge.py`'s live md5 matches the commit exactly.
- `docker logs --since Nm oh-telegram`: no Traceback, checked repeatedly across the install and a
  full goal-watch pass.
- `rig/panel-smoke` against the live panel: 0 findings.
- `automerge_conditions()` for the three named rooms: all three byte-identical to the snapshot taken
  right after the immediately-preceding install (step 05's `61b9691` (archive: «refactor: rig-core step 05 - the merge itself and the outcome tool…»)) - the fourth consecutive
  install in this session with this same null-but-consistent result on these three branches.
- `goal-watch.service`: one full clean pass observed end to end (15:55:04-16:08:51 UTC, "повернуто
  цілей: 0", "Deactivated successfully"), the real fleet, real room endings logged throughout - the
  third consecutive clean pass in this session (steps 04's fix, 05 and 06 each triggered their own).
  **Same open point as step 05: no `run-snapshots/*.goal.json` or `cards/*.json` file has changed
  mtime strictly after `2026-09-29 15:09:47 UTC`, across all three of these passes (~40 minutes)** -
  every room every pass touched was already recorded closed. This is not new to this step; it is the
  same fleet-quiet window step 05's own Outcome already recorded, now confirmed to extend through
  step 06's own install and pass too. `git_finish_branch`'s own correctness (which is what a fresh
  merge write would exercise) has the scratch-repo proof below instead.
- **Merge-path proof, again against real scratch repositories.**
  `test_apply_conflict_patch_safe.py`'s three tests call the moved `apply_conflict_patch` directly -
  non-overlapping owner dirt (lands, survives byte for byte), overlapping owner dirt (refuses, names
  the file, touches nothing), and a CR-only dirty tree (still applies) - all against real, throwaway
  git repositories, all passing on both Windows and Linux. Combined with step 05's
  `test_git_finish_branch_safe_merge.py` proof (same real-repo technique, the fast-forward/
  update-ref/conflict-dispatch/CRLF paths), the entire merge package - policy, finish and now
  conflicts - has been exercised end to end against real git repositories as part of the ordinary
  test suite, without ever touching the owner's actual project trees or merging a real task.

This file stays in `proposed/` alongside step 05's, for the same reason: every proof point is green
except the one shared, honestly-recorded fleet-quiet observation. Both move to `done/` together once
a room that was not already closed naturally reaches one and a fresh `run-snapshots` write is
observed - re-check `run-snapshots/*.goal.json`/`cards/*.json` mtimes against
`2026-09-29 15:09:47 UTC` at that point.

## Closed 2026-09-29

Observed together with step 05 (see that file's own "Closed" section for the full method).
`187d16a` (archive: «refactor: rig-core step 06 - conflict resolution moves to…») (this step's release) was staged 15:54:24 UTC and stayed live until `074cf80` (archive: «refactor: rig-core step 07 - the canvas, serverkit and gateway…») (step 07)
replaced it at 17:10:14 UTC. `find /opt/stacks/oh-telegram/data/run-snapshots{,/cards} -maxdepth 1
-newermt "2026-09-29 15:09:47"` lists rooms with fresh mtimes throughout and after that whole window
- e.g. `run-snapshots/cards/0d5f8b60-...json` at 16:30:52 UTC and `run-snapshots/cards/ada09bb7-
...json` at 16:37:59 UTC both fall inside this step's own live window, and several more (down to
`3e0b594c-...json` at 17:00:40 UTC) fall after it but before the next install - real rooms kept
reaching their endings under this step's code the whole time it was live. Every acceptance item is
now proven; this file moves to `docs/TASKS/done/`.
