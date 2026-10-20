---
id: rig-gate-2026-10-12-how-a049dad-merged-with-a-parse-error
project: free-llm
source: measurement
severity: major
status: done
resolved_on: 2026-10-12
outcome: "three gate reads that fell open on what they could not see now fail closed; regression tests carry the exact 16e641ba record shape"
evidence:
  - "kontrl d587cfa (2026-09-29 05:43 UTC) merged branch task/kontrl-kontrl-tariff-34-benefits-no-16e641ba at head 9c7c334 (parents a48379d, 9c7c334); the Outcome section of the closed task reads `tests: kontrl: Tests: 432 passed (1254 assertions)`, `review: ok`."
  - "room 16e641ba's record (oh-telegram /data/run-snapshots/16e641ba-*.goal.json.gone): test_green true with test_head b877bdc (a run of 2026-09-27), test_unmeasured for head 9c7c334 `DENIED: worktree ... does not exist`, validate_head a049dad with `validate: 0 ok | 9 не перевірено` and validate_ok true (every file REFUSED `no such file in the tree`)."
  - "the sibling record aa43442d of the same task shows the real answers at head 9c7c334: validate FAIL `tests/Unit/Tariff/BenefitsFieldTest.php:96: Parse error` and a test run that crashed (`PHPUnit\\TextUI\\Application->buildTestSuite`, no summary)."
---

# Cause

The merge went through `merge_allowed` with no gate saying no, because three reads treated "could not look" as "all fine":

1. `validate_gate_run`: when the room's tree was already released, `validate_code` refused every file (`no such file in the
   tree`). REFUSED never flips `ok` (deliberately: a checker that could not try is not a defect), so zero files checked read as
   `validate_ok` true - and the parse error in a changed TEST file was never seen.
2. `run_still_valid`: the green run belonged to an older head. When the head could not be read, or the changed-files answer
   came back empty from a failed command, the function answered "valid" - "always in favour of nothing changed" (its own
   comment names the same trap for paths with spaces).
3. The only run that WAS measured on the merged head (PHPUnit exit 255, no summary) was recorded `test_unmeasured` and left the
   older `test_green` in place, so nothing red or unmeasured replaced the stale green.

# Change

- `validate_gate_run`: every file refused as `no such file in the tree` is "not measured" (`validate_ok` None,
  `validate_unchecked`, never cached); it first restores the released tree and looks once more; `validate_gate` refuses a merge
  on it until the files are really checked. A refusal for another reason stays non-blocking. `php -l` already covers changed
  test files (the live FAIL above proves it); the hole was only the unseen case.
- `run_still_valid` fails closed: an unreadable head, or a diff command that did not end with git's own marker, is "not valid"
  (the diff is read from the canonical repository by sha, not through a tree that may be gone).
- A crashed run (exit 255, no summary) is never green: `gate_run` records it unmeasured, and `test_green` of an older head is
  rejected by (2).
- tests/test_gate_runner_by_manifest_and_a_broken_base.py::test_a_run_that_cannot_be_compared_with_the_head_is_not_valid,
  test_a_validate_that_saw_no_file_is_not_ok, test_a_phpunit_crash_with_exit_255_is_never_a_green_run_of_an_application use the
  16e641ba record shape. tests/test_changed_files_gate.py::test_validate_refused_is_not_measured_not_a_fail changed its
  expectation (all-refused is no longer ok).

# Not proven

The live log of 05:43 is gone (container recreated), so which of (1)/(2) decided on the day cannot be read back; (1) is recorded
on the room's record and (2) is the only reading under which a run of 09-27 vouches for a 09-29 head. Both are closed.
