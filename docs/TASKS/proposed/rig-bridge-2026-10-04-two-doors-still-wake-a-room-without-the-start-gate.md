---
id: rig-bridge-2026-10-04-two-doors-still-wake-a-room-without-the-start-gate
project: free-llm-studio
source: measurement
severity: minor
status: proposed
depends_on: []
evidence:
  - "devtools-stacks/rig-core/rigcore/room.py `inject(..., via=...)`: an answer to a room's own question (`ask_agent`, a deadline
    default in bridge.py `send_message(cid, answer)`) wakes a room in waiting_for_confirmation and is not asked of
    rigcore.admission.may_resume. It was left out on purpose: the room already holds its place and a refused answer would
    stall a question the owner is waiting on."
  - "devtools-stacks/host-scripts/oh-pending-flush POSTs `run: true` to the agent server for the app backend's pending messages.
    It is the legacy backend, not a canvas room, and no room on this rig uses it."
priority: P2
estimate_h: 1
triage: "review-server:8202 and room.py:131-135 still to check; oh-pending-flush door is dead (script not installed on devtools: no binary, no unit) (2026-10-13)"
---

# Two doors that wake a room without asking the start gate

## What to do

1. Decide whether a room in `waiting_for_confirmation` that is answered counts as a resume. If yes, `inject(via=...)` and the
   deadline-default send ask `may_resume` too, and a refusal leaves the question open (it is re-asked on the next poll).
2. Either delete `oh-pending-flush` (app backend only) or make it ask the panel's `admit` action first.

## Acceptance

- `grep -rn "run.: True\|\"run\": True" devtools-stacks` lists only code that asked `may_resume`, `admit_room` or `panel_admits`.

## Triage note (2026-10-13)

Verifier note (2026-10-13): `oh-pending-flush` (cited as one door at :85) is not installed on devtools (no binary, no unit), so that door is dead and only needs its script deleted (see the dead-units cleanup in the obsolete two-timers task). Remaining doors to check: room.py:131-135 (`inject(via=)` exemption) and review-server:8202.
