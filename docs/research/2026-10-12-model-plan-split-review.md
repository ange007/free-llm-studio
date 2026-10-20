# Review: model-plan split into `modelplan` (design of 2026-10-12)

The reviewer worked from the code and had no context beyond it. Read-only, at `5c087565` (archive: «docs: design for splitting the model-plan planner into the modelplan…»). The design
(`2026-10-12-model-plan-split-design.md`) was checked against `devtools-stacks/litellm/model-plan`, `tests/`,
`rig-core/` and `rig/rigcore-move`. The checks were an AST pass over the planner (top-level defs, module
singletons and who writes them, import-time calls, and a reference graph for a sample of defs) and greps of every
test that loads or reads the planner.

## Verdict: go with changes

The diagnosis is right. `main()` is 1115 lines and `chain_for` 492 (both confirmed). Rules really are duplicated,
and real test coupling decides the staging. Sections 1 and 3 are accurate and useful. The migration as written
has five problems, each of which would silently lose test coverage or break a rollback: the launcher and package
are installed and rolled back separately; the test shim writes only to the owner module; test patches of deleted
names become unnoticed no-ops; the invariant scanners do not see a subdirectory; the move tool cannot target a
second package. The production path (`--apply --write` with live verification, and `--adapt`) is never proven.
The precedent shows the cost. Rigcore started on 2026-09-30, and after 13 days `bridge.py` is still 10,469
lines (of 20k), `moves.json` has 802 entries, and the "temporary" forwarding shim that step 19 was meant to delete
is still live. Plan the end state, not only the first step.

## Required changes

1. **Make the launcher and the package one atomic unit.** In the S3-S10 launcher, the names moved in step n are
   gone from the launcher and are imported from the package. So launcher n with release n-1 fails at import.
   Neither "needs no ordering" (section 5) nor "can be rolled back in either order" holds. Fix: from S2 on,
   `/usr/local/bin/model-plan` is a fixed stub of about 5 lines (sets `sys.path`, runs the release's own entry) that
   never changes again, and `modelplan-install` stages the remaining monolith text (repo file `model-plan`) inside the
   release directory. One symlink swap then moves code and entry together, and `--rollback` is a single operation.
   Tests keep loading the repo path.
2. **The S3 shim must write both places and refuse unknown names.** During S4-S10, launcher-resident code
   calls moved names by their bare re-exported binding. A patch written only to the owner misses those callers.
   Rigcore's `_RigcoreForwardingModule` (`bridge.py:105-118`) sets both the launcher global and the owner. Copy that
   behaviour. Also, `setattr` of a name that exists in neither the launcher nor the package must raise. Plain
   `module.X = ...` never fails, which is exactly how the dead patches in item 3 would hide. Add an AST test that every
   top-level name is unique across `modelplan/*` and the launcher, so "the owner" is well defined.
3. **List and fix the tests that S1 and S8 silently disarm.** S1 deletes `CONFIG` and `PLAN_LOCK` and the loader
   wrappers. S8 removes `LAST_CHANCE`. These tests currently assign those names: `conftest.py:588` (`CONFIG`) and
   `:580` (`POLICY`); `test_last_chance.py:260` and `test_latency_plan.py:335` (`PLAN_LOCK`); `test_402_owner_step.py:77`
   and `test_quota_replan.py:242,276` (`quota_gate_module =`); `test_latency_plan.py:341` (`latency_plan_module`) and
   `:424,434` (`LANE_WAIT_MODULE`); `test_last_chance.py:454` (`LAST_CHANCE`);
   `test_daily_cap_pauses_only_on_evidence.py:131` (`extra_globals={"quota_gate_module": ...}`). After those steps the tests would read the real `/etc/litellm` paths or the real loaders. Either keep the
   named accessors (`quota_gate_module = lambda: stores.load_module(...)`) or rewrite these tests in the same
   commit. `gateway_store` is shared in `sys.modules`, so patching its `CONFIG`/`PLAN_LOCK` needs
   `monkeypatch` (it is restored afterwards), never plain assignment. The design says "all 34 files unchanged" at S3.
   That is false from S1 on.
4. **Third access mode.** `conftest.load_symbols_from_script(PLAN, ["quota_pauses"], ...)` slices defs from the
   launcher text and fails once `quota_pauses` moves to `quota.py` (S4). Add it to the S3 shim scope, or teach the
   helper to find a def in `modelplan/`.
5. **Extend the invariant scanners before any code moves (in S2, next to the parity walk):**
   - `test_one_door_for_json_stores._python_files` uses `os.listdir(LITELLM)` and only `isfile`.
   - `test_provider_names_are_not_in_code.FILES` is an explicit list that names `"model-plan"`. Its allowlist is
     keyed `("model-plan", "google")`.

   Moved code would silently leave both checks. The second one enforces the owner's "no provider-specific code"
   rule. `test_single_writer` already uses `os.walk`, so it is fine.
6. **Generalise the move tool as its own step (S2.5).** `rig/rigcore-move --source` exists, but `_movelib.py`
   hard-codes the package. `RIGCORE_ROOT` (line 32) is fixed, `module_dotted_path` refuses any `--to` outside
   `rig-core/rigcore/` (lines 321-331), the import lines are `from rigcore import` (341-357), and the re-export
   markers say rigcore. Parametrise the package root and name. Prove it by re-running one rigcore move check.
   Then S4-S8 are really "moves only".
7. **Prove the production path (golden test plus live).** Today the golden test covers `--check`, `--apply --no-verify`,
   `--lanes`, `--urgent` and `--dry-run`. Add `--adapt` (config write and exit 10, the `ADAPT_*` contract S1 changes);
   `--apply --write --no-verify` with `reload_gateway` stubbed; `--apply --write` with verification on, using a stub
   prober that returns recorded verdicts (`--write` forces `args.verify`, line 6175, so the real timer path,
   `capability_carry.ask_live` at line 6399 and `verify_answer` are reached by no proof as written); `--score` with a
   stub scorer. The golden test must also compare every file written under the tmp root (`model-limits.json` via
   `local_unserved(persist=...)`, `stepped-off.json`, `answer-seen.json`, plan membership, quota kinds, the
   capability-carry store) and the exit code, not only stdout and `.proposed`. Pin `PYTHONHASHSEED=0` for the golden
   test and the live diff. Replace "S0 lists per phase which golden case reaches it" with a measurement: run the golden
   test under `coverage` once and record the unreached lines per future module. A branch that no case reaches gets a
   test before its code moves.
8. **The `state` singletons: the design understates the coupling.** Moving them to `state` breaks the import
   cycle but not the dependency. Data still flows upward through `state`: `eligible` (L4) reads
   `EVIDENCE`/`DERIVED_FLOOR` filled by `resolve_lane_rules` (L5); `measures` (L3) reads `BOOKED` filled by `plan_lane`
   (L8); `provider_headroom` (L5) reads `HEAD_COUNT` written by `one_head_per_provider`/`hold_head` (L6/L7). The layering test cannot see this. Write a writer → reader table for every singleton into `state.py`. `reset()`
   must restore *initial* values, not empty ones: `TOOLS_OPTIONAL_TIERS` starts non-empty (line 1077, from
   `lane_roles`). Hidden state the design omits: the function attribute `route_missing.said` (line 5454);
   `LOCAL_NUM_CTX, LOCAL_OUTPUT_RESERVE = _local_window()` (line 1433, reads the provider registry at import); the
   import-time env reads (`SLOW_ROUTES_FILE`, `PLAN_MEMBERSHIP_FILE`, `ANSWER_SEEN_FILE`, `POLICY`). All of them belong in `state` or `settings` behind accessors. The goal of passing them through `Run` should be
   stated as the end state.
9. **The shim needs an exit.** Add a final step that rewrites the roughly 30 names tests patch on the planner
   (`quota_rows`, `eligible`, `notify_warn`, `reliability_record`, ...) to patch the owner module. Add a ratchet
   test (as with `rigcore-legacy-ratchet.json`) so the count only falls, then delete the shim. A replacement
   deletes what it replaces.
10. **Batch the proofs (see the proof-budget memory).** S4-S8 are AST-checked pure moves. Ship them as two releases
    (L2-L3, then L4-L7), with the full live proof once per release, not five times. Spend the heavy proof
    (frozen-copy `--apply --write`, live `--adapt`) on S1, S9b and S10b, the steps that edit behaviour-bearing
    text.
11. **Freeze other planner edits during S3-S10.** Any concurrent edit to `model-plan` conflicts with a move commit.
    That is the problem being solved, and it is at its worst during the migration. State the freeze, or require
    other planner commits to be rebased through `rigcore-move-check`.

## Granularity (question 1)

Worth doing now, after S0+S1. Most of the anti-drift value is in S1/S12 and does not need the package at all.
23 modules of about 300 lines fits the owner's "small modules". Two changes are suggested:
- **Collapse the five phase modules into two:** `preview` (pool+check, read-only, about 500 lines) and `write`
  (assemble+commit+adapt, about 530). They have one caller, are 70-330 lines each and are never reused. The split
  then matches S10a/S10b exactly, and `cli` stays the one entry. Result: 20 modules, levels unchanged.
- **Check `report`'s level.** It sits at L3, but the agent-lane summary printer it is meant to hold (main
  6640-6662) sorts with `stable_key`, which lives in `ordering` (L6). Either move the printer up a level or
  pass it pre-sorted rows.

There is no case for a finer cut. `ordering` (700) is the only module near the ceiling.

## Optional suggestions

- `pkginstall.py`: factoring the generic half of `rig-core/install` is right (shared component). It touches 109's
  deploy tool for a 104 need, so ship it in its own commit, green on `test_rigcore_install*` plus one
  `rig-core/install --dry-run` on 109 before S2 uses it.
- In the new `sys.path` loop, "put every existing directory, in order" must not use `insert(0)` in a loop. That
  reverses the order. Today's loop inserts only one directory and breaks.
- Duplicate #7 is not purely mechanical. `str(name).split("-fb")[0]` (line 6922) differs from
  `plan_gate.lane_of` (`-fb\d+$`) for a name containing `-fb` that is not a link suffix. Accept this as a stated
  behaviour change and test it.
- Duplicate #12 changes `rating_of`/`role` signatures (callers pass `pol`). `model-widen` calls
  `planner.rating_of` without ever running `main()`, so the S11 rewrite must pass the policy itself.
- `Run` with 23 fields is a god object. That is acceptable as a migration step, but split it by phase (inputs, pool,
  plan) when S10 lands, not later.
- `/usr/local/lib/free-llm` is also where rigcore lives on 109. If `modelplan` is ever installed there, the conftest
  path-priority trap (`_reassert_rigcore_path_priority`) applies to it as well. Generalise that helper rather than
  copying it.

## Factual errors in the design

1. Section 3 #5 says model-plan's constants ignore env. `POLICY` honours `LITELLM_POLICY` (line 34). Only `CONFIG`
   (35) and `PLAN_LOCK` (5511) do not.
2. Section 1.2 says the singletons are "each cleared or filled by main()". In fact, nine are never cleared:
   `BOOKED`, `HEAD_COUNT`, `NO_HEADROOM`, `LANE_SUMMARY`, `WIDEN_NOTES`, `POLICY_CACHE`, `_PREVIOUS`, `_JSON_CACHE` and
   `_USAGE_CACHE`. Many are written outside `main`: `plan_lane`, `hold_head`, `one_head_per_provider`,
   `resolve_lane_rules`, `request_caps_on_deployments` and `widen_report`.
3. Section 1.2 names "two import-time loads". There are more: `_local_window()` (line 1433) and the
   `route_missing.said` state (line 5454).
4. Section 2.1 names a seven-module cycle including "`outputs`", but no such module is in the table.
5. Section 3 #12 says `POLICY_CACHE` is removed "in 2.1", but 2.1 moves it into `state`. Pick one.
6. `rig-core/install` is 508 lines, not 560.
7. The plan says "`rig/rigcore-move --source ...` with its own `moves.json`" works as-is. It does not (see
   required change 6).
8. Sections 4 S3 and 5 claim the 34 `load_model_plan` files are unchanged. This is false (see required change 3), and
   the count includes `conftest.py`: 33 test files.
9. Section 5 says the launcher of S3-S10 "needs no ordering" and that the two artifacts can be rolled back "in either
   order". Both are false (see required change 1).

## Riskiest step

S10b: the write path, `--adapt` every 5 minutes, and the refusal guards. Next comes S9b, the `chain_for`
rewrite, guarded only by fixture lanes. S1 is underrated: it combines behaviour-touching deduplication with
changes to the test redirection.
