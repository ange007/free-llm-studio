---
id: rig-review-2026-10-10-findings-stranded-on-an-attempt-the-panel-does-not-recommend
project: free-llm
source: measurement
severity: high
evidence:
  - "6 of the 28 rooms stopped at «рев'ю просило правки» on 2026-10-06..10 never got a fix round because the stale-changes sweep (`rigcore/review/sweeps.py:91-95`) skips a room that is not its task's recommended attempt: b2316f73 (76 skips), 60c7b25c (41), a3e0ad89 (71), f7a439ea (52), a8d917b9 (44), 0f8744c9 (33) in the bridge log since 2026-10-07 16:55."
  - "The attempt the panel recommends instead is often a room with no review and no work: 60c7b25c (one blocker: `fs` not imported in base-state/vitest.config.ts) loses to 4eafa5e6 (`error`, TimeoutError, 0 calls); f7a439ea's recommended attempt flips between 461f2e75 and 4ca0c9b7 (`stuck`, 11 calls) hour to hour."
acceptance: "A task's recommended attempt is never a room with 0 calls / `error` / `stuck` when another attempt carries reviewed work with open findings; or, when the recommended attempt is a live room, the findings of the non-recommended reviewed attempt are delivered to it (the same text `handover_note.attempt_sections` builds). A test over the six rooms' shapes shows the fix round (or the delivery) happens for each."
generated_by: rig-triage
proposed_on: 2026-10-10
---

# Findings stranded on an attempt the panel does not recommend

The sweep only sends a fix round to the recommended attempt of a task. `pick_recommended_attempt` (review-server) ranks
mergeable, then reviewed, then healthy tree, then newest - so a fresh room that died before its first call outranks an
older room whose review gave one fixable blocker. The findings stay on the older room for days; the newer room never
sees them. Commit da632a78 (archive: «fix: a task's review state follows the task - heirs keep the budget…») puts the last rejected room's findings into every NEW dispatch's brief, which covers rooms
created from now on; it does not reach a room that already exists.

## Closed 2026-10-11

Fixed by 6af1b816 (archive) ('a reviewed room gets its fix round - recommend the attempt with findings over a dead one, a waiting round holds its place') with b6b5aa30 (archive: «fix: a task's review state follows the task - heirs keep the budget…») (heirs keep the budget and ladder, new rooms read the last findings); tests/test_a_reviewed_room_gets_its_fix_round.py. Verified from the commit bodies and test names; not replayed over the six rooms.
