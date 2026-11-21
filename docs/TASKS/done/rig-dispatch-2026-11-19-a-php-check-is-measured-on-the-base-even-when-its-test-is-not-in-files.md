---
id: rig-dispatch-2026-11-19-a-php-check-is-measured-on-the-base-even-when-its-test-is-not-in-files
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "Implemented by the deploy commit 565489a1 (2026-11-19), whose message did not name the task: measure.specs_of and checkplan spec_path find the php test by its path; tests/test_base_class_finds_the_check_test_by_its_path.py. Closed by the 2026-11-21 triage."
source: review
severity: major
evidence:
  - "Command run read-only on the rig host in devtools-stacks/rig-core: python3 -c \"import os.path as p, rigcore.common.measure as m; t=p.join('tests','Feature','KontrlE2e61SixFeatureSpecsRedTest.php'); e=p.join('tests','e2e','map-picker.spec.ts'); c='php artisan test '+t; print(m.base_class(c, [e], lambda x: True, 'split')); print(m.base_class(c, [e,t], lambda x: True, 'split'))\" prints 'unknown' and then 'existing'. The same check is classed differently only by whether the php test is listed in files:."
  - "devtools-stacks/rig-core/rigcore/common/measure.py:238-239 - for a phpunit or artisan check the test file is found only as a stem match against the task's files: list; devtools-stacks/rig-core/rigcore/common/measure.py:266 returns CLASS_UNKNOWN when nothing is named."
  - "devtools-stacks/rig-core/rigcore/onbase.py:430-431 - for CLASS_UNKNOWN dispatch_verdict returns ('', '', '') at once: nothing is run on the base, no check_green_on_base hold."
  - "Task kontrl-e2e-61 stage s3: its files: is one e2e spec, its check: is that php test, and the test body is a single markTestSkipped (a skipped run exits 0 and proves nothing). The rig dispatched the stage 13 times between 2026-11-15 and 2026-11-19 (actions log, grep -a 'dispatch kontrl/kontrl' with the stage id)."
acceptance: "tests/test_base_class_finds_the_check_test_by_its_path.py (new) passes and fails before the change: base_class for 'php artisan test tests/Feature/XTest.php' with files: naming only an unrelated e2e spec and an exists() that is true for the php file returns 'existing' (and 'creates' when exists() is false for it), the same as when the php file is listed in files:; specs_of returns the php path; and onbase.dispatch_verdict with a fake runner that reports a green exit for that check returns the check_green_on_base code, while a fake run whose report counts no executed test (all skipped) returns check_base_unmeasured."
generated_by: agent
proposed_on: 2026-11-19
files: devtools-stacks/rig-core/rigcore/common/measure.py, devtools-stacks/rig-core/rigcore/common/checkplan.py, devtools-stacks/rig-core/rigcore/onbase.py
new_files: tests/test_base_class_finds_the_check_test_by_its_path.py
estimate_h: 4
assumptions:
  - "plan_check keeps only the test's base name as the phpunit filter (devtools-stacks/rig-core/rigcore/common/checkplan.py:61), so the path is lost -> carry the original path in the step (a new key such as spec_path) so specs_of can return it without changing what sk-run receives."
  - "How a skipped phpunit run is recognised -> read the run's own report counts (the shape _result.shape already reads for 'reported') rather than a language-specific string; if the runner output has no count of skipped tests, say so in the notes and hold only the green case."
---

# A php check is measured on the base even when its test is not in files

## What it is / what it should become

The dispatcher holds a task whose check is already green on the base (`check_green_on_base`). For a php check the rig finds the check's test file only when the task also lists it in `files:`. kontrl-e2e-61 stage s3 lists one e2e spec and checks with a php test that is only a skip, so the rig could not tell that the check was an existing test, never measured it on the base and sent room after room at it. Reproduced above: the verdict flips from `unknown` to `existing` just by adding the php file to `files:`.

The check's own path should be enough. A php check that names an existing test is classed `existing`, so it is measured on the base; a run that reports no executed test (all skipped) is `unmeasured`, not a pass.

## How to check it is done

`python3 -m pytest tests/test_base_class_finds_the_check_test_by_its_path.py` passes and fails on the base. Then, with the room's notes, run the command of the first evidence line again: both lines must print `existing`.

## Boundaries

No change to vitest or playwright classing, to the readiness door (`taskready`), or to how rooms run checks. Do not edit the kontrl project's task files or its skipped test; the redo of that stage is a separate decision.
