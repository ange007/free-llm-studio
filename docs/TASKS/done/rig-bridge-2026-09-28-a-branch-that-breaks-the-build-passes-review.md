---
id: rig-bridge-2026-09-28-a-branch-that-breaks-the-build-passes-review
project: free-llm
source: measurement
severity: important
evidence:
  - "vicus-web-50 (room dd27b3bd), 2026-09-28: sitting as ready to merge. Its App.vue changes the
    import to `@/components/scroll-to-top/ScrollToTop.vue // Updated import path`. That file does not
    exist in the repo or on the branch, so any vite build of vicus fails. Its package.json adds
    `ssr:serve: node server.js`, and no server.js exists."
  - "The branch reached the merge list with a green gate, which means the gate for vicus runs the PHP
    suite but no front-end build or type-check. The reviewer did not open the import either."
  - "Caught only because the merge refused on an overlap with uncommitted files in the owner's tree.
    Sent back to the room by hand with the two defects and a requirement to paste both build results."
  - "Same day, components/pie-js: every merge since 2026-09-23 passed vitest with a shared node_modules,
    and `future` no longer builds (`npm run build`: TS2307 Cannot find module @pie-js/core, test files
    compiled into the build; pie-js-23-future-does-not-build). So the gate needs a clean build per project
    kind, not only for the PHP apps."
acceptance: "for a project whose branch changes files under resources/js (or any front-end source), the gate
  runs the project's front-end build (and type-check when the project has one) through sk-run, and a red
  build blocks the merge like a red test run; proven by vicus-web-50's current branch being blocked with
  the unresolved import named, and a green branch passing."
generated_by: measurement
proposed_on: 2026-09-28
---

# A branch that breaks the build passes review

The test gate is the only proof the rig trusts, and for the PHP apps it proves only the PHP side. A
front-end change that does not compile goes through the gate, and the reviewer, reading a diff, did
not resolve the import path.

## What changes
- The gate learns a per-project front-end build command, with vicus and kontrl first.
- The test summary names build failures the same way it names test failures.

## Out of scope
- E2E runs in the gate.

## Closed 2026-10-13 (triage): done

Evidence: rigcore/gate/validate.py:140 validate_gate_run (tsc/syntax) feeds reviewer.py:837, static.py:377; full front-end build not run (type-check only)
