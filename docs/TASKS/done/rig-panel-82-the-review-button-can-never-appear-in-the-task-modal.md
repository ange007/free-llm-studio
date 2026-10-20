---
id: rig-panel-82-the-review-button-can-never-appear-in-the-task-modal
project: free-llm
source: measurement
severity: minor
evidence:
  - "Found while surveying `review-server` for further instances of rig-panel-81's shape (one fact, two
    code paths, room to disagree). `gateBits()` (review-server:6961-6976) is the one renderer all three
    views share for the gate pill and the review button. It reads six fields off the room object it is
    handed: `merge_ok`, `merge_why`, `room_id`, `branch`, `reviewed` and `status`."
  - "Two of its three callers hand it a room object carrying a real `status`: the rooms table
    (`drawRooms`, review-server:6769) from `dash_rooms()`'s `one()` (`\"status\":
    conv.get(\"execution_status\") or \"?\"`, line 1982), and the tasks table (`drawTasks`, line 7089)
    from `dash_tasks()` (`status=room.get(\"execution_status\") or \"\"`, line 2127)."
  - "The third does not. The task detail modal (`showTask`, line 7018) is handed `task_detail()`'s
    `out[\"room\"] = room_gate_of(room)` (line 3404), and `room_gate_of()` copies only the names in
    `GATE_EMPTY` - `room_id`, `branch`, `merge_ok`, `merge_why`, `reviewed`. `status` is not among them and
    is never added afterwards; traced to the function's `return out, 200`. The source row it copies from
    *does* carry `status` (set at line 2127) - it is dropped in the copy."
  - "So in the modal `r.status` is always `undefined`, `gateBits()`'s `ACTIVE_ROOM.indexOf(r.status ||
    \"running\")` always resolves through the fallback to `running`, `stillWorking` is always true, and
    `askRev` - which requires `!stillWorking` - can never render there, for any room, in any state.
    Replayed: a finished room (`room_id`, `branch`, not merged, not reviewed, `status: \"finished\"`) that
    shows the button in the tasks table yields `button: false` in the modal."
  - "The fallback itself is correct and documented (`review-server:6966-6969`, 2026-09-14): \"`status`
    unset (the modal's room object may not carry one yet) is treated as active, not finished, so an
    incomplete fetch never opens the button by accident\". The defect is not the fail-safe - it is that
    the modal's payload is structurally always status-less, so the fail-safe is not a safety net there,
    it is the only outcome. This silently reopened what rig-panel-49 closed: its own comment at line 3401
    says the gate travels with the claim so the modal cannot \"show what a room said and offer nobody a
    way to act on it, while the row for the same task - reading the same sweep, one endpoint over -
    carried a working review button.\""
acceptance: "The field list the shared renderer reads and the field list the shared payload carries are
  the same list. `GATE_EMPTY` now includes `status`, so `room_gate_of()` carries it through to the modal.
  Replayed over `gateBits()`'s own logic: a finished room yields `button: true` in the modal (it yielded
  `false` before, and yields `true` in the table both before and after); a still-running room yields
  `false`; a task with no room at all yields `false`. The fail-safe is preserved in the only two cases it
  was written for - an absent room and a room still working - and no longer fires for the case it was
  never meant to cover."
generated_by: claude-opus-5
---

# The review button can never appear in the task modal

## What is wrong

`gateBits()` is the single shared renderer for the merge-gate pill and the review button, introduced by
rig-panel-49 precisely so that the four-condition rule for offering a review could not hold in one view
and not another. It reads six fields. The shared payload that feeds one of its three callers carries five.

The missing one is `status`, and it is the one the button turns on. `room_gate_of()` selects by name out
of `GATE_EMPTY`, `GATE_EMPTY` lists five fields, and `status` is not one of them - although the row being
copied from has it. In the task detail modal `r.status` is therefore always `undefined`, which trips
`gateBits()`'s deliberate "unset means still working" fail-safe every single time, for every room, in
every state. `askRev` requires `!stillWorking`. It can never be satisfied there.

The same task's row in the tasks table, built from the same sweep one endpoint over, offers the button
normally. That is the disagreement: two views of one fact, one of which structurally cannot reach the
answer.

## Why it is the same shape as rig-panel-81

Both are a consumer looking a fact up by a name the producer never supplies, and both then fall through to
a default that answers a different question - `r.enabled` ("is this a free auto-routed provider") standing
in for "is this paid lane on" in one, `"running"` ("assume it is still working") standing in for a real
execution status in the other. In both the fallback is individually defensible and the miss behind it is
invisible, because a fallback that fires is indistinguishable from a fallback that was not needed.

## The fix

`status` joins `GATE_EMPTY`, so the shared payload carries every field the shared renderer reads:

- `devtools-stacks/host-scripts/review-server`: `GATE_EMPTY` gains `"status": ""`, with the reason recorded
  beside it. `room_gate_of()` needs no change - it selects by that list, which is the point of the list.

Checked for collisions before changing it: `GATE_EMPTY`'s two other uses are unaffected. At line 1973 it is
the blank for a non-task room, and that row sets `status` explicitly from `execution_status` a few lines
later (line 1982) rather than reading it off the gate. At line 2125 `room_gate()`'s result is merged with
an explicit `status=` keyword, which wins regardless. `room_gate()` itself is untouched.

The fail-safe is deliberately left exactly as it is. With the field present it now protects the two cases
its comment names - a task with no room, and a room genuinely still working - instead of swallowing every
case.

## Verified

Replaying `gateBits()`'s own condition over the four states that matter:

```
modal BEFORE fix (no status), finished room -> button: false
modal AFTER  fix, finished room             -> button: true
modal AFTER  fix, still-running room        -> button: false
empty room (no room at all)                 -> button: false
```

`room_gate_of()` exercised directly: a finished row copies through as `{... 'status': 'finished'}`, and
`room_gate_of({})` still yields `'status': ''` - which the JS reads as `running` and correctly withholds
the button.

`ast.parse` passes on the whole file; `node --check` passes on each extracted page script.

Not done in this pass: deploying to 109, for the same access reason recorded in rig-panel-81, and an actual
browser render of the modal. The logic is traced and replayed rather than clicked.
