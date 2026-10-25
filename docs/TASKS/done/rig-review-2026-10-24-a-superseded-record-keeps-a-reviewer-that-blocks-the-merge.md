---
id: rig-review-2026-10-24-a-superseded-record-keeps-a-reviewer-that-blocks-the-merge
project: free-llm
source: operator
severity: major
priority: P1
estimate_h: 2
depends_on: []
status: done
resolved_on: 2026-10-25
outcome: "9561ce60: gate.tree.superseded_review_why stops a review (and ends a running reviewer) of a record a newer strongly approved one supersedes; panel.working KIND_LAND lets the merge wait only for a room that can change the branch; tests/test_a_superseded_record_keeps_no_reviewer_2026_10_24.py uses the three records of the evidence."
evidence:
  - "2026-10-24, efi-a11y-aria-on-wrapper-div-s2: three goal records on ONE branch (task/components-vue-edit-form-efi-a11y-aria-on-wrapper-div-258b48ae): 258b48ae, 45ef214d (weak ok, second review `asked`) and 549ef54e (created 13:03, review ok STRONG on head f36d053, merge_ok)."
  - "At 19:28 the rig started reviewer room def453d8 (review_of 45ef214d) - a second review of a record whose branch head was already strongly approved by 549ef54e. The panel merge of 549ef54e was then refused: 'a room is working on this task' (code `working`) - the reviewer room counted as work. The operator stopped def453d8 by hand and merged."
acceptance: "(1) A second review (and any review) is not started, and a running one is ended, for a record whose branch has a newer record with a strong approval of the same or a later head. (2) A reviewer room does not make the merge refuse with `working`; only a room that can still change the branch does. Tests on a fixture of the three records above."
generated_by: operator
proposed_on: 2026-10-24
---

# A superseded record keeps a reviewer that blocks the merge

When a stage gets a newer room on the same branch, the older record's pending second review is still asked. Its reviewer room then
counts as "a room working on this task", and the newer record - already strongly approved - cannot be merged until someone stops it.
