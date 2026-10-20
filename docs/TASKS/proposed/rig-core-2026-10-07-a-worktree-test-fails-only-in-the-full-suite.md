---
severity: minor
priority: P2
estimate_h: 1.5
triage: "2026-10-19: cause found and fixed on 2026-10-07 (4ccb3c43 (archive: «test: a function-level import conftest met the tier2 conftest in the…»)): a function-level import conftest in tests/test_task_branches.py::test_release_worktree_recovers_a_link_that_does_not_point_back met tests/tier2/conftest.py in a full run; the import was removed. Open: the second acceptance clause (the full tier 1 + tier 2 run green 3 times in a row) has no record - awaiting live proof (rig/slot-test <slot> --full three times, operator)"
---

# A worktree test fails only in the full suite

`tests/test_task_branches.py::test_release_worktree_recovers_a_link_that_does_not_point_back` failed once in a full
tier 1 + tier 2 run in a 109 slot (branch integ-stores, 2026-10-07: 1 failed, 3913 passed). The same file alone passed
3 runs out of 3 in a fresh slot. A flaky test teaches people to ignore red, and the integration of the store waves
relies on a green suite.

## Acceptance
- The cause is found: shared state between tests (cwd, env, a git config, a tmp path or a module global left by an
  earlier test), or timing.
- The test is isolated from that cause, and the full tier 1 + tier 2 run is green 3 times in a row.
