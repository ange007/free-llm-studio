---
id: rig-apphost-2026-10-24-a-room-tree-borrows-a-node-modules-built-for-another-path
project: free-llm-studio
source: operator
severity: major
priority: P2
estimate_h: 3
depends_on: []
evidence:
  - "2026-10-24, VM 105: every vue-block-builder room tree (46942525, 1e1b0012, 04b1243c, e944f196) has `node_modules/pinia3/node_modules/vue -> /work/node_modules/vue3` and the same for `vuedraggable3`: absolute links `scripts/setup-dual-vue.mjs` wrote during a proj-test install (slot at /work). `sk-run install --in=<key>` seeds the tree from `/var/lib/rig-cache/node_modules/<lock sha>` (`slotenv nm-get`, keyed by the lock only); 2 of 9 cache entries (dadaafce..., b8b1c342...) carry such links. Under sk-run the tree is mounted at /components/vue-block-builder, where /work does not exist."
  - "2026-10-24: vbb's `pretest:vue2` (`scripts/efi-sibling.mjs`) runs `npm --prefix ../vue-edit-form-inputs run build:lib` when the sibling has `.bin/vite`; under sk-run that sibling is the CANONICAL `components/vue-edit-form-inputs` (rw /components mount, `nodedeps_vue-edit-form-inputs` gives it vite), and its `vite.config.lib.ts` has `emptyOutDir: true` - every vbb gate run empties and rebuilds the dist/ every concurrent vbb run reads. proj-test mounts siblings rw for the same reason."
  - "Gate runs of 46942525 (07:50) and 3d026c6b (01:55, 02:32): `Tests: 285 passed (285) · 65/66 test files failed to load`; the same tree passed under proj-test. The reason line was not kept then (it is now: `result.excerpt`), so which of the two it was is not proven; a test fixture of vbb (`vitest-15b65f2a-event-00634.txt`) shows `Failed to resolve import \"vue-demi\" from \"../vue-edit-form-inputs/src/...\"`."
acceptance: "(1) A node_modules is published to / taken from the slotenv cache only when it holds no absolute symlink (nm_cache_put refuses one, nm_cache_get treats an entry with one as a miss and removes it), with a test; the two bad entries are gone. (2) A package's pretest that builds a sibling never writes the canonical sibling tree while other runs read it: either the run gets its own copy of the sibling dist (tmpfs or a per-run overlay), or the build is serialised under a lock all readers take; measured by two concurrent vbb `npm test` runs on VM 105, both loading every file. (3) The next gate run that reports most files not loading names its reason in `test_fail_excerpt`; the operator records it here."
generated_by: operator
proposed_on: 2026-10-24
---

# A room tree borrows a node_modules built for another path, and a pretest rewrites a shared sibling

Two shared-state hazards in how a package's suite runs on the app host, found while looking for why vue-block-builder rooms got
"66 test files failed to load" from the gate while the same tree passed under proj-test. The gate now keeps the reason and measures such a
run once more (`gate.tests._suite_run`); this task removes the hazards themselves.

## Status 2026-10-25 (part 1 done in code; parts 2 and 3 wait on the project and the operator)

1. `devtools-stacks/app-host-scripts/slotenv.py`: `dep_cache_commit` (the one publisher behind `nm_cache_put`, proj-test and sk-run's
   `cache nm-put`) refuses a node_modules holding an absolute symlink (`RuntimeError: not cached: pinia3/node_modules/vue ->
   /work/node_modules/vue3 is an absolute link ...`; proj-test prints it as "cache publish skipped", sk-run drops it), and
   `dep_cache_get` (behind `nm_cache_get` and `cache nm-get`) treats an entry with one as a miss and removes it. Relative links stay.
   Only node_modules is checked (`COPIED_KINDS`): a composer vendor is mounted where it was installed. A committed entry carries
   `no-absolute-links` as its marker's 4th line, so a get walks only the entries from before (a scandir walk: 1.0-2.6 s on the
   largest entries on VM 105). Tests in tests/test_slotenv.py (`TestNodeModulesCache`): refused publish, relative links published,
   an old bad entry is a miss and removed while an old clean one hits, a composer vendor not checked.
   Measured read-only on VM 105 2026-10-25: 9 node_modules entries, 2 with absolute links (`dadaafce...`, last used 2026-10-24 20:56,
   and `b8b1c342...`, 20:22; each `pinia3/node_modules/vue` and `vuedraggable3/node_modules/vue -> /work/node_modules/vue3`);
   4 composer entries, none. After install, the next `nm-get`/proj-test for those two locks removes them and installs afresh; nobody
   deleted them by hand. Until vbb's script is fixed (2a) vue-block-builder is never cached: each install runs npm ci.
2. Both remaining hazards are the project's own scripts; two vue-block-builder tasks were written and passed the panel's readiness
   check as a dry run (`/api/dash/add-task`, `strict`, `dry_run`: ready, no findings) but were NOT submitted - a real submission
   commits into the project's canonical tree, which this pass could not change. The request bodies are in
   `docs/TASKS/evidence/rig-apphost-2026-10-24-a-room-tree-borrows-a-node-modules-built-for-another-path/` (set `dry_run` false and post them):
   a. `vbb-task-relative-vue-links.json`: `scripts/setup-dual-vue.mjs` links pinia3/vuedraggable3's `vue` by a relative path and
      replaces a dangling link (today `fs.existsSync` is false for one, so a re-run throws EEXIST).
   b. `vbb-task-efi-build-out-of-the-shared-dist.json`: `scripts/efi-sibling.mjs` builds the sibling into a directory of vbb
      instead of running the sibling's `build:lib` (whose vue3 pass empties the whole shared `dist/`), and the vitest alias reads it.
   The measurement of acceptance (2) - two concurrent vbb `npm test` runs on VM 105, both loading every file - follows 2b.
3. Still the operator's: the next gate run that reports most files not loading, its `test_fail_excerpt` reason recorded here.

## Status 2026-10-25 (toolchain packs s6, D6)



proj-test no longer mounts a slot at /work: its node runner (`packnode.py`) puts the slot at the project's own path - /components/<name>,

/libs/<name>, /app - the paths sk-run's containers use, so a node_modules either runner installs carries links that resolve in the other.

Part 2 (a pretest that rebuilds the canonical sibling in place) is design question Q4: still open here, the owner keeps the read-write

neighbour mounts until this task does it.
