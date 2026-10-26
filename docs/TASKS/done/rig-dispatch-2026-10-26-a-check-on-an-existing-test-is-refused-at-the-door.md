---
id: rig-dispatch-2026-10-26-a-check-on-an-existing-test-is-refused-at-the-door
project: free-llm
source: measurement
severity: major
evidence:
- 'task-parks.json, kind check_green_on_base: vbb-editor-responsive-remap-hits-custom-bucket (at 2026-10-23 00:12, generated_by review, check `npx vitest run src/__tests__/unit/core/responsive-setters.spec.ts`, "(extend)"), pie-js-text-styles-weight-spacing-effects-s2-text-object-style-props (10-24 00:52, split, check packages/plugin-text/src/text-styles.test.ts), efi-api-options-shadowed-and-untyped-s1-typed-composable (10-25 15:04, split, check tests/vitest/unit/composables/useEditFormInputs.spec.ts) - each an existing file on its base; the operator rewrote all three checks to new spec files on 2026-10-26 17:19-17:20'
- 'components/vue-edit-form-inputs: vitest.config.ts is `export { default } from ''./tests/vitest/vitest.config.vue3''`; that file sets `root: path.resolve(__dirname)` and `include: [debug-test.ts, unit/**/*.{test,spec}.{js,ts}, integration/vue3/**/*.{test,spec}.{js,ts}]`. efi-validation-errors-on-mount and efi-a11y-control-attributes check `tests/vitest/<id>.spec.ts`, which that include never collects; `collected.collected_by_runner` answered (True, "") for both (live, CT 109, 2026-10-26)'
- 'devtools-stacks/rig-core/rigcore/common/taskready.py check_ready (installed 0752476e) had no rule on the `check:` line beyond `names_a_check`; split.validate_plan accepted a stage check whose spec is an existing file in `files` (`_spec_file_problems` only asks that it exists)'
acceptance: check_ready refuses (check_on_base) a check: whose test files all exist in the tree unless check_expect is red, and (check_not_collected) a check: test file the runner does not collect; split.validate_plan refuses a stage measured by an existing test unless the stage says check_expect red; collected follows a re-exported vitest config and its root; proven by tests/test_a_check_on_an_existing_test_is_not_ready_2026_10_26.py (fails on 0752476e, passes after).
generated_by: agent
proposed_on: 2026-10-26
touches: [rigcore/common/taskready.py, rigcore/common/measure.py, rigcore/common/collected.py, rigcore/split.py, rigcore/i18n/en.json, rigcore/i18n/uk.json]
---

# A check on an existing test is refused at the door

## Why
The dispatcher measures a `check:` that runs only existing test files on the base and parks the task when it is green there
(`onbase.dispatch_verdict`, `check_green_on_base`). Nothing before that said so: 3 of 11 parked owner cards on 2026-10-26 sat 33-89 h for it, two of
them written by the splitter (evidence 1). Two more tasks named a test path the project's runner never collects, and the rig's own collector
could not see it (evidence 2).

## What changed
- `measure.existing_on_base(cmd, files, exists, expect)`: the static half of the dispatcher's rule (`base_class` `existing`), skipped when
  `check_expect` is `red`, `runs` or `measures`. One reading for both doors below.
- `taskready.check_ready`: `check_on_base` (refusal) and `check_not_collected` (refusal, from `collected.collected_by_runner`), worded in
  `panel.taskready.*` en and uk. The way out is a new test file, or `check_expect: red` (the existing field; documented in the rig-task-writing
  skill's field table) when that test fails on the base now.
- `split.validate_plan`: the same rule per stage (a stage may say `"check_expect":"red"`; any other value is refused); the prompt says it; a stage
  the mechanical repair points at an existing test of the whole task's (red) check is marked `check_expect: red`.
- `collected`: a vitest config that re-exports another (`export { default } from './x'`) is read as the one it names, and its `root:`
  (`path.resolve(__dirname[, 'x'])`, or a string) is where `include` is resolved.
- The dispatcher's base measurement and park stay as the backstop.

## Outcome (2026-10-26)
Branch `rig-fixes-1026`, commit "readiness and splitter refuse a check on an existing or never-collected test". New tests 9/9 green on CT 109,
6 fail against 0752476e (the three that pass on both: a red-declared check, a new collected spec, a task with no `check:`). Three existing tests changed with the rule: test_task_split (an existing spec is now refused unless red),
test_role_contracts_split `_stages` (kontrl-e2e-61's fix-a-red-spec stages say `check_expect: red`), test_task_readiness (the catalogue may carry
`{why}`). Not shipped.
