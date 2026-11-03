---
id: rig-tests-2026-11-03-a-readiness-test-reads-the-live-settings-store
project: free-llm-studio
status: proposed
priority: P3
severity: minor
source: measurement
estimate_h: 0.5
files: tests/test_task_readiness_2026_10_23.py
check: rig/slot-test <slot> tests/test_task_readiness_2026_10_23.py
evidence:
  - "2026-11-03, slot s2s4 on CT 109: test_the_limit_is_a_registered_setting_and_the_dispatcher_reads_the_same_rule failed with split_above_hours() == 8.0 against the registered default 6; taskready.split_above_hours() reads the settings store through rigcore.common.settings.get, and the slot runs on the host whose store holds the owner's value."
acceptance: "tests/test_task_readiness_2026_10_23.py points rigcore.common.settings at an empty temporary store (the way other settings tests do) before asserting the default, so it passes whatever the host's store holds; it fails on CT 109 today and passes after the change."
---

# A readiness test reads the live settings store

The test asserts the registered default but calls `split_above_hours()` with no argument, which reads the host's settings store; on CT 109 the
owner's value (8) makes it red in every slot run, noise in every `--affected` baseline.
