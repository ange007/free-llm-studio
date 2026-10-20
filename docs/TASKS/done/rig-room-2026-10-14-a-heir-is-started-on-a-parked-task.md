---
id: rig-room-2026-10-14-a-heir-is-started-on-a-parked-task
project: free-llm
source: measurement
severity: high
status: done
resolved_on: 2026-10-14
outcome: "one check, admission.task_hold_refusal, asked by dispatch.start_conversation for every heir, clean round, findings room and fix round; it reads the same rigcore.common.parked rule (owner_hold, file_hold, cleared_epoch) the dispatcher uses, which no longer keeps a copy"
evidence:
  - "2026-10-14: task `foundation-test-15-base-state-runs-only-beside-kontrl` (project libs/@foundation) is parked for the owner. The dispatcher prints: `parked for the owner (rejected): the review rejected 3 rooms of the task (391e548c, ba8ed6fb, 07de3cc8)`."
  - "At 15:30 UTC the bridge created a clean-round heir on it anyway: room c7292616, parent ba8ed6fb, `origin: bridge`. It started work."
  - "The parking, the owner hold and the abandon/stop marks were respected by rig-autodispatch (`judge_task`, `owner_hold`) and by `room_may_run` (merged/closed/retired), but not by any path that ends in `dispatch.create_room` from the bridge: handover `_hand_over`, `lanes`, `hooks.request_clean_round`, `reviewer.findings_task`."
  - "`owner_hold` lived only in the dispatcher script; the bridge could not ask it."
acceptance: "(1) a heir, clean round, findings room or fix round is refused when the task is parked for the owner (any park kind), its file says `blocked_on:` with no `cleared_on:` dated today or later, its file is under docs/TASKS/done/, or an operator stop is on record for the room it would continue. (2) a refusal logs one line, marks the predecessor `task_parked: held` with the reason on its card, and is remembered per task until the task file or the park changes. (3) a person's explicit act (`owner`, a typed /new) may override. (4) the dispatcher imports the one implementation."
---

# What was wrong

Two readers of "may this task get another room?" - the dispatcher's own, and nothing at all on the bridge's creation paths.

# What changed

- `rigcore.common.parked`: `owner_hold` (moved from `rig-autodispatch`, which keeps a thin wrapper that supplies its cached records), `file_hold` (done/ and `blocked_on:`), `cleared_epoch` (moved; the dispatcher aliases it as `parse_cleared_on`).
- `rigcore.admission.task_hold_refusal` (+ `task_file_state`, `task_hold_why`): reads the task file through the canvas shell, adds the operator-stop check, tells a refusal once, marks the predecessor, and keeps `task-hold-refusals.json` (a signature of the file and the park) so the same refusal is not told again.
- `dispatch.start_conversation` calls it next to `task_done_refusal`; a reviewer or resolver is exempt, `owner=True` or `topic_by_caller` (a person) overrides.
- A hold that is itself a predecessor's record (`room X's branch ... approved`) does not mark the predecessor, since the mark would lift that hold.
- i18n: `admission.task_held` (en, uk).

# Proof

tests/test_a_heir_is_not_started_on_a_parked_task_2026_10_14.py (tier 1).
