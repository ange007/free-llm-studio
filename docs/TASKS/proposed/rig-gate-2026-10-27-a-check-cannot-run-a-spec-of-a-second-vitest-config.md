---
id: rig-gate-2026-10-27-a-check-cannot-run-a-spec-of-a-second-vitest-config
project: free-llm-studio
source: measurement
severity: moderate
estimate_h: 3
depends_on: []
evidence:
  - "components/vue-edit-form-inputs has two vitest configs: tests/vitest/vitest.config.vue3.ts (collects unit/** and integration/vue3/**) and tests/vitest/vitest.config.vue2.ts (collects unit/core, unit/composables, unit/builders, integration/vue2/**); its package.json runs them as test:vue3 and test:vue2"
  - "operator dry runs of split.validate_plan on CT 109, 2026-10-27: a stage check `npx vitest run tests/vitest/integration/vue2/text-native-adapter.spec.ts` is refused 'its check runs a test that is never collected ... (tests/vitest/vitest.config.vue3.ts)'; `npx vitest run --config tests/vitest/vitest.config.vue2.ts <spec>` is refused 'check is not runnable (unsupported vitest argument --config)'; `npm run test:vue2` is green on the base, so it proves nothing"
  - "so efi-tests-vue2-adapters-untested (room 5c91621b, 396 actions, nothing changed) cannot be cut into stages the rig can measure; the operator held it with a blocked_on naming this task"
acceptance: "tests/test_check_names_a_second_vitest_config_2026_10_27.py shows a check `npx vitest run --config tests/vitest/vitest.config.vue2.ts tests/vitest/integration/vue2/x.spec.ts` is runnable (`measure.unmeasurable` returns nothing for it), is collected by that config (`collected.collected_by_runner` reads the named config's include) and plans to the runner with that config; it fails before and passes after."
files: devtools-stacks/rig-core/rigcore/common/measure.py, devtools-stacks/rig-core/rigcore/common/collected.py, tests/test_check_names_a_second_vitest_config_2026_10_27.py
generated_by: agent
proposed_on: 2026-10-27
---

# A task check cannot run a spec of a project's second vitest config

Let a vitest check name its config with `--config <path>` (one argument, a path inside the project), and let the collection check read that
config's include instead of the default one. The planner (`plan.plan_check`) and sk-run must pass the config on. Filed by hand: the panel's
door (`task_propose`) refused every write on 2026-10-27 because the canonical free-llm-studio tree on CT 109 was dirty.

## Out of scope

Other vitest arguments.
