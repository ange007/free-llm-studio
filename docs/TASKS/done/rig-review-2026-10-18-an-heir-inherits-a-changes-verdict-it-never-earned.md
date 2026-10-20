---
id: rig-review-2026-10-18-an-heir-inherits-a-changes-verdict-it-never-earned
project: free-llm
source: operator-audit
severity: major
priority: P1
estimate_h: 1.5
depends_on: []
evidence:
  - "pie-js-32-filter-entries-recomposite-the-whole-stack-s2-cache-paint-stack, 2026-10-18 (attempts agent, read-only on CT 109): the task had one real review rejection. The heir inherited the carried `changes` verdict and the predecessor's failure counts; the stale-changes sweep started a round at 01:51 on the last-chance rung; a calls-ceiling cut then parked the task at 03:17 (ladder). The heir's own review landed `ok` more than an hour later. No bridge line for ad90de1a shows a second real rejection."
  - "So the ladder park the owner sees in the inbox ('every rung rejected this stage') counts a rejection the heir never received, and the last-chance rung was spent on it."
acceptance: "(1) An heir starts with no review verdict of its own: the carried findings go into its brief, but `changes` counts only when a review of the heir's own head says so. (2) Failure counters that decide the ladder/park (rounds, rungs, calls ceiling) count the heir's own work; the predecessor's are shown as history, not added. (3) A park made on carried counts is lifted when the heir's own review is `ok` on the current head. (4) Tests for each, including the pie-js-32-s2 sequence."
generated_by: operator-audit
status: done
resolved_on: 2026-10-18
outcome: "items 1, 3 by 050bc96c (archive: «attempts: an heir's carried record is no second room; SPLIT only when…») (has_own_review, sweep skip, own-only attempts, park lift on the heir's own ok). Item 2 closed by branch fix/heir-own-ladder: the ladder keys (model_ladder, model_failures, model_attributed, ladder_state) left CARRY_KEYS; _hand_over writes the chain's as ladder_history (ladder.fold_history), rotate_worker decides on the heir's own rejections and reads the history only to keep a failed lane / a failed model family out (same_served_model avoid); task-level readers (reached_lane, start_lane, state_of) read ladder.task_view; records made before are read as history with no migration. Tests: tests/test_heir_own_ladder.py (pie-js-32-s2 sequence, first own rejection, failed-model skip, pre-split record). Proven by tests only; not yet observed on a live heir."
triage: "Mostly fixed by 050bc96c: has_own_review, sweep skip, own-only attempts and a park lift on the heir's own ok, tests in test_attempts_split_or_park; open: ladder_state, model_ladder and model_failures are still in CARRY_KEYS (handover.py:1131; common/attempts.py:69-81 reads the undated ones as an heir's own only for a non-heir). The chain calls count is carried on purpose (callceiling.chain_total walks inherit_of back to the last review approval), so item 2 is closed for the calls ceiling (2026-10-18). Then closed for the ladder too (same day): see outcome."
---

A room that continues another inherits its `changes` verdict and failure counts, so the ladder can park a task on a rejection the new room never got.
