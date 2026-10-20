---
id: rig-gate-2026-10-11-a-check-on-a-missing-file-reads-green-and-ok-is-given-without-a-run
project: free-llm
source: measurement
severity: important
depends_on: []
evidence:
  - "docs/research/2026-10-11-why-rooms-do-not-merge.md section 3: daa18ab8's check 'php artisan test tests/Feature/GlobalSettingsUsageTest.php' was recorded green (1 call) on a
    file that does not exist - a false green."
  - "7d26621a: the static reviewer approved four times while the head crashes base-state; its bundle said 'no run recorded' because
    the run was unmeasured, and an unmeasured run was not treated as a reason to withhold ok."
acceptance: "(1) A check whose named test file or filter matches no test is recorded as 'not measured', never green (test: a check on
  a missing file); (2) a review verdict ok on a head with no measured run is not an approval the merge gate accepts - the gate says
  which is missing (test)."
generated_by: operator
---

# A check on a missing file reads green, and ok is given without a run

Two gate defects found while measuring why rooms do not merge.

## Done 2026-10-11

- `gate/check.py` `check_gate_run`: a step that names a test file, spec or filter and ran no test (exit 0, no test report) is
  recorded `unmeasured`, never green. Test: `test_a_check_on_a_file_that_is_not_there_is_not_measured_never_green`.
- `merge/policy.py` `merge_allowed`: an `ok` review on a head with no measured run is refused, and the text says the run is
  what is missing and why (`test_unmeasured`). `review/brief.py` `check_result` tells the reviewer "the suite run is NOT
  measured ... do not answer ok on the diff alone" instead of "no run recorded". Test: `test_a_review_ok_without_a_measured_run_...`.
