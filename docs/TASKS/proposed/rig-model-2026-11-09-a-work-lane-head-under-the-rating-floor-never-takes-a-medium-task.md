---
id: rig-model-2026-11-09-a-work-lane-head-under-the-rating-floor-never-takes-a-medium-task
project: free-llm-studio
status: proposed
severity: moderate
source: measurement
estimate_h: 3
files: core/litellm/modelplan/chain.py, core/litellm/modelplan/ordering.py, devtools-stacks/rig-core/rigcore/scout.py, tests/test_a_head_under_the_floor_takes_no_medium_task_2026_11_09.py
check: rig/slot-test <slot> tests/test_a_head_under_the_floor_takes_no_medium_task_2026_11_09.py
evidence:
  - "2026-11-09 (spend log): north-mini-code:free served 167 of 168, 192 of 205, 153 of 160 and 55 of 55 calls of rooms 3b78526c, 37f33b28, 9f95f30f and d48577a3; all four rooms ended as ladder parks."
  - "Its published rating is 22.3 against a floor of about 58 (a review record, room 9ac107fb round 1: the lane floor and the head's rating)."
  - "core/litellm/modelplan/chain.py:700-705 (_book): when no model that clears the lane's floor is free to lead, the planner prints `[!!] NO model that clears the quality floor ... heads it instead` and the under-floor model leads the lane; core/litellm/modelplan/ordering.py:276-286 (below_floor_head) is the detection, and its docstring says such a model leads when nothing that clears the floor can."
  - "devtools-stacks/rig-core/rigcore/common/ladder.py:37-39: the scout rates every task and stage low, medium or high (`complexity:`), and devtools-stacks/rig-core/rigcore/scout.py:475 (_max_route) picks the starting lane from it; nothing there reads whether that lane's head clears its floor."
acceptance: "tests/test_a_head_under_the_floor_takes_no_medium_task_2026_11_09.py (new) fails before the change and passes after it: for a lane whose head is rated under the lane's published floor, the scout's route for a task or stage of complexity medium or high is the next lane up (never the under-floor lane), a low-complexity task still starts on it, and the decision reads only the published rating and floor (no provider or model name); the rest of core/tests/lane-floors-published.py stays green."
---

# A work-lane head under the published rating floor is never chosen for a task of medium or higher complexity

When no model clears a lane's floor the planner still lets a weak one lead (evidence 3), and rooms of any complexity run on it: four rooms were served by a
model rated 22.3 on a floor of about 58, and all four ended as ladder parks (evidence 1, 2).

## What changes

1. `tests/test_a_head_under_the_floor_takes_no_medium_task_2026_11_09.py` (new): the cases in the acceptance, on a fixture pool as in `core/tests/lane-floors-published.py`.
2. `core/litellm/modelplan/chain.py` `_book` and `core/litellm/modelplan/ordering.py` `below_floor_head`: publish the fact with the lane's floor (beside `publish_floors`
   in `lane_rules.py`: a lane flag `head_under_floor` with the head's rating and the floor), so the dispatcher can read it without recomputing.
3. `devtools-stacks/rig-core/rigcore/scout.py` `_max_route` (`lane_for`, `text_route`, and the splitter's `stage_lane_for`, line 507): a task or stage of complexity medium or high whose route is
   a lane flagged `head_under_floor` takes the next lane of the ladder instead; the sentence that says so goes into the route's `why`.
4. Low complexity is unchanged; the decision uses only the published numbers, never a provider or model name.

## How to verify

`rig/slot-test <slot> tests/test_a_head_under_the_floor_takes_no_medium_task_2026_11_09.py`, then `rig/slot-test <slot> core/tests/lane-floors-published.py`.

## Out of scope

The floor's value and how it is derived, the planner's ordering of the chain, the free-model relief (`clears_strict_floor`), local models.
