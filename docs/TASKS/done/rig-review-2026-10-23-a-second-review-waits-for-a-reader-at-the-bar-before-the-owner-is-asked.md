---
id: rig-review-2026-10-23-a-second-review-waits-for-a-reader-at-the-bar-before-the-owner-is-asked
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "devtools-stacks/rig-core/rigcore/review/start.py:489-493: when neither another model nor the author's own model reaches the bar at the moment of the ask, `second_review` marks `none` and sends the owner's card at once; `none` is final for that head (start.py:444, and `sweep_second_review` never retries `none`)"
  - "Goal records 2026-10-23: 3 of 3 approvals of the day were refused with merge_code weak_approval (rooms 3059ae98 pie-js-30-s4, 47b80640 vbb-history-undo-orphans-selected-element, 522f75d0 pie-js-restore-playground-package); the reader that served was openai/Qwen3.8-27B (rating 70.7, author 77, tolerance 5), review_strength_info.picked_model was gemini/gemini-3.8-flash"
  - "In 47b80640 and 3059ae98 review_second_since equals review_second_tried_at: the second review was decided `none` in the same second it was asked, with no retry"
  - "Gateway day of 2026-10-23: the review lane's head gemini/gemini-3.8-flash served 19 calls with 4 failures and 14 HTTP 429 lines in the litellm journal, while openai/Qwen3.8-27B served 71 review calls through review-fb5 - the head that reaches the bar was away for minutes, not for the day"
  - "Merged on 2026-10-23 by the rig: 0; the two refused rooms wait for the owner (next_actor owner on /api/now)"
status: done
resolved_on: 2026-10-23
outcome: "second_review keeps a pending ask while a route of a review lane carries a reader at the bar (independence.bar_reachable), asked again every SECOND_RETRY_S until SECOND_PENDING_MAX_S; none and the card at once only when no route carries one; narrow suite 66 passed on CT 109 (4 new tests); not shipped yet"
acceptance: "tests/test_weak_reviewer_approves_alone_2026_10_21.py::test_a_second_review_with_no_reader_at_the_bar_stays_pending_until_the_wait_runs_out fails before the change and passes after it (no reader reaching the bar now -> state `pending`, asked again by sweep_second_review every SECOND_RETRY_S; `none` and the owner's card only after SECOND_PENDING_MAX_S), and the rest of that test file stays green."
check: "python3 -m pytest -q tests/test_weak_reviewer_approves_alone_2026_10_21.py"
generated_by: agent
proposed_on: 2026-10-23
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/review/start.py, tests/test_weak_reviewer_approves_alone_2026_10_21.py
---

# A second review waits for a reader at the bar before the owner is asked

A weak approval asks for a second review on a model at the bar. Today the ask reads the lanes once: if at that second no model at
the bar heads a lane (the review head was rate limited, evidence 4), the record turns `none` and the owner gets a card (evidence 1, 3).
All three approvals of the day went that way and nothing merged (evidence 2, 5). The rule already has a bounded wait for "could not
start" (`pending`, `SECOND_PENDING_MAX_S`); "no reader at the bar right now" is the same kind of transient answer and should use it.

## What changes

1. `tests/test_weak_reviewer_approves_alone_2026_10_21.py`: add the test named in the acceptance (stub `pick_for_task` to return a model
   under the bar twice, then one at the bar; assert `pending`, then a started reviewer, and no card in between) and one for the end of the wait
   (`none` and `review.reviewer.weak_none` after `SECOND_PENDING_MAX_S`).
2. `devtools-stacks/rig-core/rigcore/review/start.py` `second_review`: where it now marks `none` because neither pick reaches the bar
   (lines 489-493), keep `pending` with `review_min_rating` set and return; the existing `if now - since >= SECOND_PENDING_MAX_S` branch at
   the end stays the one place that gives up. `sweep_second_review` needs no change: it already re-asks `pending` every `SECOND_RETRY_S`.

## How to verify

`python3 -m pytest -q tests/test_weak_reviewer_approves_alone_2026_10_21.py` on CT 109: the new tests fail first, pass after the change.

## Out of scope

The bar itself (floor, author tolerance), the review lane's order, `rejudge_refusal`, the merge gate's wording.
