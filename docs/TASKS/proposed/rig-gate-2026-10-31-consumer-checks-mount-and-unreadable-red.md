---
id: rig-gate-2026-10-31-consumer-checks-mount-and-unreadable-red
project: free-llm-studio
status: proposed
priority: P1
evidence:
  - "Shadow read 2026-10-31: 180 goal records carry consumer_checks - 93 exempt, 41 red, 46 unverified (the register's per-library count doubled these); no record is green for a library with a runnable consumer."
  - "Red 41/41 = components/vue-edit-form-inputs x kontrl unit. Measured through serverkit /consumer-suite with a vef worktree (5c91621b) mounted: kontrl's npm test stops in efi-sibling (the message says the mounted library directory has neither node_modules nor a built output directory), exit 1, no failing test id; judge_suite (gate/consumers.py) makes an unreadable red RED. The same 41 heads were green on kontrl typecheck and vicus unit+typecheck."
  - "Unverified: the map lists foundation/source/template-project and libs/@foundation/template-project as application consumers; they are not serverkit apps ('serverkit не відповів') - every vbb record; 21 records 'map does not know' a library the map lists (intermittent read_consumer_map failure); 5 conflicts; 4 'no tree'."
  - "Separate: kontrl unit is red on its canonical base on docs-project-map.spec.ts (PROJECT-MAP '## Examples')."
acceptance: "(1) judge_suite: a red run with no readable failing ids is UNVERIFIED with the reason, RED only with readable ids the base lacks; (2) a mounted library tree carries the canonical library's node_modules (or a built output) so kontrl unit with a vef tree runs kontrl's own tests; (3) template-project edges are classified template in shared-map-gen and are not checked (listed only); (4) read_consumer_map's unreadable answer is its own state, retried once, never 'map does not know'; (5) the record keeps base and head result per consumer suite; tests for 1-4 via rig/slot-test; then one week of shadow before the decision."
---

# consumer_checks: the mounted library has no node_modules, and an unreadable red counts as red

Every red in the shadow is the mechanism's own failure; switched on, the hold would block every vue-edit-form-inputs merge. Fix the five
points of the acceptance (owners: rigcore/gate/consumers.py, sk-run's lib mount, shared-map-gen), then extend the shadow a week and decide.
