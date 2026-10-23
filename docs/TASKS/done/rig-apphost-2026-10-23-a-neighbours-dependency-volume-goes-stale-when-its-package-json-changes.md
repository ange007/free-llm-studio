---
id: rig-apphost-2026-10-23-a-neighbours-dependency-volume-goes-stale-when-its-package-json-changes
project: free-llm
source: measurement
severity: major
status: done
resolved_on: 2026-10-23
outcome: "nodedeps.py (app-host-scripts): one helper, ensure/refresh, that sk-run tool_mounts and proj-test _dep_volume_mounts both call before mounting a neighbour volume. The volume's .sk-lock-sha is compared with the lock's hash; stale or unrecorded means npm ci --ignore-scripts into a scratch volume, then copied over; a failure gives a NOTE, a 1 h backoff and never blocks the call. tests/test_neighbour_dep_volume_freshness.py (8) green. INSTALL PENDING: rig-ship app-host-scripts to VM 105 (nodedeps.py is new)."
depends_on: []
evidence:
  - "devtools-stacks/app-host-scripts/sk-run-tools.sh:476 mounts every neighbour package's nodedeps volume read-only (`-v $vol:/$root/$pkg/node_modules:ro`) with no check that the volume was installed from that neighbour's current lock file; the same holds for devtools-stacks/app-host-scripts/proj-test:269 (`_dep_volume_mounts`)"
  - "Measured 2026-10-23 on VM 105: the volume nodedeps_vue-edit-form-inputs was last written 2026-09-06 and holds @vitejs/plugin-vue but not @vitejs/plugin-vue2; the vue-edit-form-inputs release commit 0e8f811 (2026-10-23 10:16 UTC) added @vitejs/plugin-vue2 to that package's dependencies and its library build config"
  - "vue-block-builder's pretest:vue2 builds its vue-edit-form-inputs sibling; from 11:41:52 UTC goal-watch-run logged `base: components/vue-block-builder: the base is broken: Error: Cannot find module '@vitejs/plugin-vue2'` while vue-block-builder's own tree and its own volume nodedeps_vue-block-builder (written 11:18) both hold @vitejs/plugin-vue2 2.3.4"
  - "rig-autodispatch from 11:44 UTC: `components/vue-block-builder 14 task(s) skipped: its base is broken (Error: Cannot find module '@vitejs/plugin-vue2')` - a project the owner had just unpaused gets no room"
acceptance: "tests/test_neighbour_dep_volume_freshness.py::test_a_neighbour_volume_older_than_its_lock_is_refreshed_before_it_is_mounted fails before the change and passes after it (a neighbour whose package-lock.json hash differs from the hash recorded in its nodedeps volume is refreshed, or the run is refused with a sentence naming the neighbour and `sk-run refresh-deps <name>`, never mounted silently), and tests/test_proj_test_neighbours.py stays green."
check: "python3 -m pytest -q tests/test_neighbour_dep_volume_freshness.py tests/test_proj_test_neighbours.py"
generated_by: agent
proposed_on: 2026-10-23
estimate_h: 4
files: devtools-stacks/app-host-scripts/sk-run-tools.sh, devtools-stacks/app-host-scripts/proj-test, tests/test_neighbour_dep_volume_freshness.py
---

# A neighbour's dependency volume is refreshed (or refused) when its lock file changed, not mounted stale

A component's suite builds its siblings with the siblings' own `node_modules`, which sk-run and proj-test take from the
`nodedeps_<name>` docker volumes, read-only. Nothing compares such a volume with the sibling's current lock file, so a sibling
that gains a dependency breaks every suite that builds it (evidence 2-3), and the rig then calls the dependent project's base
broken and stops dispatching there (evidence 4). The fix belongs where the volume is mounted, not in the projects.

## What changes

1. `tests/test_neighbour_dep_volume_freshness.py` (new): build a fake projects root with two components, a volume record whose
   lock hash differs from the neighbour's `package-lock.json`, and assert the mount decision refreshes or refuses as the acceptance says;
   a second test: a matching hash is mounted as today.
2. `devtools-stacks/app-host-scripts/sk-run-tools.sh` `tool_mounts` (the neighbour branch near line 476): before mounting a neighbour's
   volume, compare the neighbour's lock hash with the one the volume was installed from (sk-run already records a provider hash for the
   target's own volume - reuse that record, `lock_sha`); on a mismatch run the neighbour's `refresh-deps` once, or refuse with the sentence.
3. `devtools-stacks/app-host-scripts/proj-test` `_dep_volume_mounts`: the same rule through the same record, so the two runners agree.

## How to verify

`python3 -m pytest -q tests/test_neighbour_dep_volume_freshness.py tests/test_proj_test_neighbours.py` on CT 109 (tests run only in
the rig's slots): the new tests fail before the change and pass after; the old file stays green.

## Out of scope

The base-broken hold itself (it read the measurement correctly), the projects' own package files, refreshing volumes on a timer.
