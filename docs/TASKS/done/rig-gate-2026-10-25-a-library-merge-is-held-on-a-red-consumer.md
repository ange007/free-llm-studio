---
id: rig-gate-2026-10-25-a-library-merge-is-held-on-a-red-consumer
project: free-llm-studio
source: analysis
severity: major
status: done
resolved_on: 2026-10-26
outcome: "rigcore.gate.consumers runs the consumers unit/type suites (php edge: tests) with the library tree mounted by sk-run suite --lib; merge_gate holds with code consumer; consumer_checks stays off until shipped. Not built: fix-round note, FIFO queue, person override, paired branch, exported base."
depends_on: []
evidence:
  - "docs/research/2026-10-14-library-changes-proven-on-consumers.md sections 2.1 to 3.9 and 7 (steps 4 to 13): the design of the gate half, reviewed once; steps 1 to 3 (tier-1 invariants, the room-side sentence, the call-time guard) are installed and the setting `consumer_checks` exists (off | shadow | on)"
  - "devtools-stacks/rig-core/rigcore/gate/tests.py:102 `gate_run` measures only the task's own projects, so a library change is never run on a consumer; the comment at its head says a shared edit is 'proven by its consumers'"
  - "devtools-stacks/rig-core/rigcore/merge/policy.py `merge_gate` has no step for a consumer: a library branch merges on its own suite alone"
  - "Room 7bdf6009 (foundation-i18n-15, 2026-10-12) spent 479 calls on an acceptance that named the consuming apps' e2e; the acceptance half is closed by the `consumer_proof` rule of `rigcore/common/taskready.py` (tests/test_library_acceptance_names_no_other_suite_2026_10_14.py), the gate half is not"
acceptance: "tests/test_consumer_gate.py::test_a_red_consumer_holds_a_library_merge passes: with `consumer_checks` on, `merge_gate` of a library branch whose diff has a runtime file holds with a named consumer failure, a docs-only or test-only diff and a stage-0 room are exempt, an unknown result (no map, override not effective) holds and is never green, and in `shadow` nothing is held and the verdict is only recorded on the goal record; the host verb is proven in a slot by the canary and the bundle-differs probe of design section 3.2 step 7."
generated_by: agent
proposed_on: 2026-10-25
estimate_h: 24
files: devtools-stacks/rig-core/rigcore/gate/tests.py, devtools-stacks/rig-core/rigcore/merge/policy.py, devtools-stacks/app-host-scripts/sk-run
---

# A library merge is held on a red consumer

The first half of `rig-dispatch-2026-10-14-a-library-task-asks-for-app-e2e-its-room-cannot-run` is done: the room is told it does not run consumers, a library
room cannot call another project's suite, and the readiness check refuses an acceptance that hands a library room another project's suite. What is not done
is what that acceptance now relies on: nothing runs the consumers. A library change merges on the library's own suite.

Why it was not built with the first half: running a consumer's suite is only worth anything when the consumer is run with the library taken from the
candidate branch. The consumers resolve the library through a bind mount of the canonical `libs` tree (a vite alias, a composer path repo), so a plain run
of the consumer's suite measures the old library. The design (docs/research/2026-10-14-library-changes-proven-on-consumers.md, section 3.2) exports the
candidate and the consumer's pinned base into a disposable compose project and reads the stack as data. That needs a new `sk-run` verb on the app host and a
step in `merge_gate`, in `rigcore/merge/policy.py`, which the first half did not touch.

## What changes

Steps 4 to 13 of the design's implementation plan, each committed alone: the machine-readable shared map with edge classes, the pure compose rewrite, the
gate decision and keys in `rigcore/gate/consumers.py`, the queue and job accounting, the person-recorded override, the fix-round note and shadow
bookkeeping, the host verb `sk-run consumer-check`, a shadow week, then `on`. The setting is the existing `consumer_checks`; the prompt text already
follows it (`prompts.consumers_rule`).

## Out of scope

The acceptance half (done), the room-side text and the call-time guard (installed), and `foundation-i18n-15`'s own file, which lives in the
`libs/@foundation` repository on VM 105: its acceptance clause is removed by hand once the gate runs (design section 6), or earlier by the owner.
