---
id: rig-panel-2026-10-04-a-refused-from-scratch-dispatch-still-resets-the-branch
project: free-llm
source: measurement
severity: important
evidence:
  - "2026-10-04, small-model experiment. `dispatch_task()` (review-server) runs `reset_task_branch()` for `from_scratch`
    BEFORE `dispatch_project_guard()`. A dispatch that the guard then refuses (409, 'room(s) c262813d already
    working in vicus (limit 1)') has already tagged the branch head and moved the branch to base."
  - "Measured on vicus-prod-47-s1-manual-checkout-carries-hours: a retry loop that re-sent the refused request every
    60 s for ~40 min left 33 tags `attempt/vicus-prod-47-s1-manual-checkout-carries-hours/3..35`, every one at base
    (04b7117). Tag /2 (bc48de2) is the only one that holds work (room f66ec078); a human looking for it among 35
    tags would not find it."
  - "Second case: vicus-prod-47-s2-page-says-what-happens-next. Room 4c985b71 left its work uncommitted in its tree; a
    from_scratch request that the guard refused still released that tree (salvage archive) and reset the branch."
  - "A refused request must change nothing: an owner pressing 'з нуля' on a busy project loses the branch pointer
    and gets no room."
acceptance: "`dispatch_task(..., from_scratch=True)` runs `dispatch_project_guard()` and `room_preflight()` first and
  calls `reset_task_branch()` only once nothing can refuse the dispatch; a refused from_scratch request leaves the
  branch, its worktree and the tag list exactly as they were (test: two refused requests create zero tags)."
generated_by: owner
proposed_on: 2026-10-04
priority: P1
estimate_h: 1
triage: "Done by b321f7d5 (archive: «fix: a refused from-scratch dispatch no longer resets the branch…») (2026-10-13): see Triage close 2026-10-18 below (2026-10-18)"
status: done
---

# A refused "з нуля" dispatch has already reset the branch

Order the checks so that the destructive step is last. Evidence above; see
`docs/research/2026-10-05-small-models-on-concrete-stages.md`.

## Triage close (2026-10-18)

Closed against the installed line on 2026-10-18 after checking every acceptance item against the code and its test.

Delivered by b321f7d5 (archive: «fix: a refused from-scratch dispatch no longer resets the branch…») (2026-10-13).

review-server dispatch_task runs dispatch_project_guard, room_preflight, the origin check, the hooks check and the profile choice before reset_task_branch (line ~6480, the destructive step last). Test: tests/test_refused_dispatch_leaves_branch.py (guard refusal and preflight refusal, reset_task_branch never called).
