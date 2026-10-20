---
id: rig-tests-2026-10-19-a-reviewer-test-fails-only-in-the-full-run
project: free-llm
source: operator
severity: minor
priority: P2
estimate_h: 1
depends_on: []
evidence:
  - "2026-10-19, two full runs (ship/hardening 88c105d5 (archive: «Merge branch 'fix/room-builder-test-pins-table' into ship/hardening»), then 3a2a103d (archive: «rig-hv-pull: pull the live line 'installed', not 'main'»)) each failed tests/test_reviewer_scope_and_one_verdict.py::test_1e1a45d4_a_dismissed_finding_re_worded_stays_dismissed. In the first run test_the_arbiter_and_the_repeat_counter_share_one_identity failed with it. Neither failure is in the baseline."
  - "The same file run narrowly passes 22/22, both on those branches and on plain installed. The failure depends on test order or on state another test leaves behind; the changes under test did not cause it."
  - "Each time, the operator has to prove by hand that it is not theirs before a ship. A flaky test teaches people to ignore the 'not in the baseline' line."
acceptance: "(1) Name the test that leaves the state behind (run the file after each candidate in one worker, or bisect with -p no:randomly and --forked). (2) Fix the leak at its source (restore the module, store or env it changes), not by marking the test flaky. (3) Three --full runs in a row with 0 failures outside the baseline from this file."
generated_by: operator
proposed_on: 2026-10-19
---

# A reviewer test fails only in the full run

`test_1e1a45d4_a_dismissed_finding_re_worded_stays_dismissed` fails in `--full` and passes on its own. Some earlier test leaves state behind that this one reads.
