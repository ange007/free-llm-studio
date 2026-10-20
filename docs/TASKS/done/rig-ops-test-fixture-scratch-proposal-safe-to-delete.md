---
id: rig-ops-test-fixture-scratch-proposal-safe-to-delete
project: free-llm
source: measurement
severity: minor
evidence:
- This file is a throwaway fixture created by rig-ops' own test harness to prove proposal_edit
  and proposal_decide against a real commit, per the task instruction not to touch
  a real proposal. Safe to delete at any time. EDITED by proposal_edit() to prove
  the write path.
acceptance: closed as rejected with outcome "test fixture" by the same test run that
  created it
generated_by: measurement
proposed_on: '2026-09-27'
status: rejected
outcome: test fixture
---

# rig-ops test fixture: safe to delete (edited)

Created solely to exercise `proposal_edit`/`proposal_decide` against a real origin/main commit
without touching a real proposal. This line was added by proposal_edit().
