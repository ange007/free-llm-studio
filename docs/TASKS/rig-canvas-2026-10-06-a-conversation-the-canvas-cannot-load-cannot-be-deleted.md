---
severity: moderate
priority: P1
estimate_h: 3
triage: "No fallback for a failed canvas DELETE: review-server drop_unguarded_room (6145) only reports 'room NOT deleted'; no retired/ move, no unreadable-room guard, no test for a DELETE 500; example room 8d342789 is gone (2026-10-18)"
---

# A conversation the canvas cannot load cannot be deleted

Measured on 2026-10-06 with room 8d342789 (pf-03, paused, superseded by f87a8e05). `delete` from the panel returns HTTP 500 twice. The canvas logs the failure on `DELETE /api/conversations/8d342789-...`: `Error closing agent: 'LocalConversation' object has no attribute 'agent'`. `GET .../events/count` fails the same way. The conversation stays in the room list for good, and while it is paused it may still hold the task's lock.

## Acceptance
- When the canvas's own DELETE fails on a conversation it cannot load, the panel's delete falls back to the rig's own path:
  - salvage the worktree, as `salvage_broken_worktree` does;
  - release the goal record and the task/project lock;
  - move the conversation directory under `/root/.openhands-canvas/agent-canvas/conversations/` into a dated `retired/` folder. It is not removed: it is moved aside, with the canvas told to drop it, or with a restart if it keeps it in memory.
- The panel says which path it took.
- A test covers a canvas that answers 500 on DELETE.
- Then 8d342789 itself is retired that way.

## Merged from rig-canvas-2026-10-11-one-conversation-with-a-missing-event-prefix-500s-every-events-route.md (2026-10-13)

Source closed to `docs/TASKS/rejected/rig-canvas-2026-10-11-one-conversation-with-a-missing-event-prefix-500s-every-events-route.md` (full text preserved there).

Carry-over (verifier): add the generic guard to this task's acceptance: 'a room whose events route 500s with `Unknown event_id` is marked unreadable once, not polled every pass'. Status of the specific case: it does not reproduce (verified 2026-10-13: 108 conversations, no event-index gaps, no 500s; conversation 8d342789 is gone; 0 `Event index gap` lines in 24 h).

## Audit 2026-10-26 (REAL)

Still open 2026-10-26: rigcore/panel/roomguard.py drop_unguarded_room (line 78) only reports "room NOT deleted (...)" when the canvas DELETE fails; there is no retired/ fallback, no unreadable-room guard and no test of a canvas that answers 500 on DELETE. Low frequency (example room 8d342789 is gone).
