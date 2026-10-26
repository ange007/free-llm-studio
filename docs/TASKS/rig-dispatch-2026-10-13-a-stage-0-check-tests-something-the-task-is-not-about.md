---
status: open
project: free-llm-studio
area: split / stage-0 check
filed: 2026-10-13
priority: P1
estimate_h: 0.5
triage: "Code and unit test shipped (f620c9e0 (archive: «stage 0: a measurement acceptance is checked by its own command…»), 09912c26 (archive: «split: each stage gets its own check, only the last carries the…»), f65449ee (archive: «tests: a measurement stage 0 is check_expect: measures»); test_stage0_measurement: command check not a test file, closed when it holds); the live next-measurement-task proof is not recorded (2026-10-18)"
---

# A stage-0 check tests something the task is not about

## Measured (2026-10-13)

`vicus-e2e-60` was a measurement task. Its acceptance: "the e2e suite measures 61 passed / 18 skipped". The split's stage 0 ("make the check") produced `tests/Feature/VicusE2e60TwentyEightRedAfterYesterdaysWorkTest.php`, a feature test that asserts 404 on an unknown URL so that it would be "red on purpose". The SPA catch-all correctly answers 200, so the test can never pass, and it measures nothing the task asks for.

- Rooms 94209042 and 1e1a45d4 ran 17 review rounds on it. The reviewers flipped between "change it to 200" and "the check is red", the arbiter dismissed the finding, and the ladder ended with the stage parked for the owner.
- The operator's real measurement (`e2e vicus` on master) gave 62 passed / 18 skipped, so the task had been done for days.

## Wanted

- The stage-0 rule: a check must exercise the acceptance itself. For a task whose acceptance is a measurement (suite counts, timings, a command's output), the check is that measurement command with its expected result, not a new unit test. The scout or split prompt and its validator must refuse a stage-0 test that names nothing from the acceptance.
- Before a stage-0 room starts, a measurement task whose acceptance already holds on the base is closed with the measured line, not dispatched.

## Acceptance

- Unit test: a measurement acceptance yields a command check, not a test file.
- Live: the next measurement task is closed or checked by its own measurement, with no invented red test.

## Audit 2026-10-26 (PARTLY)

Code and unit test shipped (f620c9e0, 09912c26, f65449ee; test_stage0_measurement). Remains the live check: the next measurement task closes or checks by its own measurement with no invented red test.
