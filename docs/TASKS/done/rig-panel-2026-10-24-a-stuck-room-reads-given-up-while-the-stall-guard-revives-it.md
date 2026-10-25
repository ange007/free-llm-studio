---
id: rig-panel-2026-10-24-a-stuck-room-reads-given-up-while-the-stall-guard-revives-it
project: free-llm
status: done
resolved_on: 2026-10-25
outcome: "a room silent past the stuck limit while the stall guard has a try left reads waiting, next actor rig, try n of N; gave-up only after stall_gave_up (the one reader panel.stores.stall_of); tests on the 6b7cf896 timeline"
source: operator
severity: minor
priority: P3
estimate_h: 2
depends_on: []
evidence:
  - "2026-10-24, reviewer room 6b7cf896 (efi-a11y-aria-on-wrapper-div-s2): the canvas said `running`, no event for 33 min; `panel.states.room_state` answered `gaveup`/`stuck`, next actor owner. The bridge log shows the stall guard at work meanwhile: 12:16:34 revive 1/2, 12:28:28 revive 2/2, 12:44:22 stopped (`paused_by: stall guard`), status now `paused`."
acceptance: "While the stall guard's ladder for a room is not exhausted (its tries are on the bridge state `stall_guard`, the give-up on the record as `stall_gave_up`), the room's card says the rig is reviving it (state `waiting`, next actor rig, try n of N); only after `stall_gave_up` is it `gaveup`. One reader of the stall state for the panel, a test on 6b7cf896's timeline."
generated_by: operator
proposed_on: 2026-10-24
---

# A stuck room reads "given up" while the stall guard is still reviving it

`room_state` calls a live room silent past `stuck_min` given up, which is right once nothing will act; for 28 of those 33 minutes the stall guard
was acting, and the owner was told it was his turn.
