---
id: rig-tasks-2026-11-02-the-readiness-check-reads-prose-as-a-missing-path
project: free-llm-studio
status: proposed
priority: P3
severity: moderate
source: measurement
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/common/taskready.py, tests/test_readiness_prose_is_not_a_path_2026_11_02.py
check: rig/slot-test <slot> tests/test_readiness_prose_is_not_a_path_2026_11_02.py
evidence:
  - "2026-11-02: two agents made 45 not-ready drafts ready through the panel's edit door; 30 of the evidence_missing findings were prose the check read as a path - 'app/queue' (the app and queue containers), 'base-state/acl/ability' (a module named without extension), '.../after/' (a shortened folder), 'libs/@foundation' in a sentence - and each had to be reworded"
  - "a path inside a quoted error line (a vite error citing components/vue-edit-form-inputs/...FormStore.ts) was flagged other_repo"
  - "a glob such as render/*/Steps.vue passed untouched"
acceptance: "tests/test_readiness_prose_is_not_a_path_2026_11_02.py: 'app/queue' in a sentence, a module path that resolves with a source extension, an elided '.../x/' and a path inside a quoted error line give no evidence_missing/other_repo finding, while a real missing file path (with an extension, not in the tree) still does; fails before the change and passes after it, and the existing readiness tests stay green."
---

# The readiness check reads prose as a missing path

The check flags words joined by a slash as missing files, so drafts written by scans and reviews come out not ready for reasons that
are not true (evidence 1-2). Judge a token as a path only when it looks like one (an extension, a known tree folder, resolves with a
source extension) and skip quoted error text.

## Out of scope

The other readiness rules; the edit door.
