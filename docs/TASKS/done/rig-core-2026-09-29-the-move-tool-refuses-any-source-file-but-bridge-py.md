---
id: rig-core-2026-09-29-the-move-tool-refuses-any-source-file-but-bridge-py
project: free-llm
source: measurement
severity: important
depends_on:
- rig-core-2026-09-29-step-01-a-move-tool-that-proves-a-move-is-only-a-move
evidence:
- 'measured 2026-09-29, attempting step 32 (rig-core-2026-09-29-step-32-the-panels-side-areas-move-to-rigcore-panel):
  `python rig/rigcore-move --names mcp_answer --to devtools-stacks/rig-core/rigcore/panel/mcp_demos.py
  --source devtools-stacks/host-scripts/review-server --dry-run` refuses immediately - "rigcore-move:
  refused: bridge.py''s step-00 shim anchor line is missing - has bridge.py changed shape since step
  00? (''sys.modules[__name__].__class__ = _RigcoreForwardingModule'')" - for the single most
  self-contained function in the whole batch, before any qualification logic even runs.'
- '`devtools-stacks/rig-core/_movelib.py`''s `apply_move()` calls `_ensure_reexport_line()`
  unconditionally (line ~611, not gated on `plan.needs_legacy`), and that function hard-codes
  `BRIDGE_SHIM_ANCHOR = "    sys.modules[__name__].__class__ = _RigcoreForwardingModule\n"` with no
  parameter for a different source file''s own anchor text - so *every* move from
  `--source review-server` refuses, not only ones that would need `_legacy` qualification.'
- '`devtools-stacks/host-scripts/review-server` carries zero `rigcore`/`_legacy` references today
  (`grep -c` = 0) even though it already does `sys.path.insert(0, "/usr/local/lib/free-llm")` (line
  1787, matching the design''s own section 3.4 claim) - the import path works, but nothing in
  review-server ever calls `from rigcore import _legacy; _legacy.bind(globals())` or swaps in the
  forwarding-module class the way `bridge.py` does since step 00.'
- '`rigcore/_legacy.py`''s `_BOUND` is a single module-level slot ("only the most recent binding is
  ever read from" - its own docstring). If review-server called `_legacy.bind(globals())` the same
  way `bridge.py` does, any process that loads both in one session (pytest routinely does: `tests/`
  collects files that call `conftest.load_bridge()` and files that call
  `conftest.load_review_server()` in one run) would have the second `bind()` call silently clobber
  the first - a moved `rigcore.panel.*` function reading `_legacy.<name>` after that would resolve
  against the *wrong* source file''s globals, not just fail loudly.'
- 'design `docs/research/2026-09-29-rig-core-module-design.md` section 4.2''s own order table says
  "The panel track needs only step 00, so it can run in parallel with the bridge track" - step 00''s
  own task file/Outcome (`docs/TASKS/done/rig-core-2026-09-29-step-00-...md`) describes only
  `bridge.py`''s shim, `goal-watch.py`''s unregistered load, and the container mount - review-server
  is not mentioned once, confirming step 00 as built does not give the panel track what section 4.2
  assumed it already had. Step 32''s own frontmatter (`depends_on: step-31`) and step 31''s own body
  ("the panel imports rigcore.outcome instead of copying it") come closest to being the step that was
  supposed to give review-server its first rigcore import, but step 31 depends on step 05 (bridge
  track, not yet done) and neither step 31 nor step 00 actually adds the shim-anchor/binding
  machinery `rig/rigcore-move` requires before *any* review-server move can be applied.
acceptance: review-server has its own version of the step-00 scaffolding (a shim-anchor line and a
  binding mechanism that cannot be clobbered by a concurrently-loaded bridge.py in the same pytest
  process - not a second caller of the single-slot `rigcore._legacy.bind()`), `_ensure_reexport_line()`
  in `_movelib.py` finds the right anchor for whichever `--source` was given, and
  `python rig/rigcore-move --names <a small, real function> --to devtools-stacks/rig-core/rigcore/panel/<x>.py
  --source devtools-stacks/host-scripts/review-server --dry-run` succeeds and shows a plan, proven on
  a real rehearsal the way step 01's own Outcome proved the bridge.py side (move applied, `rig/rigcore-move-check`
  passes, reverted, tier 1 green) rather than a synthetic example.
generated_by: measurement
proposed_on: 2026-09-29
---

# The move tool refuses any source file but bridge.py

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app` /
`rig-panel-2026-09-29-the-panel-server-carries-its-whole-front-end-as-python-strings`; design
`docs/research/2026-09-29-rig-core-module-design.md`.

Found while attempting step 32 (`rig-core-2026-09-29-step-32-the-panels-side-areas-move-to-rigcore-panel`)
in the same session that closed step 30. Step 30 (panel pages become files) is done, tested on tiers
1-3, installed live on 109 and proven with a real before/after diff against production data - see
`docs/TASKS/done/rig-core-2026-09-29-step-30-panel-pages-become-files.md`. Step 32 was not attempted
beyond this discovery: `devtools-stacks/rig-core/_movelib.py` and `rigcore/_legacy.py` are the BRIDGE
track's own files under this session's ownership split (`devtools-stacks/rig-core/*`), and the two
routes forward both touch them:

1. **Hand-write review-server's own shim without changing `_movelib.py`/`_legacy.py`.** Rejected: the
   tool's own docstring says "Never hand-edit a move" for exactly the reason the design gives (an
   unreviewed hand-move is the class of bug `rig/rigcore-move-check` exists to catch) - inventing a
   parallel, ad-hoc binding mechanism for review-server under time pressure, in a single session, is
   the same risk from a different direction.
2. **Extend `_movelib.py`/`_legacy.py` to support a second source file.** Requires a real design
   decision (how the binding avoids the single-slot clobber above - keyed by source file? one
   `_legacy` instance per source?) that the BRIDGE track should make deliberately, not as a side
   effect of an unrelated agent's step 32 attempt, and risks colliding with that track's own
   concurrent edits to the same files.

Either way, the fix belongs with whoever does the equivalent of "step 00, but for the panel track" -
not folded silently into step 32's own commit. No live change was made or attempted for step 32; there
is nothing to roll back. Step 32's own task file is left in `docs/TASKS/proposed/`, unstarted.

## Closed 2026-09-29

Route 2 (extend `_movelib.py`/`_legacy.py`), across three commits: `403d004` (archive: «feat: the move tool can now cut a function out of review-server too») (the scaffolding + tool
changes), `449fd7d` (archive: «fix: review-server's own sys.path insert shadowed its own new rigcore…») (a real bug the rehearsal itself found: review-server's own pre-existing
`sys.path.insert(0, ...)` for `room_keys` shadowed its own new rigcore imports). No `_legacy.py`
change was needed after all - a genuinely separate module, `rigcore/_legacy_panel.py`, sidesteps the
single-slot clobber entirely rather than extending the existing one to be source-aware internally.

review-server gained its own step-00-shaped scaffolding: `rigcore/_legacy_panel.py` (a second,
independent `_BOUND` slot - never a second `rigcore._legacy.bind()` caller, which would silently
clobber bridge.py's own binding whenever a pytest session loads both, as it routinely does), its own
forwarding-module class, and its own shim anchor line. `_movelib.py`'s `BRIDGE_SHIM_ANCHOR`/`"_legacy"`
are no longer the only anchor/alias the tool knows - `legacy_module_for()`/`shim_anchor_for()` look a
source's own absolute path up in a small table (keyed, so a third source could be added the same way),
and `plan_move`/`apply_move`/`_requalify_legacy_everywhere` all use whichever one `--source` resolved
to. `check_move()` (`rig/rigcore-move-check`, now with `--source review-server`) checks each source
independently against `{that source's own current file, rigcore/}` rather than merging every source
into one flat namespace - bridge.py and review-server legitimately share several same-named,
independent duplicates by design (design section 1.2's own list), and a merged check flagged every
one of those as "defined twice" the first time it was tried, for a step that never touched them.
`test_host_safe_modules_never_reference_legacy` narrowed to a `\b_legacy\b` word-boundary regex, so
`_legacy_panel` (not a container-only dependency) does not trip a check aimed at `_legacy` itself.

The rehearsal itself found a second real, independent bug: review-server's own
`sys.path.insert(0, "/usr/local/lib/free-llm")` (pre-existing, for `room_keys`, predating rigcore
entirely) put the *installed* release ahead of `tests/conftest.py`'s own repo-checkout path for the
rest of review-server's own module execution - invisible until this task's own move added
review-server's first *unguarded* top-level rigcore import (`rigcore.records`/`_legacy_panel`, from
item 3 and this task's own scaffolding, are both try/except-wrapped, so misresolving them failed
silently). Fixed the same way bridge.py's own step-00 shim already does it: appended, never inserted
first.

Proof:
- **A synthetic rehearsal, not a live one**: `test_move_and_check_round_trip_from_review_server`
  (`tests/test_rigcore_move_tool.py`) proves the whole mechanism against a throwaway fixture tree -
  its own separate `_legacy_panel`/`_legacy` aliases, a caller left behind in review-server kept
  working through the re-export line alone (never rewritten, exactly like the bridge.py track's own
  `uses_log_and_gate`), and `check_move` passing with `extra_source_paths`. Plus
  `test_move_refuses_when_review_servers_own_shim_anchor_is_missing`, reproducing the original bug
  this task opened on.
- **A real rehearsal, on 109 itself**, both commits' own final state (`449fd7d` (archive: «fix: review-server's own sys.path insert shadowed its own new rigcore…»)), a real `git clone`:
  `python rig/rigcore-move --names mcp_answer --to devtools-stacks/rig-core/rigcore/panel/mcp_demos.py
  --source devtools-stacks/host-scripts/review-server` - dry-run showed a plan (the exact command the
  original refusal was measured against); applied for real; `rig/rigcore-move-check HEAD --source
  review-server` passed; `rig/run-tests`, all four tiers, both before and after the move:
  - Before (baseline): tier 1 pytest 1,308 passed/4 skipped; tier 1 node --test 28/28; tier 2 32/32;
    tier 3 50 passed/2 skipped.
  - After (moved): tier 1 pytest **1,308 passed/4 skipped** (identical); tier 1 node --test 28/28;
    tier 2 32/32; tier 3 50 passed/2 skipped. All four tiers green, exactly the same count both times
    - tier 3 in particular launches a real, live `review-server` subprocess, so this proves the fix
    beyond the task's own minimum bar (tier 1 alone, matching step 01's own precedent).
  - Reverted by hand immediately after (`git checkout --` for review-server/moves.json, the
    `rigcore/panel/` directory deleted) - `git status --short` clean before moving on. Nothing about
    the move itself was committed, pushed, or installed anywhere.
- The `449fd7d` (archive: «fix: review-server's own sys.path insert shadowed its own new rigcore…») bug itself was found and confirmed by direct reproduction on 109, not by inference:
  with the bare `insert(0, ...)` still in place and the rehearsal move applied, tier 1 alone measured
  **77 failed/43 errors** (every `conftest.load_review_server()` caller, plus a collection error in
  the fully standalone `tests/test_review_server_folding.py`); with the fix and the same move applied,
  1,308 passed/4 skipped - the exact before/after this class of finding needs.

Does not move `mcp_answer` or anything else out of review-server - only unblocks a future step
(32) from doing so, per this task's own scope.
