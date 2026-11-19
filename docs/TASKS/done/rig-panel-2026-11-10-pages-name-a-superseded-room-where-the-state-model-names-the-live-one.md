---
id: rig-panel-2026-11-10-pages-name-a-superseded-room-where-the-state-model-names-the-live-one
project: free-llm-studio
status: done
priority: P2
evidence:
  - "rig-state shadow.jsonl on CT 109, 2026-11-03..11-10: 2522 standing episodes (a difference the same for 3 min or more); 638 differ in the room only (state and code agree) and the room the pages name is one the model calls `superseded`, 227 where the pages name the current room, 102 unknown to the model"
  - "145 episodes: code `umbrella` (model) against `umbrella_stuck` (pages); about 1000 state/code pairs (queued/look_pending, working/room, gate_failing/released) that flip within minutes: a read at another moment, not a rule"
  - "journalctl -u rig-state, 2026-11-10: 12 of 221 open tasks standing, never 0 for a whole day in 7 days (register row rig-state, docs/OPERATOR.md section 8)"
acceptance: "tests/test_rig_state_pages_name_the_live_room.py shows the inbox and task-list room of a task with a superseded and a live room equal to the model holder (rigcore.state.model), and the standing rig-state shadow count of the room-only class is 0 on CT 109 one day after the ship."
check: "python -m pytest tests/test_rig_state_pages_name_the_live_room.py"
files: devtools-stacks/rig-core/rigcore/state/shadow.py, devtools-stacks/rig-core/rigcore/state/model.py
new_files: tests/test_rig_state_pages_name_the_live_room.py
severity: moderate
estimate_h: 3
source: measurement
generated_by: agent
proposed_on: 2026-11-10
---

# The pages name a superseded room where the state model names the live one

Why: the shadow of the one state model must show 0 differences for a week before the pages read `/api/state` only. The largest standing class is which room a card or task row names: the pages pick an older, superseded room, the model (holder rule d, the newest) the live one. The pages are the wrong side there: a stale picker, not a model rule.

What changes: find where the inbox card and the task list choose the room they print (`/api/inbox`, `/api/dash/tasks`, the readers `rigcore.state.shadow.page_answers` compares) and make them use the model's holder, or read it from `/api/state`. Then classify the rest (the `umbrella` vs `umbrella_stuck` word, the code-word flips) and file what is a rule difference.

Out of scope: switching the pages to `/api/state` (the register decides at 0 differences for a week).

## Outcome (2026-11-10)

Shipped in installed 98b1b847 (2026-11-10 19:21 UTC).

Cause, read on the live shadow:
- The room class is not `places.superseded_why`: no room in it had `superseded_by`. The model's role `superseded` means "not the holder".
- The pages chose the room by a picker of their own: the task list's fold kept an older room of a branch its heir continued
  (`_reidentify_to_latest_attempt` keyed on record mtime). The inbox's `task_room` preferred an older merge_ok room of the branch
  (`ready_room`, a verdict for an older head) or a newer failed speaker. The model's holder rule (branch tips, eligibility, `attemptrank`)
  is the right side in every case read: 230994a6 vs its heir b0f471e4, f650fc09 vs 61e73375, 1679759c vs 4215d0c1.
- `umbrella` vs `umbrella_stuck` is one rule on both sides (`stages.progress` over the stages' states). It follows the stage whose state
  differs (pie-js-53: the model's stage s2 is paused on its current attempt c327c2f4; the pages named the older idle ea41e8b2 and read it
  gave up). So the model is right, and the difference goes with the room picker.
- The ~1,000 state/code flips: a page cached up to 120 s and reading its inputs a moment apart says what the model said a few builds ago.

Fix:
- `rigcore.common.stateholders.holders()` reads the snapshot's holder per open task while it is fresh (120 s) and fully read.
  `taskrows.current_attempts` (THE current attempt of the cards, the task list and the decide door) takes it over the fold's answer, ""
  when the model names none. `dash_tables` marks such a row `room_by: state` and gives a task the model names no room no fallback room.
  `states.task_room` returns that room as it is. With no fresh snapshot, the old pickers stand.
- The shadow keeps every build's answers for 300 s (`shadow.remember_build`). `drop_timing` counts a difference only when a page (the
  inbox's state/next actor/code/room, the task list's room) matches no build of that window. The count line says how many were timing.

Tests: tests/test_rig_state_pages_name_the_live_room.py (4), tests/test_state_producer.py; slot b1110b as in the gate task.

Live (`journalctl -u rig-state`, CT 109):
- The hour before the ship (to 18:40 UTC): 25 count lines, 10-14 tasks differing (mean 11.8), 9-12 standing (mean 11.0), 20 new
  difference lines.
- From the ship to 20:21 UTC: 27 count lines, 0-3 tasks differing (mean 1.2), 0-2 standing (mean 0.9), 6 new difference lines (5 state/code words on the same room, 1 room).
- The remaining differences are state/code words on the same room (paused vs released, merge_refused vs check_unmeasured, mergeable vs
  queued). One room difference (pie-js-54) came from a page built while the unit restarted on the new release.
- The acceptance's "0 room-only for a day" is to be read on 2026-11-11.
