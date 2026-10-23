---
id: rig-apphost-2026-10-23-proj-test-runs-an-app-whose-tree-has-a-package-json
project: free-llm
source: review
severity: major
status: done
resolved_on: 2026-10-23
outcome: "proj-test: an app with composer.json and package.json sends non-node suites (tests, phpunit) to sk-run; every node container gets /components, /libs, the nodedeps_ volumes and a component's siblings (neighbour_mounts). Measured on VM 105 with the changed script from a scratch path: proj-test kontrl typecheck PASS (30 s), proj-test kontrl unit PASS (608 tests, 77 s); 9 tests. Ships with rig-ship app-host-scripts (proj-test)"
depends_on: []
evidence:
  - "`proj-test kontrl tests --slot opk` -> REFUSED: unknown suite 'tests': /usr/local/bin/proj-test is_php_app() requires composer.json AND no package.json, so kontrl (both) is treated as a node project and its PHP suite cannot run through proj-test (the review ran sk-run `tests kontrl --in=<key>` directly)"
  - "`proj-test kontrl typecheck` fails with 3 errors in resources/js/src/store/companies.ts ('Cannot find module @foundation-types'): the slot mounts the tree at /work with no sibling libs/; the same vue-tsc in the canonical layout passes (rc=0)"
  - "`proj-test kontrl unit` fails: npm test runs `npm test --prefix ../components/vue-block-builder`, and the slot has no ../components"
acceptance: "proj-test runs kontrl's PHP suite (delegating to sk-run) and its node suites with libs/ and components/ mounted as siblings, so `proj-test kontrl typecheck` passes on master; the fix lives in the free-llm host scripts (proj-test/slotenv) and is noted here"
generated_by: review
proposed_on: 2026-10-23
priority: P1
estimate_h: 3
---

# Make the test slots able to test kontrl at all

The documented test route for kontrl refuses the PHP suite and runs the node suites in a layout where the
shared libs do not exist, so typecheck and unit are red for reasons unrelated to the code. Agents then
either skip tests or chase false failures.
