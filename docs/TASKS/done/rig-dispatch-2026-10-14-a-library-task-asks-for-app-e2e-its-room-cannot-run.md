---
id: rig-dispatch-2026-10-14-a-library-task-asks-for-app-e2e-its-room-cannot-run
project: free-llm
source: operator-audit
severity: major
status: done
resolved_on: 2026-10-25
outcome: "PARTLY: acceptance (1) and (3) done - the readiness check refuses a library task whose acceptance asks for another project's suite (consumer_proof), and the tool/app invariant test already existed; (2) the gate run of consumers and (4) foundation-i18n-15 (a file in libs/@foundation on VM 105) are not done: they need the sk-run consumer-check verb and a merge/policy.py step, filed as rig-gate-2026-10-25-a-library-merge-is-held-on-a-red-consumer."
depends_on: []
evidence:
  - "libs/@foundation foundation-i18n-15 acceptance: '... both apps' full e2e green (vicus baseline 61 passed / 18 skipped, kontrl its own) ...'. Its own assumptions say 'bundle/e2e verification happens in the app repositories, not this foundation unit test', and its check is a vitest unit spec."
  - "Room 0c453112 (2026-10-11 07:12) called run_e2e(app=vicus). Room 7bdf6009 (2026-10-12 11:38) said in its thought: 'The task DONE WHEN criteria requires ... both apps' full e2e green ... Let me run the e2e tests for vicus' and called run_e2e. Both got \"Tool 'run_e2e' not found\": the `lib` worker profile (etc-openhands/worker-tool-profiles.json) has no run_e2e by design. 7bdf6009 then tried run_npm_script(app=vicus, script=e2e)."
  - "These rooms did not invent a tool. They obeyed an acceptance line that names a proof only the consuming apps can give. 7bdf6009 spent 479 calls. The task stayed open and was later scouted as 'blocked - waiting for a person to settle the contradiction in the task file'."
acceptance: "(1) The split or scout never gives a library room an acceptance whose proof is another project's suite: that part moves to a consumer-check the rig runs itself, not the room. The shared-code map (shared-map-gen) says which apps import the library. (2) The gate for a library task runs the named consumers' suites (e2e queued through sk-run like any e2e) on the merge candidate, and holds the merge on a red consumer. (3) The room's DONE WHEN lists only calls its profile has; a test asserts that every tool named in any DONE WHEN, step or acceptance-derived instruction is in the room's profile. (4) foundation-i18n-15 is re-scoped this way and either merges or is refused with a named consumer failure."
generated_by: operator-audit
---

A shared library's change has to be proven in the apps that use it. That proof belongs to the rig's gate, which can
run every consumer's suite. The library's room cannot. Today the acceptance hands it to the room, and the room has no
tool for it.
