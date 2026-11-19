---
id: rig-apphost-2026-11-10-a-librarys-canonical-node-modules-that-drifted-from-its-lock-is-told
project: free-llm-studio
status: done
severity: moderate
source: measurement
generated_by: agent
proposed_on: 2026-11-10
estimate_h: 2
evidence:
  - "VM 105 2026-11-10: /opt/data/projects/components/vue-block-builder/node_modules/.package-lock.json dated 2026-09-02, no node_modules/@vitejs/plugin-vue; package.json:149 and package-lock.json:21 lock @vitejs/plugin-vue ^5.2.0 since bb13310 (2026-10-22, an owner commit: merge.finish.refresh_deps_after_merge sent no notice)"
  - "VM 105 2026-11-10: `sk-run suite kontrl unit` on the base: 1341 vue2 tests passed, then `failed to load config ... Cannot find package '@vitejs/plugin-vue'`, ---EXIT:1--- with no failing test named (63 consumer checks unverified 11-04..11-10)"
  - "`sk-run install vue-block-builder tree` (operator, 2026-11-10): added 46 packages, changed 29, then `package-lock.json was changed by npm and has been put back` (exit 3)"
  - "devtools-stacks/app-host-scripts/app-vendor-guard docstring: npm drift is package-lock.json against node_modules/.package-lock.json for application stacks only"
acceptance: "tests/test_app_vendor_guard_reads_library_locks.py shows `app-vendor-guard check` naming a library whose node_modules/.package-lock.json lacks a package its package-lock.json locks, and naming nothing for a library whose two locks agree or that keeps no node_modules."
check: "python -m pytest tests/test_app_vendor_guard_reads_library_locks.py"
files: devtools-stacks/app-host-scripts/app-vendor-guard
new_files: tests/test_app_vendor_guard_reads_library_locks.py
---

# A library's canonical node_modules that drifted from its lock is told, like an application's

Why: an application's node test run reads a library's CANONICAL node_modules when the checkout keeps one. sk-run's `app_lib_deps_setup`
mounts the library's `nodedeps_<name>` volume only where the checkout keeps none. vue-block-builder's canonical install was seven weeks
older than its lock. app-vendor-guard compares npm locks of applications only, and an owner commit that changes a library's package.json
gets no notice. kontrl's unit suite stopped at vue-block-builder's vue3 config for two weeks.

What changes: app-vendor-guard's DRIFT pass also reads every library under components/ and libs/ whose checkout keeps a node_modules of
its own. It compares package-lock.json against node_modules/.package-lock.json, the rule it applies to an application. A drift is told
once per lock with the repair command (`sk-run install <library> tree`); the guard never repairs it. Add the test named in `new_files`.

Out of scope: installing anything automatically; the nodedeps volumes (nodedeps.py keeps those fresh).

## Outcome (2026-11-10, installed 457933a7)

`app-vendor-guard` reads every library (`components/<name>`, `libs/<name>`) whose checkout keeps a node_modules with something in it, the way it reads an application:
package-lock.json against node_modules/.package-lock.json, npm kind only. `check [name]` lists it with the applications (`components/<name>`); the timer tells a
drift once per lock (`library_step`, state `libs`) with `sk-run install <library> tree` and repairs nothing. A library with no install of its own (read from its
volume, which `nodedeps` keeps fresh) says nothing. `sk-run install <library> tree` also writes `node_modules/.sk-lock-sha` on success, as the volume install does.
Test `tests/test_app_vendor_guard_reads_library_locks.py`. Live on VM 105 after the ship: `app-vendor-guard check` says `components/vue-block-builder` and
`components/pie-js` are in step with their locks, and names `libs/@foundation`: 9 packages differ (its install is from 2026-09-09, its lock changed 2026-10-22 in
607d273; @vue/compiler-sfc installed 2.7.16, locked 3.5.44); the owner was told once by the timer and nothing was repaired.
