---
id: rig-bridge-2026-09-27-a-room-that-ends-triggers-the-next-dispatch
project: free-llm
source: owner
severity: moderate
evidence:
  - "Owner decision, 2026-09-27: tasks can be tiny and number in the tens or hundreds, so a freed slot
    should be refilled at once. rig-autodispatch was changed the same day: no daily cap of 4, no 45-min
    gap, timer 20 -> 3 min, and a failure breaker instead."
  - "A tick costs no model tokens: it reads the panel (localhost), the carried usage.json, the canvas
    profile list and git. Still, polling every 3 min is idle work most of the time, and it still waits up
    to 3 min after a slot frees."
  - "The bridge already knows the exact moments a slot frees: a room ends (goal-watch), a merge
    completes (git_finish_branch), a room is deleted, requeued or abandoned (panel actions)."
acceptance: "when a room ends, merges, or is deleted, requeued or abandoned, rig-autodispatch runs within
  30 s (logged with the trigger's reason), and its timer goes back to a 15-20 min fallback; proven by one
  merge and one room end, each followed by a dispatch tick in the journal within 30 s; no dispatch storm
  (the breaker and one-dispatch-per-run still hold; triggers within 30 s of each other coalesce)."
generated_by: owner
proposed_on: 2026-09-27
priority: P1
estimate_h: 2
triage: "Built 2026-10-18 on branch fix/end-triggers-dispatch (not installed yet): rigcore.common.dispatchnudge + panel POST /api/dash/dispatch-nudge + the bridge/merge/review/panel hooks; timer 3 -> 15 min. Live proof (one merge, one room end, each followed by a pass in the journal within 30 s) is pending the install"
---

# A room that ends triggers the next dispatch

The bridge runs in a container, and rig-autodispatch is a systemd service on the host, so the trigger
needs a narrow door. Two ways to build it:
- the bridge writes a trigger file into a watched path, and a systemd `.path` unit starts
  `rig-autodispatch.service`;
- the panel exposes a local endpoint that starts the unit.

The `.path` unit is simpler and needs no new credential. Coalesce triggers: the service is oneshot, so a
start while it is running is a no-op. Keep the timer as the fallback, at 15-20 min.

Do it after the fix that makes a handover room inherit its project tag (in flight on 2026-09-27).
Otherwise a trigger fired by a handover could dispatch onto a project the lock cannot see.

## Built 2026-10-18 (branch `fix/end-triggers-dispatch`)

The panel endpoint, not a `.path` unit: the bridge container already reaches the panel with its token
(`request_room_key`), a `.path` unit would need a trigger file in a directory both sides mount, and a burst of file
modifications would hit systemd's start limit (5 starts in 10 s), which also bites the timer. Door:
`POST /api/dash/dispatch-nudge {"reason"}`; code: `rigcore/common/dispatchnudge.py`.

- Events: a room leaving `running` (`loop.note_room_left_running`), `after_merge_landed`, `land_reviewer_verdict`, panel room
  stop / delete / requeue / abandon, task add / clear, `dispatch.*` and `rooms.*` settings.
- Coalescing: the first wish of a window fixes the due time (10 s), later ones ride along; passes it starts are 30 s apart at least;
  a running pass is waited out (up to 5 min); nothing starts while `rig-autodispatch.timer` is not active (the owner's off switch).
- Lock: the oneshot unit itself (a start on a running oneshot is a no-op), plus the above. No new lock.
- Journal: the pass prints `triggered by: <reasons> (first asked N s ago)` from `/var/lib/rig-autodispatch/nudge.json`.
- Timer: 3 min -> 15 min fallback. Cost: what no event sees (a hold or cool-off running out, a quota back, quiet hours ending, a task
  file edited by hand) now waits up to 15 min instead of 3.
- Measured before (CT 109, 7 days): 3183 passes, run time median 4.5 s, p95 45 s, interval median 180 s, so a freed seat waited a
  uniform 0-180 s (mean 90 s) plus the run. Of 59 room ends with a later start, 9 were refilled within 10 min (0.5-9.9 min), 26
  within 30 min, median 68 min: most seats stay empty for eligibility reasons (locks, holds, cool-offs, nothing eligible), which this
  does not and must not change.

## Closed 2026-10-19

On `installed` (d04bbf88 (archive: «a room that ends, merges or is released starts one dispatcher pass…»), 808e1bc5 (archive: «dispatch nudge: unique module-level names, OPERATOR section, task…»), 7e8240f3 (archive: «dispatch: the timer stays every 3 minutes; events only start a pass…»), 405e72be (archive: «dispatch nudge: the note goes through filestore (persisted-writes…»), 2026-10-18): `rigcore.common.dispatchnudge`, panel `POST /api/dash/dispatch-nudge`, the bridge/merge/review/panel hooks, tests/test_dispatch_nudge.py, OPERATOR.md section.
Live proof from the dispatcher journal on CT 109 (`journalctl -u rig-autodispatch | grep "triggered by"`, 22 lines since 2026-10-18 20:00 UTC): `merge landed` at 20:06:08 on 10-18 (pie-js-43 was merged 20:05:58, a pass 10 s later) and 20:19:14;
`room ended (finished|error|paused)`, `review landed`, `room abandoned` on 10-19 03:38-10:04, each "first asked 10-26 s ago". One deliberate change to the acceptance: the owner decided 2026-10-18 (7e8240f3) that the timer stays
at 3 minutes (`OnUnitActiveSec=3min`) as the fallback for holds and cool-offs ending, instead of 15-20 minutes; events only start a pass sooner.
