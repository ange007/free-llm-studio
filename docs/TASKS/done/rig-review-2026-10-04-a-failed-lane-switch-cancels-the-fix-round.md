---
id: rig-review-2026-10-04-a-failed-lane-switch-cancels-the-fix-round
project: free-llm
source: measurement
severity: high
evidence:
  - "bridge log 2026-10-03 22:23:28 `правки: 0877cd56: раунд не пішов (switch_failed, рівень strong)`; 2026-10-04 00:17:33 `правки: a8d917b9: раунд не пішов (switch_failed, рівень strong)`. Neither room received any review fix; both stayed at `changes`."
  - "`rigcore/review/reviewer.py:845-853` (`auto_fix_round`) and `:937` (`escalate_implementer`) return False on `switch_failed`; `rigcore/lanes.py:388-435` (`rotate_worker`) takes `failed = rounds + 1` from the shared `auto_fix_rounds`, so one hygiene round makes the first review fix a second failure and forces the switch."
  - "`recovery: ... switch_llm review -> reasoning не приліпилось`, `lane wait: лейн review відсутній у роутері - чекаю до 60 хв` for 0877cd56."
acceptance: "When the lane switch fails, the fix round is still delivered on the room's current lane, the failure is recorded in `model_switches`, and the card says so. A unit test with a stubbed `switch_and_verify` returning False shows `deliver_review` called and `auto_fix_rounds` incremented. `failed` in `rotate_worker` counts review fix rounds only."
generated_by: rig-triage
proposed_on: 2026-10-04
---

# A failed lane switch cancels the fix round

The ladder wants a stronger lane after two failed rounds, but a switch that does not take is treated as «no round».
The room is left with an unanswered review and nothing else tries. Staying on the current lane is always better
than sending nothing. The ladder arithmetic should also stop counting hygiene and regression rounds as failures
of the model (see the shared-budget task).

## Closed 2026-10-11

Fixed by 3690fd84 (archive: «fix: the rig bugs that kept reviews from ever approving a branch») (item 2: a lane switch that does not take no longer cancels the fix round; it goes on the current lane and the failure is recorded; auto_fix_rounds counts review rounds only, via rigcore/common/fixbudget.py); tests/test_a_failed_lane_switch_does_not_cancel_the_fix_round.py and tests/test_fix_rounds_are_counted_per_kind.py.
