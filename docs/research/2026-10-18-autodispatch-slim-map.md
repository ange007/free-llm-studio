# rig-autodispatch slim map (2026-10-18, slice 1)

`devtools-stacks/host-scripts/rig-autodispatch` (the dispatcher on CT 109: `rig-autodispatch.timer` every ~3 minutes, `--dry-run` prints its decision
and writes no room) was 3,044 lines on branch `installed` (555a0ed8 (archive: «Merge branch 'installed' into refactor/bridge-slim-2»)). Measured with `ast` on CT 109: 153 top-level names (87 defs, 1 class, 65
constants), one 470-line function (`run`, the tick) and one 161-line one (`pick_after_split`), 347 comment lines and 328 blank ones, with
banners and rationale between the groups. This slice is the same tool as `bridge.py` and `review-server` (`rig/rigcore-move --source
devtools-stacks/host-scripts/rig-autodispatch`), the same shim (`rigcore/_legacy_dispatcher.py`), the same proof
(`rig/rigcore-move-check <base> --source rig-autodispatch`), and a new package: `rigcore/dispatcher/`.

## What the file was made of

| part | lines (original numbering) | state |
|---|---|---|
| settings: where it reads and writes, the rules as numbers, the states that hold a project (169-372) | 205 | moved: `dispatcher/knobs.py` |
| refusal and hold codes, `say`, `note`, the skip table, `tell`, `hold_task` | 130 | moved: `dispatcher/explain.py` |
| panel API, dispatch and run POSTs, failure classes, actions log, room audit, lane pause, room-failure log | 270 | moved: `dispatcher/panelio.py` |
| lane chain, cooldowns, holds, the purse (`budget_ok`) | 250 | moved: `dispatcher/laneread.py` |
| git reads: commits ahead, files a room changed, evidence-path overlap | 170 | moved: `dispatcher/branches.py` |
| what the records say about a task: owner hold, `cleared_on`, brief edit, cause of an end, ladder | 130 | moved: `dispatcher/taskstate.py` |
| which rooms hold a project, stale rooms, fix rounds that will start, the failure breaker's reading | 320 | moved: `dispatcher/rooms.py` |
| `judge_task`, `project_usable`, cool-off, base and tree holds, the check on the base, `rank` | 370 | moved: `dispatcher/eligibility.py` |
| scout and splitter completions, triage order | 230 | moved: `dispatcher/scouting.py` |
| `pick_after_split`, the lane gate, `--split-dry`, `--scout-dry` | 280 | moved: `dispatcher/picking.py` |
| guarded imports of what a host may lack (`infra_fault`, `rigcore.split`, `scout`, `onbase`, `measure`) | 55 | moved: `dispatcher/optional.py` (hand, not the tool: they are imports, not defs) |
| the tick `run()` and `main()` (arguments, the four modes) | 520 | stays: this is the script |
| state file, last decision, panel token, `mode()`, `provider_map` import, `LANE_STATES` | 90 | stays (see "What stays") |

Dead, measured with a reachability pass (a name no code in the script, rigcore, host scripts or tests reads) and deleted: `CANVAS`,
`WANTS_A_PERSON`, the `_fs` import, `INFRA_FAULT_WHY` and `ONBASE_WHY` (an import error nobody read), and the orphan comment banners the earlier
layout left between groups (their rationale went into the module docstrings that now own the code). Unread after the move, deleted from the
script: `calendar`, `re`, `urllib`, `_config`, `_holds`, `_lanepause`, `_cause`, `_editsig`, `_fixbudget`, `_ladder`, `_roomburn`, `_cooloff`,
`_taskfile` (13 names out of `tests/autodispatch-global-names.json`; no test reaches one through the script; `subprocess` stays, seven tests patch
`subprocess.run` through `mod.subprocess`). Nothing else was dead: every function has a caller.

## Done in this slice (`refactor/autodispatch-slim-1`)

rig-autodispatch 3,044 -> 725 lines. 11 new modules under `rigcore/dispatcher/` (2,490 lines in all: each carries a docstring, imports and an
`__all__`; the largest is `eligibility.py`, 377), `rigcore/_legacy_dispatcher.py` (81). 144 names recorded in `moves.json`.

| module | lines | content |
|---|---|---|
| `knobs.py` | 199 | the settings (40 constants, env-overridable) |
| `explain.py` | 156 | `say_line`, `note_decision`, `_LAST`, codes, skip table, `tell`, `hold_task` |
| `panelio.py` | 284 | `panel_get`, `dispatch`, `panel_run`, `classify_dispatch_failure`, `apply_dispatch_refusal`, actions log and audit readers |
| `laneread.py` | 271 | `dispatch_lane`, `lane_chain`, `lane_links_free`, `budget_ok`, `room_lanes_collapse` |
| `branches.py` | 174 | `commits_ahead`, `room_branch_files`, `holding_overlap` |
| `taskstate.py` | 130 | `run_read`, `task_owner_hold`, `cleared_used_of`, `cause_step`, `ladder_split_why` |
| `rooms.py` | 326 | `project_locks`, `stale_room`, `room_ended_badly`, `scheduler_failure_streak`, `rounds_that_may_start` |
| `eligibility.py` | 377 | `judge_task`, `project_usable`, `same_task_cooloff`, `check_on_base`, `rank` |
| `scouting.py` | 230 | `scout_step`, `triage_order`, the completions |
| `picking.py` | 284 | `pick_after_split`, `pick_with_lane_gate`, the two dry runs |
| `optional.py` | 56 | `infra_fault`, `rig_split`, `rig_scout`, `rig_onbase`, `rig_measure` or `None` |

Imports run one way: knobs < explain < panelio < laneread < taskstate / branches < rooms < eligibility < scouting < picking.

## What stays in the script (725 lines)

The docstring (73), the imports and the `bind`/re-export/`install` block (45), the state file and the last decision (`STATE_DIR`, `STATE`, `LAST`,
`read_state`, `write_state`, `write_last`: 70, `STATE` is a name `moves.json` already gives the bridge, the tool refuses it), `mode()`,
`panel_token`, `LANE_STATES` (the same tuple as `places.LANE_STATES`; the move check counts a second definition), `PANEL_TOKEN_FILE` (the same
for `common.config`), the `provider_map` import (it searches next to `__file__`), `run` (470) and `main` (47). Two moved functions still read the script: `laneread` reads
`provider_map` and `eligibility.check_on_base` calls `write_state`, both through `_legacy_dispatcher` (2 references, none in `rigcore`'s ratchet,
which counts `_legacy.`).

## Hazards the move met, each pinned by a test

- **A name another rigcore module owns.** `say`, `note`, `owner_hold` and four overlap helpers (`branch_changed_files`, `task_evidence_paths`,
  `_path_overlaps`, `_room_worktree_changed_files`, independent copies of `rigcore.panel.roomadmission`'s) are defs already in rigcore or in
  `moves.json`; the tool refuses a name twice and `test_every_name_defined_once_across_bridge_and_rigcore` fails on a second def. Renamed first, in
  their own commit, script and tests: `say_line`, `note_decision`, `task_owner_hold`, `room_branch_files`, `worktree_changed_files`,
  `paths_overlap`, `task_named_paths`. `SOURCE_RANK`, `TRUE_TAGS`, `ACTIONS` and `PLAN_DIR` were copies of, or collided with, a rigcore constant
  (`taskfile.SOURCE_RANK`, `places.TRUE_TAGS`, `panel.inbox.ACTIONS`, `prompts.PLAN_DIR`): read from rigcore, or renamed (`ACTIONS_LOG`,
  `PLAN_RECORDS_DIR`).
- **A patch after a purge.** A test purges `rigcore` and imports `rigcore.split` again, then `ad.rig_split = that`. Forwarding by dotted name
  (`importlib.import_module("rigcore." + target)`) wrote into a SECOND copy of `dispatcher/optional.py`, and `scout_complete_for` kept calling
  the real gateway. `_legacy_dispatcher.install` runs after the re-export block and holds the module objects the script's names came from;
  `test_a_patch_on_the_script_reaches_the_module_that_owns_the_name_even_after_rigcore_was_purged`.
- **`moves.json` is one file for three scripts.** `ad.STATE = path` must never reach `rigcore.common.state.STATE`: `install` forwards only names
  that moved into `dispatcher.*` (`test_a_name_the_dispatcher_did_not_receive_is_never_forwarded`). A name the dispatcher shares with review-server
  (`PROJECTS_ROOT` moved; `PANEL_TOKEN_FILE` and `STATE_DIR` stayed) forwards in review-server's own `__setattr__` too: harmless (it sets a module nobody reads there).
- **Optional imports are patched by tests** (`ad.rig_split = None`, `ad.infra_fault = fake`, `ad.rig_onbase = ...`): the first cut read them as
  `_legacy_dispatcher.rig_split` (100 reads); they are `dispatcher/optional.py` now, forwarded like every other name.
- **A bare name the tool cannot resolve** (`os`, `time`, `_parked`, ...): left bare and listed on stderr; the imports were added by hand
  from the script's own. `tests/test_dispatcher_modules_name_only_what_they_have.py` (`symtable`) fails on what is left, on a module-level read of
  the script, on one import name bound to two modules, on a module over 1,200 lines and on a `moves.json` entry its module does not export.
- **An alias that is the source's own.** The tool names `rigcore.dispatcher.admission` `_admission`; the script holds `_admission` for
  `rigcore.admission`. `plan_move` now refuses a destination alias that a moved function reads from the source's own imports (the fix item 6 of the
  review-server map asked for; `test_a_move_is_refused_when_the_destination_alias_is_a_name_the_function_reads_from_the_scripts_imports`).
  Blank lines between defs: `rigcore-move` already writes them (commit 2900e5f2 (archive: «rigcore-move: two blank lines around every def it appends, no pile of…»)); the modules pass `test_rigcore_layout`.
- **Tests that read the script's text** (seven files that grep for one line or one call order) read `conftest.read_source(path)`, which is the script plus
  `rigcore/dispatcher/*.py` for `rig-autodispatch`, as for review-server.
- **Install.** The container does not import `dispatcher.*` (nor `panel.*`): `rig-core/install` restarts no container for a release that changed
  only those (`NOT_IN_THE_CONTAINER`). The script imports the package unguarded: ship the rigcore release first, then the script (rig-ship
  does, and stops the timer while CT 109 changes).

## Behaviour proof

- `rig/rigcore-move-check 3b6a3325 --source rig-autodispatch` (archive: «autodispatch slim 1 (2/6): constants that shadowed a rigcore name…») (base = the script after the renames, before any move): every top-level name of
  the original exists exactly once, AST-equal once `_<alias>.name` is read back as `name`; no top-level name was added to the script.
- `tests/test_autodispatch_names_stay_resolvable.py` + `tests/autodispatch-global-names.json`: 174 module globals of the loaded script keep
  their name and kind (189 measured before the moves: 13 unread imports and 2 dead names are gone, listed above).
- `--dry-run`, same fixture world, old tree (the base) and new tree, both run as the CLI's `main()`: stdout, the decision (`_LAST`) and the state
  file identical in eight worlds (a pool of 12 tasks over 5 projects with every hold the judge has: no acceptance, blocked, depends, too big,
  unread mark, same-task cool-off, a room on the project, own repository, no git, backed off, an idle stale room; and the tripped failure breaker
  with its re-check, a stale usage snapshot, a lane pause, a missing audit, a cooled-out lane, a full fleet, a large task the splitter would cut).
  `rig-autodispatch --dry-run` on CT 109 with the live state copied twice: identical, 31 lines (2 of 4 lanes in use, 89 open tasks over 3 projects, 0
  eligible).
- Tests: the 81 test files that load the script plus the new ones: no failure the base does not have (`test_lead_lane` fails in that subset on the
  base as well, in a full run it does not); the full suite once on CT 109 (`/root/suite.sh`, `git archive` of this branch): 94 failed, 6,447 passed, 248 skipped; the 94 are the baseline's, and `comm -13` of the sorted `FAILED` lines against `/root/suite-rac.out` is empty.

How to compare live (read-only, changes nothing): load the tree into a slot, then on CT 109, once per tree back to back and with the state copied
(`--dry-run` still writes `state.json`):

    cp /var/lib/rig-autodispatch/state.json /tmp/adl-<old|new>/        # AUTODISPATCH_STATE=/tmp/adl-<old|new>
    RIG_NOTIFY=/bin/true PYTHONPATH=<slot>/devtools-stacks/rig-core python3 <slot>/devtools-stacks/host-scripts/rig-autodispatch --dry-run

then `diff` the two outputs after turning durations (`13.9 h`, `106 min`) and clock times into a constant. After an install, the same with
`/usr/local/bin/rig-autodispatch` as the old side is only meaningful if the base is what was installed.

## Next slices

1. **`run()` in phases** (470 lines): the guards before the pool (switch, breaker, day cap, gap, lane pause, lane and budget, audit), the room rows
   (locks, fleet, stale), the pool, the pick, the dispatch. One function per phase in `rigcore/dispatcher/tick.py` taking `(state, ctx)` and
   returning a refusal or nothing; the script keeps `main`. Write the fixture-world proof first (it exists: `.scratch/dryrun_fixture.py` of this
   slice became the model for a committed fixture test).
2. **State file** (`read_state`, `write_state`, `write_last`, `STATE*`, `LAST`): into `dispatcher/statefile.py` once `STATE` is renamed
   (`STATE_FILE`): the bridge's `STATE` is in `moves.json`.
3. **Retire the two `_legacy_dispatcher` reads**: `provider_map` into `optional.py` (it needs the registry env the script sets from the router
   config's directory), `write_state` with item 2.
4. **The overlap helpers are copies**: `branches.room_branch_files`, `task_named_paths`, `paths_overlap`, `worktree_changed_files` and the review
   server's `rigcore.panel.roomadmission` versions differ only in where the project root comes from; one implementation with the root as a parameter.
5. **Retire `_legacy_dispatcher` and the star re-exports** with the other two scripts' (bridge step 19): the names test pins what has to keep
   resolving until then.
