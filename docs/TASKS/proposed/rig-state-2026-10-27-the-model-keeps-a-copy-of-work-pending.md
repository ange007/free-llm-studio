---
id: rig-state-2026-10-27-the-model-keeps-a-copy-of-work-pending
project: free-llm-studio
source: audit
severity: minor
priority: P3
estimate_h: 1.5
depends_on: []
evidence:
  - "rigcore/state/model.py `_look_pending` is a line-for-line copy of rigcore/records.py `work_pending` (task/ branch, review_of, left_work_state secured/at, grace after the end), kept because records needs the whole bridge to import. The panel (`rooms.task_cause_fields`), the audit (audit/judge.py:37, :79) and room-failures read records.work_pending; the model reads its copy."
  - "2026-10-26 the ranking had the same shape (roles.recommend copied taskrows.pick_recommended_attempt) and drifted within four days (no replaced_by_newer): folded into rigcore/common/attemptrank.py on 2026-10-27."
acceptance: "`work_pending` lives once in a pure module under rigcore/common (with LEFT_WORK_SECURED and the grace), records/panel/audit/room-failures and the model call it, `_look_pending` and `records.work_pending` are gone (bridge-global-names.json updated in the same commit), tests/test_no_lost_room_work.py points at the new home."
generated_by: operator agent (one-state)
proposed_on: 2026-10-27
---

# The state model keeps its own copy of work_pending

One rule ("may a finished room's tree still hold work the bridge has not looked at") with two bodies. Fold it before the cutover makes the
model's copy the one every page reads.
