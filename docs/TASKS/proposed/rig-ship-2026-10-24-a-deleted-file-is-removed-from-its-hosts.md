---
id: rig-ship-2026-10-24-a-deleted-file-is-removed-from-its-hosts
project: free-llm-studio
source: review
severity: minor
depends_on: []
evidence:
  - "rig/rig-ship DELETED_REFUSAL: every file a commit deletes is refused (\"rig-ship never removes a live file - remove it by hand\") and the whole ship stops, except in a rollback (settle_created). On 2026-10-24 the image-table change deleted devtools-stacks/app-host-scripts/images/node22-e2e/Dockerfile and app-stacks/.images/php-demo/Dockerfile; both had to be restored in the repo as dead files to ship at all."
acceptance: "A deleted file whose targets the table at the base knows is removed from each host (backup kept like a write, journal entry, rollback restores it) or accepted when it is already gone from every host; a deleted file with no known target still refuses with the reason; then the two dead image contexts are deleted again and ship. Tests in tests/test_rig_ship.py (extend); run: rig/slot-test <slot> tests/test_rig_ship.py."
generated_by: agent
proposed_on: 2026-10-24
priority: P3
estimate_h: 3
---

# rig-ship removes a file a commit deleted

Today a deletion stops the whole ship and leaves a dead file in the repo or a hand-done record.
