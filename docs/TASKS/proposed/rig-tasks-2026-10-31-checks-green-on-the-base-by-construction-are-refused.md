---
id: rig-tasks-2026-10-31-checks-green-on-the-base-by-construction-are-refused
project: free-llm-studio
status: proposed
priority: P2
evidence:
  - "3 green-on-base parks (bg-removal s1 improvements, document-source s2 improvements, object-panel s2-s2) and dark-theme s2 with check `npm run test`; panel.improvefile writes the reviewed task's existing test as the check"
  - "tasks.queue_check in shadow since 2026-10-27 (register, decide 2026-11-03): 4 findings, all real"
acceptance: "(1) improvefile writes a new test file in the check, or no check plus 'the owner decides' (never an existing spec); (2) taskready refuses a check that is only a whole-suite script (npm test / npm run test / composer test) unless check_expect: red; (3) tasks.queue_check switched on 2026-11-03 with these cards as evidence"
---

# Checks green on the base by construction do not reach the queue
