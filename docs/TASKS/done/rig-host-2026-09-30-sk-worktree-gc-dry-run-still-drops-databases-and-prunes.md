---
id: rig-host-2026-09-30-sk-worktree-gc-dry-run-still-drops-databases-and-prunes
project: free-llm
source: measurement
severity: important
evidence:
  - "2026-09-29, prune-safety agent: `sk-worktree gc --dry-run` on VM 105 actually dropped
    vicus_test_decbf9ea and vicus_test_479478ed (gc_project step 1 runs `DROP DATABASE` with no
    SK_GC_DRY_RUN guard). Harmless that time (already-orphan test DBs), but a real action under a flag
    named --dry-run."
  - "Same gc under SK_GC_DRY_RUN also runs repair_pointers (rewrites .git/gitdir pointers), link_deps
    (creates node_modules symlinks), safe_worktree_prune (`git worktree remove --force`), unpin_orphans
    (`docker compose up -d --force-recreate`) and writes/removes $KEPT.new - none guarded. Only
    sweep_tree, the no-project tree sweep, the key-dir sweep, ensure_path_aliases and the $KEPT write
    honour the flag."
acceptance: "`sk-worktree gc --dry-run` performs no DROP DATABASE, no worktree removal, no pointer
  repair, no symlink, no container recreate and touches no file in the shared trees root, and prints
  what it would do; proven by tests/test_sk_worktree_gc_dry_run.py (docker/psql stub log has no DROP or
  recreate, a registration with a missing dir survives) failing on the pre-fix script and passing on the
  fix, and one live `gc --dry-run` on 105 with the databases listed before and after."
generated_by: measurement
proposed_on: 2026-09-30
---

# `sk-worktree gc --dry-run` still drops databases and prunes

Found while fixing rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees, which
named it out of scope. A dry run is the only safe way to read a destructive pass before the timer runs
it; it must be read-only end to end.

## Outcome (rig, 2026-09-30) - VERIFIED

Cause: in `gc`, only sweep_tree, the no-project tree sweep, the key-dir scaffolding sweep,
ensure_path_aliases and the $KEPT write honoured SK_GC_DRY_RUN. Unguarded and now guarded in
`devtools-stacks/app-host-scripts/sk-worktree` (`gc_project`, the `gc` case): `DROP DATABASE` (prints
"would remove a database without a tree"), `repair_pointers`, `link_deps`, `safe_worktree_prune`,
`unpin_orphans` (docker recreate), `rmdir` of empty key directories (found by the test), and the
`$KEPT.new` scratch file (now a mktemp path in a dry run). ROOT/CANON/STACKS became overridable
(`SK_ROOT`/`SK_CANON`/`SK_STACKS`, defaults unchanged) so the test can run the real script.
Tests: `tests/test_sk_worktree_gc_dry_run.py` - the fixed script logs no DROP/recreate to a stub docker,
a registration whose directory is gone survives, the trees root is byte-identical before/after; the
second test runs the pre-fix script (49441df (archive: «fix: never a bare git worktree prune in rig-worktree-gc/sk-worktree»)) and shows the DROP. Tier 1 green on 109 slot hostfix.
Live (VM 105): installed by `rig/.sk-worktree-gc-dry-run-is-read-only.py` (9 anchored hunks, backup
`.bak-sk-worktree-gc-dry-run-is-read-only`), md5 live == repo `c0739bee842abf02ecdaf4f703f55467`.
`sk-worktree gc --dry-run` printed "would remove a database without a tree: vicus_test_479478ed" and
the kontrl/vicus test-database lists were identical before and after the run.
