---
id: rig-model-2026-10-19-every-change-of-a-rooms-served-model-is-a-room-event
project: free-llm-studio
source: measurement
severity: minor
depends_on: [rig-model-2026-10-03-a-room-talks-to-three-models]
evidence:
  - "The acceptance of rig-model-2026-10-03-a-room-talks-to-three-models asks that every change of served model in a room is a recorded room event
    (goal record `model_switches`: time, from, to, reason). Today `model_switches` holds the ladder's and the outage switches only
    (rigcore/lanes.py:325, kind `outage`); a change the router makes on its own (a fall to a fallback link, a return to the head) is in the
    spend log and nowhere in the room's record. `served_models` (installed) is a count per model, with no order and no time."
  - "Measured 2026-10-19, spend log on 104, 7 days, the five room lanes: 3,970 changes of served model inside a lane in 186 rooms (about 21 per
    room), 72 of them with a failure row between the two calls. Nothing in a goal record could say which of them happened."
  - "The gateway callback `room_sticky` (core branch feat/room-sticky-routing, not installed) writes one journal line when a pin is made on a
    fallback, moves or is released: `room_sticky: <key alias> on <lane> pinned to <group> (<model>)`, `... moved from <group> to <group>
    (<model>) after <n> falls in <m> answers`, `... released from <group> (<why>)`. The key alias is `room-<id>-<task>`, so a line names its
    room; the journal carries the time."
acceptance: "A pass that already stamps `served_models` (rigcore.room.stamp_served_models) also appends one `model_switches` entry
  `{at, kind: \"served\", lane, from, to, why}` per change of served model of a room since the last pass, last 10 kept, read either from the
  gateway's `room_sticky:` journal lines (pins and moves) or from the room key's spend rows in order (every change, including a fall and its
  return), whichever the owner prefers; the task card shows the count. No provider or model name in the rule. Proven on a live room: its
  entries equal the changes the per-room spend-log query shows, from, to and time."
generated_by: measurement
proposed_on: 2026-10-19
priority: P3
estimate_h: 3
---

# Every change of a room's served model is a room event

See the acceptance. Not done with `room_sticky` because the two sources have different reach: the journal says only what the pin did (a pin
made on a fallback, moved, released), the spend rows say every change but need the gateway's admin routes the rig's room keys cannot call
without `/spend/logs/v2` (allowed for the bridge's key, see `rig/.a-room-speaks-with-its-own-voice-lib.py`). Choose one before building.
