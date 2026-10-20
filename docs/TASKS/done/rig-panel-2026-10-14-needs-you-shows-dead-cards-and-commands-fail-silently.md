---
id: rig-panel-2026-10-14-needs-you-shows-dead-cards-and-commands-fail-silently
project: free-llm
source: owner-report
severity: high
status: done
resolved_on: 2026-10-14
outcome: "the inbox asks three host gates (task_closed, room_run, dispatch_hold); a card whose task is done is not shown and says so on the room's card; every action is off exactly when its endpoint would refuse, with the endpoint's sentence; the answer endpoint and the bridge refuse a room that cannot run, with the reason; the dispatcher's 'asks for a decision' rule is rigcore.common.taskfile.person_hold, shared by the dispatcher, the bridge's hold and the panel"
evidence:
  - "2026-10-14, /api/inbox on CT 109: an `ask` card for room e580220f (task kontrl-e2e-61-six-feature-specs-red-s0-make-the-check). The room was created 10-12 and is `finished`; its tree is gone; the task was merged by room 287cb61d and its file is in docs/TASKS/done/."
  - "/var/lib/review-server/actions.log 18:55:29: `room question answered e580220f -> option [0]`. Nothing happened and the owner saw no reason: room_may_run refuses a room whose tree is gone, and the answer endpoint never asked it."
  - "A `decision` card for rig-host-32-nothing-reboots-the-hypervisor (project free-llm; 'two deliberate reboots of serv1 that only the owner can schedule') offered note, dispatch and close. The owner pressed dispatch and room 21ef4ae4 now runs on it. rig-autodispatch refuses such tasks ('its acceptance asks for a decision, not a change - that is the owner's call, not a room's') but the panel's dispatch endpoint and the card did not ask the same rule."
  - "Four `gaveup` cards with audit_hold offered `continue`; one showed `continue: off (no_room)`, the others `on` although their trees may be gone."
acceptance: "(a) a card whose task file is in done/ or gone is not shown and one line is written on the room's card. (b) every action's on/off comes from the predicate its endpoint applies: continue/answer from room_may_run (missing tree: off, no_tree), dispatch from the dispatcher's hold rules (file, decision asked of a person, park); a decision card never offers dispatch; an ask on a room that cannot run offers close and a new room on the task. (c) the answer endpoint and the bridge refuse a room that cannot run with a reason the panel shows. (d) i18n en/uk, no Cyrillic outside the uk dictionaries."
---

# What changed

- `rigcore.common.taskfile.person_hold` (and `WANTS_A_PERSON`): the one reading of "its acceptance or title asks for a decision". `rig-autodispatch.judge_task` and `admission.task_hold_why` (the bridge's hold for heirs and fix rounds) call it; the panel's dispatch endpoint asks `task_dispatch_hold`, which is `task_hold_why` over the same records.
- `rigcore.panel.inbox`: `gates` (`task_closed`, `room_run`, `dispatch_hold`) handed over by review-server. An orphan question whose task is closed is dropped into `closed` (review-server writes one note on the room's card, once). Actions carry `why`; `ask` on a room that cannot run becomes `close` + `newroom`; `decision` has no `dispatch`.
- review-server: `room_run_check` is the one panel-side read of `room_may_run` (resume endpoints, answer endpoint, inbox); `/api/ask` refuses with code and reason (409) before leaving a file; `dispatch_task` refuses a held task (`from_scratch`, the owner's explicit override of a given-up task, is not asked).
- bridge: `panel_answers_ask` asks `room_may_run` and answers `refused` with the reason, which `watchResult` already shows.
- panel: a disabled action prints the server's sentence; `off_no_tree`, `off_room_over`, `off_held`, `a_newroom`, `i_askDead` in en and uk. The split already had a result endpoint (`/api/dash/task-job`, polled by `watchSplit`, a `person` result shown with its reason); `/api/task/split/result` never existed.

# Proof

Tier 1: tests/test_panel_inbox_dead_cards_2026_10_14.py. Tier 2: tests/tier2/test_inbox_api.py (two new tests). The tier-2 test `test_a_finished_room_that_gave_up_is_continued_and_a_running_one_is_refused` fails in the baseline on CT 109 (room_keys: connection refused to the key service), not on this change.
