---
id: rig-bridge-2026-09-29-a-room-cannot-see-the-syntax-error-that-keeps-its-run-red
project: free-llm
source: measurement
severity: important
evidence:
  - "pie-js-12 (rooms d7f3fbf3, then 4be7d8c9), 2026-09-28: 4 review rounds and 2 automatic fix rounds,
    and the recorded run stayed 'red: Tests: 111 passed (111)'. The real state: 28 of 38 test files
    failed to load."
  - "One cause, measured 2026-09-29 by running `sk-run npm pie-js test --in=4be7d8c9...`:
    packages/core/src/history.ts:187 'Expected identifier but found end of file'. The room's commit
    d9be877 added serialize()/deserialize() to CommandLog and deleted the class's closing brace."
  - "Restoring the brace (59e1564, plus merging future at 02285ec) gave 38/38 files and 450/450 tests.
    That is a one-character fix the rooms never made, because their fix rounds were told 'red' and a
    passed count, not the first load error."
  - "4d9cae1 (archive: «fix: a merge conflicting only on a generated file resolves itself…») (the summary names test files that failed to load) postdates this run's record."
acceptance: "when a gate run has test files that failed to load, the fix round's message and the review
  bundle carry the first load error verbatim (file:line and message, for example `history.ts:187 Expected
  identifier but found end of file`), capped at ~20 lines; proven by a test on a captured vitest
  output and by the next room with a load error fixing it within its first fix round."
generated_by: measurement
proposed_on: 2026-09-29
---

# A room cannot see the syntax error that keeps its run red

The fix loop spends rounds on a run it cannot read. The summary line said everything passed except
that the run was red. The one line that mattered, the transform error, never reached the room or the
reviewer.

## Closed 2026-10-13 (triage): done

Evidence: same mechanism validate.py:140; actions/result.py:25,75 names files that failed to load; verbatim first error unconfirmed
