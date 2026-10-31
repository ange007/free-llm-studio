---
id: rig-gate-2026-10-31-a-spec-the-room-never-wrote-is-not-an-uncollected-check
project: free-llm-studio
status: proposed
priority: P2
evidence:
  - "9dd48d20 and 8915c326 parked check_unmeasurable ('the named test is not collected by the runner'); collected.collected_by_runner says True for both paths; the spec is absent from both heads (git ls-tree)"
acceptance: "before 'the file is the defect', the park asks git ls-tree <head> <spec>: absent and listed in files/new_files -> a room finding 'the check's spec was never written, write it first' and the next rung, never a check_unmeasurable owner park; test with both cases"
---

# A spec the room never wrote is a room failure, not an uncollected check
