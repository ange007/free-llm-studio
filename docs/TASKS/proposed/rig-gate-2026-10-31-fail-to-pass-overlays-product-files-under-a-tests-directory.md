---
id: rig-gate-2026-10-31-fail-to-pass-overlays-product-files-under-a-tests-directory
project: free-llm-studio
status: proposed
priority: P2
evidence:
  - "5b803737 (vbb playground s1-s1): 'green, but the new test also passes on the unchanged code'; gate/base.py overlays every ADDED file with rounds.is_test_path, which is true for the task's product tests/visual/stories/index.ts (directory 'tests')"
acceptance: "fail_to_pass overlays only the check's spec files and added files matching TEST_NAMES, never a file the task's files: lists as product; the vbb case gives 'red on base'; test"
---

# Fail-to-pass does not put the task's own product file back onto the base
