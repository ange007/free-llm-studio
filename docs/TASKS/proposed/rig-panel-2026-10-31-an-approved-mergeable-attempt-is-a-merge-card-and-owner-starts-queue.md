---
id: rig-panel-2026-10-31-an-approved-mergeable-attempt-is-a-merge-card-and-owner-starts-queue
project: free-llm-studio
status: proposed
priority: P1
evidence:
  - "ebb293cb: merge_ok true, review ok x3, merge-tree clean, card room_stuck with actions scratch/continue/split/open/close (no merge)"
  - "2026-10-31 21:00-21:30Z: owner continue/scratch/whole answered 'lanes are full: 4 of 4' 6 times (again at 22:4x for fb221094) while /api/decide fix answered 'queued'; owner: 'rooms do not react to my actions'"
acceptance: "(1) inbox: a task whose current attempt's branch is merge_ok is a merge card whatever its heir room's state; (2) /api/dash/room continue and /api/dash/task dispatch|whole on a full rig answer 'queued' and the dispatcher serves owner starts before its own picks; tests in tier2"
---

# An approved mergeable attempt is a merge card, and owner starts queue when lanes are full
