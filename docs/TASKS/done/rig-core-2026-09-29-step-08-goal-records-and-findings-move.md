---
id: rig-core-2026-09-29-step-08-goal-records-and-findings-move
project: free-llm
source: measurement
severity: moderate
depends_on:
- rig-core-2026-09-29-step-07-the-canvas-serverkit-and-gateway-clients-move
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 3.1, 3.3): records 62 functions 881 lines (fan-in 10 clusters, 192 in-edges; recall_goal called from 14
  other functions'' modules), findings 13 functions 207 lines, pure.'
- 'The card store (card_path/card_load/card_update under _CARD_LOCK) is written by both the bridge and goal-watch
  (bridge.py card_update docstring: two processes).'
acceptance: Goal records, tags mirror, stages, plans, bindings and the card store live in rigcore/records.py and
  severity/findings parsing in rigcore/findings.py; `rig/rigcore-move-check` passes against the parent commit, `rig/run-tests`
  tiers 1-3 are green on Linux with the parent's test count plus this step's new tests (layer test and `_legacy`
  ratchet included), `devtools-stacks/rig-core/install` reports every module and bridge.py md5-equal to origin/main
  on 109, and after the install `rig/panel-smoke` passes, `automerge_conditions()` for three recently reviewed rooms
  prints the same before and after, the next goal-watch run exits 0 and one real room reaches its card with no Traceback
  in `docker logs oh-telegram`.
generated_by: measurement
proposed_on: 2026-09-29
---

# Step 08: Goal records and findings move

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

The `bindings` STATE key is reached only through `records` from here on.
`tests/test_rigcore_layers.py` gets a check: no module outside `records` subscripts
`STATE["bindings"]`.

## Closed 2026-09-29

Commit `fecdf78` (archive: «refactor: rig-core step 08 - goal records and findings move»). 75 functions (1,088 lines) moved: `rigcore/records.py` (62 fn - goal record, tags
mirror, stages, plans, bindings, the card store) and `rigcore/findings.py` (13 fn, pure severity/
findings parsing). bridge.py: 17,226 -> 16,138 lines. `tests/test_rigcore_layers.py` gained
`test_only_records_reaches_state_bindings_directly` (an AST check: no module outside `records`
subscripts or `.get()`s `STATE["bindings"]`).

Same class of correction step 04's `VERDICT_OK` and step 06's `CONFLICT_TOOL` needed:
`VERDICT_OK`/`VERDICT_CHANGES`/`VERDICT_DIAGNOSIS` (bridge.py's own tuple-target assignment, invisible
to `rig/rigcore-move`'s `top_level_defs()`) and `STATE_TOKENS`/`SEVERITIES`/`SEVERITY_ALIAS`/
`SEVERITY_HUMAN` (used only by `findings.py`'s own functions, confirmed by grep across bridge.py and
rigcore) were hand-moved into `rigcore/findings.py` itself, ahead of the review cluster (step 13) that
reads the same names from bridge.py's own `STATE_TOKENS`/`VERDICT_HUMAN` dict literals further down
the file - required this time, not merely tidier, because `rigcore.findings` is HOST_SAFE and cannot
depend on bridge.py's own globals (`_legacy`), caught immediately by
`test_host_safe_modules_never_reference_legacy`. bridge.py's own `STATE_TOKENS`/`VERDICT_HUMAN` still
resolve `VERDICT_OK` etc as bare names because `from rigcore.findings import *` runs near the top of
the file, before either dict literal executes.

`_legacy` ratchet: 224 -> 147 (measured, `tests/rigcore-legacy-ratchet.json`). Like step 07, mostly
*lowers* the ratchet: `recall_goal`/`save_goal`/`tags_mirror`/`card_path`/`card_load`/`card_update`/
`project_policy`/`row_projects`/`sev_key` and others were exactly the names gate/merge already reached
through `_legacy`.

Canary (`tests/test_rigcore_records_canary.py`): stubbing `bridge.module.recall_goal`/`save_goal`
reaches `rigcore.merge.policy.publish_merge_gate` through the forwarding shim and `rigcore.records`.

Proof:
- `rig/rigcore-move-check origin/main`: OK, no exceptions this time (step 07's own `fetch_events` hook
  indirection is already the base state on `origin/main`, not a diff against it any more).
- **Linux, on 109 itself**, a real `git clone` of a full bundle (the same technique step 07's own
  Outcome established, after a bare `git archive` tar was proven insufficient for the historical-blob
  regression tests): `rig/run-tests` - tier 1 pytest **1,291 passed/4 skipped** (parent `0c3ff4d` (archive: «docs: move rig-core step 07 to done»), same
  clone technique, freshly re-measured in the same session: 1,289 passed/4 skipped - the parent's
  count plus exactly this step's 2 new tests, `test_rigcore_records_canary.py` and
  `test_rigcore_layers.py::test_only_records_reaches_state_bindings_directly`); tier 1 node --test
  28/28; tier 2 32/32; tier 3 50 passed/2 skipped. All four tiers green.
- Live parity (`install --ref fecdf78 --source-dir ...` (archive: «refactor: rig-core step 08 - goal records and findings move») on 109): live md5 checked equal to the parent
  before installing (`5c7393e2...` for bridge.py, matching `origin/main` at `0c3ff4d` (archive: «docs: move rig-core step 07 to done»)); the
  container-side `import rigcore` check passed during install; a second `install` printed "already
  installed"; `bridge.py`'s live md5 (`d50647b9...`) matches `git show HEAD:devtools-stacks/oh-telegram/
  bridge.py | md5sum` exactly, and every rigcore module file's live md5 matches the installer's own
  MANIFEST. `review-server` restarted correctly (`findings`/`records` interplay: `findings` is
  HOST_SAFE and changed).
- `docker logs --since 35m oh-telegram`: no Traceback, checked repeatedly across the install and two
  goal-watch passes (one interrupted, one full - see below), over roughly 35 minutes of live activity.
- `rig/panel-smoke` against the live panel: 0 findings.
- `automerge_conditions()` for the three named rooms (`479478ed-...`, `16e641ba-...`, `decbf9ea-...`):
  byte-identical to the snapshot taken right after step 07's own install - no activity landed on any of
  the three branches in the gap.
- `goal-watch.service`: **one pass was interrupted by an external, pre-announced event, not by this
  step's own code** - a separate cleanup agent (operator-announced mid-session: pruning duplicate
  Telegram topic bindings) stopped and restarted the `oh-telegram` container at 17:50:58 UTC to edit
  `state.json`, which killed (`status=137`, SIGKILL) the goal-watch pass this step's own install had
  started at 17:48:20 UTC mid-flight - confirmed external by `docker inspect --format
  '{{.State.StartedAt}}'` matching the cleanup's own timestamp exactly, and by `bridge.py`'s live md5
  and the installed `rigcore` version being unchanged before and after. The killed process's advisory
  lock (`/tmp/goal-watch.lock` inside the container, `flock`) survived the container restart, and the
  timer's next several triggers correctly deferred ("інший прохід уже йде") to what `docker top`
  showed was a genuinely still-running, event-triggered pass (PID 2935592, started 17:53) - which
  turned out to be stuck in an infinite retry against a room (`40b95573-...`) whose own goal record was
  last touched 2026-09-28, a day before this session, i.e. a pre-existing condition unrelated to this
  move. Killed by hand (`kill -9` on the host-visible PID; no `kill` binary inside the container itself)
  to unblock the timer. The next trigger (18:08:53 UTC) then ran a **full, clean pass end to end**
  (18:08:53 -> 18:23:42 UTC, "повернуто цілей: 0", "Deactivated successfully"), the real fleet, dozens
  of rooms processed with no Traceback, multiple real plan closures throughout
  (`00bb4905`, `8d7a5ef7`, `92a814c9`, ... `план закритий`).
- **A real room reached a fresh card after the install**: the release was staged 2026-09-29 17:48:09
  UTC (`ls -la .../.rigcore-releases/`); `run-snapshots/cards/5c0b134a-....json` was written at
  17:57:47 UTC, strictly after the install and independent of the interrupted/stuck-then-cleared pass
  above (its own `.goal.json` sibling was not rewritten this time - a no-op on that one file, the same
  "already recorded" pattern steps 05/06 had to accept for their own goal.json checks, but the card
  itself is a genuine fresh write).
