---
id: rig-review-2026-10-04-merge-why-says-review-asked-for-changes-when-no-fix-ever-ran
project: free-llm-studio
source: measurement
severity: moderate
evidence:
  - "`rigcore/merge/policy.py:322-329`: any `review_rounds > 0` with `review_ok` false and verdict not `none` yields «рев'ю просило правки (кіл: N) і схвалення не давало»; N is the number of landed verdicts, not fix rounds. 8 of the 13 rooms with this text never got a review fix round (see docs/research/2026-10-04-why-review-never-approves.md)."
acceptance: "`merge_why` states the real situation: the open findings count, whether a fix round has run (`review_fix_rounds`/M), why none ran (`switch_failed`, tree broken, project busy, budget spent), whether the branch head moved since the judged head, and whether a reviewer room is pending or stuck. The panel card and `/api/dash/rooms` show it. A test per state."
generated_by: rig-triage
proposed_on: 2026-10-04
priority: P2
estimate_h: 2.5
triage: "merge/policy.py:322-329 still emits the \"review asked for changes\" line from review_rounds alone (2026-10-13)"
---

# merge_why says the review asked for changes when no fix ever ran

The line suggests a loop that converged badly. In most rooms the loop never started. Depends on the
shared-budget task for the counters.
