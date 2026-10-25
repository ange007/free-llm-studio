---
id: rig-review-2026-10-22-improvement-tasks-may-fill-an-empty-queue
project: free-llm-studio
source: analysis
severity: moderate
priority: P3
estimate_h: 4
depends_on: []
parent: rig-review-2026-10-22-non-blocking-findings-become-improvement-tasks
evidence:
  - "Acceptance (5) of the parent: improvement tasks are not dispatched automatically by default, and 'a project setting may allow it when the queue is empty'. The parent shipped the default (they are written to docs/TASKS/proposed/, which the dispatcher never reads) and not the setting."
  - "The dispatcher works the queue only (docs/TASKS/*.md, through the panel's task list); an improvement task reaches it only when the owner moves it on the Proposals page."
acceptance: "A per-project registry setting (default off) lets the dispatcher, when a project has no other task it may start, take that project's oldest improvement task (generated_by: review-improvements) from proposed/ and queue it with one owner-style commit; with the setting off nothing changes. The setting appears on the settings page in uk and en, and a test shows an empty queue picking an improvement task only when the setting is on."
generated_by: operator
proposed_on: 2026-10-22
---

# Improvement tasks may fill an empty queue

The improvement tasks the reviewers' notes become wait in `proposed/` for the owner. A project whose queue is empty could spend its idle rooms on them, as a
setting the owner turns on per project, never by default.
