---
severity: major
---

# Seven php-foundation rooms in eight hours wrote no code

Measured 2026-10-04 at about 16:00 EEST, over the last 8 hours of branches in `/opt/data/cloud/mega/Domains/libs/php-foundation`:
- Seven `openhands/<cid>` branches: 51f6c3c2, 55ab5a03, 70993e8b, 72a17170, 8d342789, c081b508 and c8825726.
- Each has exactly one commit, "project map", which is 8 lines of docs. None has any code.
- The task's own branch `task/...pf-03-auth-billing-tariff-ha-92ef9061` got 7 commits with 279 code lines over the same hours.
- So something opens a room on php-foundation about once an hour. The room writes only the project map and then ends, or is closed, and nothing reuses it.

## Acceptance
- Find the opener for each of the seven, using the autodispatch journal, the bridge log, goal-watch redrive, the fix-round path and the stale-changes sweep. Record what each room did and why it ended: an error class, the audit, `no-commits`, or retirement.
- Fix the cause so that a room which cannot work on the task is not reopened on a timer. Either the next attempt waits on a changed reason, or the task is held with a reason the panel shows.
- Count rooms opened per task per day in `rigcore/panel`, and show a task with more than 3 empty rooms a day on Потребує мене as a rig problem.
- Delete or archive the empty `openhands/*` branches that have only the project-map commit, after their records are read. Keep a list in this file.

## Findings (2026-10-04, read on 109 at 13:27 UTC)
The "project map" commit is master's own tip (030ca40), not a room's work: all seven branches point at master and have no commit of their own. The rooms did not "write the project map and end"; six of them were created and thrown away within seconds to minutes, and the seventh is the live room.

All of it is one path, the hand-over of room 70993e8b (the heir of 0cd140f3, itself the heir of 92ef9061). 70993e8b outgrew its history (1470, 1768, 1784, 2123 events), so the ceiling hand-over (`handover.maybe_auto_handover`) and the clean round (`handover.clean_round`) each tried to give the task to a new room. Both end in `_hand_over`, which creates the heir first, then puts it on the task branch. That second step failed every time; the heir was stopped, paused and deleted (`abandon_heir`), and 70993e8b went on as it was. The only memory of the failure was `_HANDOVER_RETRY_AT`, ten minutes, in the bridge's process memory; the next pass an hour later made the next heir. `rigcore.common.places` (b4d6ac8 (archive: «fix: a component's check is measured, one project limit for every…»)) does not look at heirs by design ("an heir replaces its predecessor inside the same place"), so it did not stop this.

| room | opened | by | what it did | why it ended |
|---|---|---|---|---|
| 70993e8b | 08:23 | ceiling hand-over of 0cd140f3 (1470 events) | worked the task on `task/...-92ef9061` (plan closed 09:15, validate 20 ok, 3 review rounds); still alive, `waiting_for_confirmation` | not ended. Its own `openhands/` branch is empty by design: the work is on the task branch. Do NOT delete |
| c8825726 | 09:21 | ceiling hand-over of 70993e8b | nothing: the canvas timed out on tag writes (40 s), the read-back of the heir's branch was empty | 09:27:51 "stayed on (nothing) instead of task/..., hand-over cancelled", heir deleted. Canvas 404, record retired 11:05 |
| 8d342789 | 10:05 | ceiling hand-over of 70993e8b (1768 events) | nothing | 10:09:35 "stayed on openhands/8d342789..., hand-over cancelled"; deleted 10:10:35 |
| 51f6c3c2 | 10:18 | clean round (reason `lane_switch`, 1779 events) of 70993e8b | nothing | stopped, paused, then deleted 28 s later (10:19:26). The failure line was never logged on the clean-round path (inferred from the same stop/pause/delete shape; the heir's `clean_rounds` entry has `to: ""`, so it was never confirmed). Canvas 404, record retired 11:47 |
| 55ab5a03 | 10:35 | ceiling hand-over of 70993e8b (1784 events) | nothing | 10:36:22 "stayed on openhands/55ab5a03..., hand-over cancelled" |
| 72a17170 | 11:06 | clean round (reason `context`, 2116 events) of 70993e8b | nothing | stopped, paused, deleted 11:06:44, same as 51f6c3c2. The goal-watch then kept "driving" its record to the end (reviews, measurements, all 404) for an hour; retired 12:12 |
| c081b508 | 11:06 | ceiling hand-over of 70993e8b (2123 events), 14 s after 72a17170: the two paths raced | nothing | 11:06:55 "stayed on openhands/c081b508..., hand-over cancelled" |

Why the checkout fails is not in any log (`switch_to_branch` keeps only the last word of git's answer). The fix below now records git's own words with every failure, so the next occurrence names it.

## Fix
- `rigcore/common/handover_hold.py` (pure): a failed hand-over is written into the predecessor's goal record (`handover_fails`); the same failure that leaves a deleted heir behind, twice in a row on one branch, sets `handover_hold`. A held predecessor opens no heir until its branch changes or a hand-over succeeds; no timer lifts it. A failure that created no room (the canvas refused) is only delayed ten minutes. Both paths (`maybe_auto_handover`, `clean_round`) ask `ready()`; `_HANDOVER_RETRY_AT` is gone. One notice, in Ukrainian, says the hold was set. 70993e8b stays alive and keeps working meanwhile.
- `rigcore/common/roomburn.py`: the bridge writes one line per heir opened and per heir thrown away into `<snapshots>/room-burn.jsonl`; `of_task` counts the last day per task. review-server puts `rooms_opened` and `empty_rooms` on each task row in `dash_tasks()`; `rigcore.panel.states.task_state` answers `gaveup` / `empty_rooms` when a task has more than 3 empty rooms a day, so it is a card on Потребує мене (the given-up group: counted in `gaveup`, not in the badge), whatever its live room says. Words in `cards.js` (`r_empty_rooms`, uk and en).
- b4d6ac8 (archive: «fix: a component's check is measured, one project limit for every…») does not cover this: replay test `tests/test_a_failed_handover_does_not_open_a_room_every_hour.py`.

## Empty `openhands/*` branches in libs/php-foundation (not deleted; the operator decides)
All point at master and carry no commit of their own (read-only check, 2026-10-04 13:27 UTC):
- openhands/0cd140f3-dd47-45ec-a134-8d94971cb11e (at e57bab8; the work of this room is on the task branch)
- openhands/51f6c3c2-0de6-479e-bb7f-483a30993073
- openhands/55ab5a03-43da-432a-a7a3-89f2cd1a04e7
- openhands/70993e8b-db84-48e1-82ee-5196279681f5 (the room is alive; leave it)
- openhands/72a17170-8c92-43b2-9ccf-d5cf1ea17e68
- openhands/8d342789-5d99-49ae-a9f6-32277159ce56
- openhands/c081b508-5af7-4c9c-8f6a-78f3d5e91fd3
- openhands/c8825726-04d3-45fa-9b7e-3d266864c658

## Left open
- Why the heir's checkout of the task branch fails (git's own message is now recorded in `handover_fails[].why`).
- The goal-watch keeps driving a record whose room the canvas deleted (72a17170: an hour of reviews and measurements against 404s).
- The branch list above, and the task's own state, are for the operator.

## Closed 2026-10-13 (triage): done

Evidence: d2753a98 (archive: «fix: a room that cannot hand its task over is not replaced every hour») common/handover_hold.py + roomburn.py; no openhands/* branches left in php-foundation; "left open" items (heir checkout failure, goal-watch 404) not fixed
