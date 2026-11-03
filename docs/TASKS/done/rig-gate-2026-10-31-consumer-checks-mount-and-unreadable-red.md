---
id: rig-gate-2026-10-31-consumer-checks-mount-and-unreadable-red
project: free-llm-studio
status: done
outcome: "2026-11-04, branch fix/consumer-checks-and-room-links. (1) consumers.judge_suite: a red run with no readable failing ids is UNVERIFIED (red_unreadable), RED only with readable ids the base lacks. (2) sk-run-verbs.sh lib_overlay_setup: a canonical library with no node_modules of its own gets its nodedeps_<name> volume mounted read-only (same lock rule). (3) shared-map-gen: a laravel skeleton with no artisan is kind template (listed, never checked). (4) read_consumer_map asks twice; an unreadable map is verdict_for's map_unread, not no_map. (5) each consumer suite keeps head and base {state, exit} under suites. RULES 2. Tests: tests/test_consumer_gate.py. consumer_checks stays shadow. Live steps for the owner: ship app-host-scripts (sk-run-verbs.sh) and host-scripts (shared-map-gen), run shared-map-gen once, restart the bridge; then one week of shadow before the decision. The serverkit image is not touched (the mount is in the host script). Not verified live: the efi-sibling case itself, and that the nodedeps_vue-edit-form-inputs volume holds what efi-sibling needs."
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
