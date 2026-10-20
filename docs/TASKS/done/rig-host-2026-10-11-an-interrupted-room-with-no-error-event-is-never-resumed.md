---
id: rig-host-2026-10-11-an-interrupted-room-with-no-error-event-is-never-resumed
project: free-llm
source: measurement
severity: medium
evidence:
  - "2026-10-10 22:53 UTC: rooms daa18ab8 (vicus-settings-59) and 60c7b25c (foundation-test-15) went `error` with an InterruptEvent as their last event and no ConversationErrorEvent, minutes after a planned gateway restart (22:46:51). The panel reads them as `failed` ('the canvas says error and left no error event to read'); canvas-lane-follow's resume_infra_error_rooms skips them because infra_fault() finds no infra-classified error. Both were resumed by hand."
acceptance: "An `error` room whose last events are an interrupt (or nothing) within the window of a recorded gateway/canvas/bridge restart is classified as infra by host-scripts/infra_fault.py and resumed by canvas-lane-follow under the same limits (INFRA_RESUME_LIMIT per window). A test replays the event tail of daa18ab8."
generated_by: claude
proposed_on: 2026-10-11
---

# An interrupted room with no error event is never resumed

A planned restart of the gateway or the canvas can interrupt a room mid-step. The canvas then marks it `error` without an
error event. Every automatic resume path keys on an infra-classified error event, so such a room waits for a person.
