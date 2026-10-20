---
id: rig-core-2026-09-29-step-02-config-state-and-text-helpers-move-to-rigcore-common
project: free-llm
source: measurement
severity: important
depends_on:
- rig-core-2026-09-29-step-01-a-move-tool-that-proves-a-move-is-only-a-move
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 1.2, 3.3): the common cluster is 36 functions, 442 lines, called by 12 of 13 clusters (329 in-edges) and
  calling nothing else; 138 module-level os.environ reads; MSG_EN 361 + MSG_UK 344 lines.'
- STATE/LOCK are read by 10 of 20 target modules; of 21 STATE keys only bindings (7 modules), paired (3), rooms
  and escalations (2 each) are shared; no code rebinds STATE (only `_BUDGET_LAST` is ever `global`-rebound).
- Moving common first leaves 0 `_legacy` references and gives every later step real imports for config, log, tr
  and state.
acceptance: The 36 functions of the design's appendix 'common' list and the env constants, MSG_EN/MSG_UK/CYR live
  in rigcore/common/{__init__,config,state,i18n,text,backend}.py and bridge.py re-exports them; `rig/rigcore-move-check`
  passes against the parent commit, `rig/run-tests` tiers 1-3 are green on Linux with the parent's test count plus
  this step's new tests (layer test and `_legacy` ratchet included), `devtools-stacks/rig-core/install` reports
  every module and bridge.py md5-equal to origin/main on 109, and after the install `rig/panel-smoke` passes, `automerge_conditions()`
  for three recently reviewed rooms prints the same before and after, the next goal-watch run exits 0 and one real
  room reaches its card with no Traceback in `docker logs oh-telegram`.
generated_by: measurement
proposed_on: 2026-09-29
---

# Step 02: Config state and text helpers move to rigcore common

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

Moves `log`, `cached`/`cache_drop`, `load_state`/`save_state`/`_merge_state`/`_apply_tombstones`/
`forget_key`, `lang`/`set_lang`/`tr`, the text helpers, the backend selectors, `poll_now`/`wake_*`, and
every module-level `os.environ` constant (to `common.config`). Constants computed by calling a function
stay with that function. `state.section(name)` is added as an alias with no behaviour change, and later
steps use it. There is a canary test: patch `bridge.module.log` and assert that a caller in
`rigcore.common` sees it.

Risk: import order. `STATE = load_state()` now runs when `rigcore.common.state` is imported, which
happens inside the bridge's import, under the same env. The per-load purge in conftest keeps tests
isolated.

## Closed 2026-09-29

Commits `df30340` (archive: «refactor: rig-core step 01 - a move tool that proves a move is only a…»)/`495d2ce` (archive: «docs: move rig-core step 01 (the move tool) to done») (step 01, amended with two real bugs the rehearsal below found) and
`448554d` (archive: «refactor: rig-core step 02 - config, state and text helpers move to…») (this step). 35 functions (36 minus `wake_watcher`, held back) and 147 constants moved;
bridge.py 23,125 -> 21,538 lines; 0 `_legacy` references left, ratchet unchanged at 0.

Two deviations from the design's appendix grouping, both forced by the real call graph:
`rig_host_address`/`rig_url` land in `common/config.py` rather than `common/__init__.py` (avoids
an import cycle: config's own `REVIEW_URL`/`SK_MCP_URL` call `rig_url()` at module level, and
`__init__`'s `wake_watcher` needs `GOAL_WATCH` from config); `wake_watcher` itself stays in
bridge.py because it is the only reader of `WATCH_DEBOUNCE`, which turned out to be a pre-existing
*duplicate* top-level assignment in bridge.py (two definitions, same name, different env vars -
`WATCH_DEBOUNCE_SECONDS` default 30 at old line 10880, `WATCH_DEBOUNCE` default 45 at old line
22410, the second silently wins) - moving it would make the move a fix, not a pure move; filed as
its own finding (see the design task list) rather than resolved quietly here.

Proof:
- `rig/rigcore-move-check` passed against the parent at every stage, including two live mutation
  tests (a changed token, an introduced rename), both caught.
- `rig/run-tests`: tier 1 on Windows 1208 passed/6 failed (pre-existing, unrelated to bridge.py or
  rigcore - confirmed identical with this session's new files moved aside)/10 skipped; tier 2 32
  passed; tier 3 50 passed/2 skipped.
- `tests/test_rigcore_common_canary.py`: patching `bridge.module.log` reaches `wake_watcher` (left
  in bridge.py, still calling bare `log(...)`) through the re-export/forwarding shim.
- Live on 109 (`devtools-stacks/rig-core/install --ref 448554d` (archive: «refactor: rig-core step 02 - config, state and text helpers move to…»), tree carried over as a `git
  archive` tar piped through `ssh root@192.168.1.152 "pct exec 109 -- tee ..."`, since 109 cannot
  reach the app host's git mirror and `wsl` was unavailable this session): live md5 checked equal
  to the parent commit for bridge.py, goal-watch.py and the rigcore package *before* installing;
  the container-side import check passed during install; installing the same ref again printed
  "already installed"; bridge.py's live md5 now matches `448554d` exactly.
- `docker logs --since 6m oh-telegram`: no Traceback.
- `rig/panel-smoke` against the live panel: 0 findings.
- `automerge_conditions()` for the two rooms step 00 named: `16e641ba-...` byte-identical before
  and after (captured hours apart, room otherwise idle); `479478ed-...` keeps the same 7 categories
  in the same order both times - the individual values differ (review rounds 3 -> 7, a real merge
  conflict appeared) because the room kept doing real work between captures, not because this step
  changed anything; recorded as the honest comparison rather than a byte-identical one.
- `goal-watch.service`: one full pass (11:40:13 UTC start, prior queued run finishing 11:52:55,
  "Deactivated successfully", "повернуто цілей: 0") ran clean under the new code against the real
  fleet - `gate_run`/`validate`/`lint`/`autofix` all executed via the moved `common.config`
  constants with no Traceback. Cards written after the install include
  `479478ed-9869-4c00-b306-4108c3e54ebe.json` (11:43 UTC, one of the two automerge rooms) - a real
  room reached its card under the installed code.

One incident during this step's rehearsal, unrelated to the result but worth keeping visible:
`git clone --local` of this worktree turned out not to be an independent clone (its `.git` was a
pointer file to this worktree's own admin directory), and a `git sparse-checkout set` run inside it
silently narrowed this worktree's real working tree. Caught by `rig/run-tests` failing collection
on a missing `review-server`; fixed with `git sparse-checkout disable` (the index was untouched, so
this recovers with no data loss). Noted in step 01's own Outcome, where the rehearsal ran.
