---
id: rig-review-2026-10-10-a-fix-round-waits-behind-new-dispatches
project: free-llm
source: measurement
severity: high
evidence:
  - "880cacb2 (pie-js-25-s1): review round 1 at 21:43 on 2026-10-08 -> `правки чекають - components/pie-js: кімната(и) 7a5be8e8, 2661314b тримає місце (ліміт 2)`; both holders were FRESH dispatches of other tasks (pie-js-13, pie-js-24-s18). The fix round went out at 23:07, 1h24m later, by the hourly sweep."
  - "8e3e47c9, 92a814c9, 4be7d8c9 (pie-js, reviewed 2026-09-30): since 2026-10-07 each skipped 57x `дерево нечисте (злиття в базу дасть конфлікт)` and 16x `місця немає ... (ліміт 2)`; a1f3492c: `раунд не пішов - лейни зайняті: 3 з 3` (the three were its own stray reviewers, fixed in da632a78 (archive: «fix: a task's review state follows the task - heirs keep the budget…»))."
acceptance: "A fix round of a reviewed room takes the project place before rig-autodispatch opens a new room of another task (the dispatcher holds a project while a `changes` verdict on it waits for its round), and a branch whose merge into the base would conflict gets a rebase-or-resolve round instead of an indefinite skip. Measured on a replay of the bridge log: no fix round waits more than one sweep for a place taken by a newer dispatch."
generated_by: rig-triage
proposed_on: 2026-10-10
---

# A fix round waits behind new dispatches

`may_start` treats a review fix round and a brand-new room the same way; the dispatcher fills the project's places
with new tasks between the verdict and the round, and the round waits for the hourly sweep. A branch the base has
moved away from (merge-tree conflict) is skipped every hour forever. Both turn a finished review into nothing.

## Closed 2026-10-11

Fixed by 40f3583e (archive: «fix: a waiting fix round gets a freed lane before a new task, and a…»), b89a0f58 (archive: «fix: name the bridge's waiting-rounds reader apart from the shared…»), 6af1b816 (archive: «fix: a reviewed room gets its fix round - recommend the attempt with…»). A new room waits behind fix rounds already holding a verdict: devtools-stacks/rig-core/rigcore/common/places.py admit(waiting=...) returns code fix_first (places.py:109-134); rigcore/admission.py:77,128-133 passes the waiting rounds; rigcore/common/parked.py:330 builds the rows; tests/test_fix_rounds_before_new_tasks.py. Conflict half: rigcore/review/sweeps.py:112-121 checks merge_tree_clean and, on a conflict, sends the round with the task to reconcile with the base instead of skipping it. Verified by reading the code at HEAD.
