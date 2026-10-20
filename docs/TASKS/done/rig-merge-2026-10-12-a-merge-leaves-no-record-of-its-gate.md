---
id: rig-merge-2026-10-12-a-merge-leaves-no-record-of-its-gate
project: free-llm
source: measurement
severity: important
depends_on: []
evidence:
  - "kontrl room aa43442d (kontrl-tariff-34), 2026-09-29: validate_line 'validate: 8 ok, 1 FAIL (tests/Unit/Tariff/BenefitsFieldTest.php)', validate_ok False; test run red ('1 test file failed to load'); review 5 rounds, no approval; merge_ok False; merge_asked_key '9c7c334:no'."
  - "Yet kontrl master got merge commit d587cfa (author/committer 'agent <agent@local>', 2026-09-29 05:43 UTC, parents a48379d + 9c7c334) carrying a049dad with a PHP parse error. That broke every PHPUnit run in kontrl until the operator fixed it on 2026-10-12 (b8900ff). Four rooms on kontrl-e2e-61-s0 looped meanwhile."
  - "Update 2026-10-12: it was NOT a bypass. The merged attempt was room 16e641ba: a stale green run (head b877bdc, 09-27) was accepted for head 9c7c334, whose own run was unmeasured (tree gone), and validate refused all 9 files as missing and still counted as ok. Both holes are closed (fix/gate-php-and-broken-base, installed 2026-10-12). What remains is this task: the merge left no record of its path and gate state, and nothing cross-checks merges."
  - "review-server actions.log has no merge entry for aa43442d. The bridge log of that day is rotated. The merge path is not recorded anywhere."
acceptance: "(1) Every merge path (owner button, auto-merge, goal-watch, conflict resolver, any script) calls ONE merge function. It refuses when validate has a FAIL or the measured run is red or unmeasured. An owner overrule may pass a red or unmeasured run with an explicit reason, but never a validate FAIL (a syntax error). (2) Every merge writes one record (who or which path, head, gate state, reason) to the actions log and the goal record. (3) A nightly check compares merge commits on each project's base branch with those records and notifies on any merge with no record or a closed gate. (4) Tests: each path is refused on a validate FAIL; an overrule is recorded; the nightly check flags a synthetic unrecorded merge."
generated_by: operator
priority: P1
estimate_h: 3
triage: "Done by 6ee4a66d (archive: «fix: every merge leaves a record of its gate, and a nightly check…») (2026-10-13), earlier gate holes 464c2d7d (archive: «gate: layer for basebroken, validate re-looks after restoring the…»): see Triage close 2026-10-18 below (2026-10-18)"
status: done
---

# A merge leaves no record of its gate

The validator caught the syntax error and the gate stayed closed, but the branch was merged anyway. Nothing
recorded how. A merge path that skips the gate, and leaves no trace, is how a broken base reached master.

## Triage close (2026-10-18)

Closed against the installed line on 2026-10-18 after checking every acceptance item against the code and its test.

Delivered by 6ee4a66d (archive: «fix: every merge leaves a record of its gate, and a nightly check…») (2026-10-13), earlier gate holes 464c2d7d (archive: «gate: layer for basebroken, validate re-looks after restoring the…»).

One gate for git_finish_branch and apply_conflict_patch (merge/finish.py:441, merge/conflicts.py:459); finish.record_merge writes the ledger line and the goal record's merge_records (common/mergetruth.py:147); nightly devtools-stacks/host-scripts/merge-crosscheck(.service/.timer). Test: tests/test_a_merge_leaves_a_record_of_its_gate.py. Unverified from the repo: the timer is enabled on CT 109 (oh-provision:584 enables it).
