---
id: rig-settings-2026-10-22-the-knobs-f13-left-and-the-core-empty-value-rule
project: free-llm-studio
source: audit
severity: low
priority: P3
estimate_h: 3
depends_on: []
evidence:
  - "Audit F13 steps 1-3 landed 2026-10-22: `config.TASK_ITERATIONS` owns the step budget (`now.STEP_BUDGET`, `split.MAX_ITER_CALLS` = 90%, `config.SECOND_CEILING_CALLS` default = 2x derive from it); `slotenv.slot_limits()` owns the slot idle TTL and cap (`rig-apphost-gc` no longer passes rig.conf in ahead of the registry); `rigconf.first_set` is the one rule of an empty setting value (`rigconf.get`, `slotenv.conf`, and `config._setting` for the environment alone, where the bridge container has no rigconf)."
  - "The core's `core/lib/env.py:72` (the separate free-llm-core repository) still lets an empty value win. It has to take the same rule in THAT repository (`first_set` in `lib/env.py`, empty is unset), then the pin moves (`rig/core-pin`). Not edited here: the rig repository holds only the pinned copy."
  - "Test memory is two decisions with one number each, not three: `RIG_TEST_MEMORY_MAX` is ONE run's cap (`rig-test-env` `DEFAULT_MEMORY_MAX` 4G; the example said 3G, fixed), `rig-test-cap` `RIG_TEST_CAP_HIGH` 4608M / `RIG_TEST_CAP_MAX` 5G is the whole `pct exec` cgroup, which holds every run at once. Nothing checks that one run's cap is below the cgroup's max; a rig.conf that sets RIG_TEST_MEMORY_MAX=6G is silently pointless."
  - "Other readers that let an empty value win and were not looked at: every `os.environ.get(name, default)` in host scripts and `rig-test-env`'s `_conf` fallback branch (`os.environ.get(name) or fallback`, already empty-is-unset) - grep `os.environ.get(\"[A-Z_]*\", ` over devtools-stacks/host-scripts and app-host-scripts for the rest."
acceptance: "(1) the core repository's `lib/env.py` reads an empty value as unset, and `core.pin` carries it; (2) `rig-test-env` refuses (or clamps with a notice) a `RIG_TEST_MEMORY_MAX` above `rig-test-cap`'s `RIG_TEST_CAP_MAX` default, with a test; (3) a grep-based test lists the host scripts that read a setting with `os.environ.get(name, default)` and fails on a new one that is not `rigconf.get` or `first_set`."
generated_by: the agent that folded F13
proposed_on: 2026-10-22
---

# The knobs F13 left, and the core's empty-value rule

F13's first three steps are done (see the evidence). The 6 h hold family is another workstream's, and language and quiet hours were left out on purpose. What remains is small:
the core repository's `lib/env.py` empty-value rule (a change in that repository), a check that one test run's memory cap sits below the host-wide cgroup cap, and a sweep for the
remaining `os.environ.get(name, default)` readers of rig settings.
