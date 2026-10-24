---
id: rig-apphost-2026-10-24-a-room-tree-borrows-a-node-modules-built-for-another-path
project: free-llm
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
