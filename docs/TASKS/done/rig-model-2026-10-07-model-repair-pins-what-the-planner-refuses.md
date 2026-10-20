# model-repair pins what the planner refuses, then fails in a loop

## Why
Measured on 104, 2026-10-07, after the store waves were installed:
- When a lane stops answering, `model-repair` picks a substitute that passed a short tool-call probe and writes `pin_head` into `providers.yaml` (`plan -> gemma26`, earlier `plan -> cloud-fast`, `review -> gemma26`, `code -> condense`).
- Those substitutes have 6,000-7,000-token request caps on lanes that send 70,000.
- The planner now refuses such pins ("pin plan refused: ... does not accept requests of this size", 312bc37 (archive: «fix: a pin passes the gates of the lane it leads, and a pin that…»)). `model-repair` then sees "still dead", exits 1, `model-repair.service` is failed, and the next run pins again. Pins pile up in the policy as comments and entries.
- Before 312bc37 (archive: «fix: a pin passes the gates of the lane it leads, and a pin that…») the same pins led the lanes and made every canvas room on them unloadable (2,628 errors in one evening, two canvas restarts).

## Acceptance
- `model-repair` never chooses a lane's model. When a lane does not answer, it records what it measured (a dead head, a refusal class) as planner input and asks the planner for a re-plan (`gateway_store.request_plan`). The planner's admission (window, request cap, floor, evidence) decides the new head. `pin_head` is written only by the owner.
- When the planner has no admissible head for a lane, `model-repair` says so once, names the lane and the reason, and exits 0. A unit failure is reserved for its own errors.
- The pins `model-repair` wrote are removed from the live policy, and the policy has no `Pin written by model-repair` comment blocks left.
- Tests: a dead lane with only small-window substitutes gives no pin and one notice; a dead lane with an admissible alternative gets a re-plan that leads with it.
- No provider or model names in code.

## Closed 2026-10-11

Fixed by 0f8b8314 (archive: «fix: model-repair asks the planner and never pins; one-shot removal…») (model-repair asks the planner and never pins; a one-shot removal of the pins it wrote) and cbdaadbc (archive: «fix: the no-admissible-head notice is said once, in the summary») (the no-admissible-head notice is said once, in the summary); tests/test_model_repair_asks_the_planner.py.
