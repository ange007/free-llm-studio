---
id: rig-ops-2026-11-03-room-action-refuses-the-short-room-id-room-accepts
project: free-llm-studio
status: done
resolved_on: 2026-11-04
outcome: "room_action resolves an 8-character prefix through the same resolver as room() (_room_row; unknown or ambiguous prefix refused with the reason, full cid unchanged); room() uses it too and now refuses an ambiguous prefix. The 422 text itself is produced by the panel side; rig-ops already returned the panel body unchanged and a test pins that."
priority: P3
severity: minor
source: measurement
estimate_h: 1
files: rig/mcp/rig_ops.py, tests/test_rig_ops_room_action_prefix_2026_11_03.py
check: rig/slot-test <slot> tests/test_rig_ops_room_action_prefix_2026_11_03.py
evidence:
  - "2026-11-03 01:4x: rig-ops room_action(cid='4c1b8ccb', action='continue') and the same for 8dc8e373 answered {'ok': false, 'error': 'HTTP Error 422: Unprocessable Content'}; the same POST /api/dash/room with the full cid from the goal record answered 200 (steps 150) and 202 (queued). room(cid_or_prefix=...) and rooms() show and accept the 8-character id."
acceptance: "tests/test_rig_ops_room_action_prefix_2026_11_03.py: room_action resolves an 8-character prefix to the one full cid (as room() does) before posting, refuses an ambiguous or unknown prefix with that reason, and passes a full cid unchanged; the panel's 422 body is returned in the error instead of the bare status; fails before the change and passes after it."
---

# room_action refuses the short room id that room() accepts

Every rig-ops view prints the 8-character room id, and `room()` takes it, but `room_action` posts it as is and the panel answers 422
with no reason (evidence 1). Resolve the prefix the way `room()` does and pass the panel's error body through.

## Out of scope

The panel's own `/api/dash/room` validation.
