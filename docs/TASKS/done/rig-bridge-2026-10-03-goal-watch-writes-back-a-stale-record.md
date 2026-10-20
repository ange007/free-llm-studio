---
id: rig-bridge-2026-10-03-goal-watch-writes-back-a-stale-record
project: free-llm
source: independent-review
severity: major
depends_on: []
evidence:
  - "goal-watch.py:488 loads `row` from the goal file. In the same pass hygiene_auto_fix,
    autofix_gate_run, validate_gate_run (saves validate_ok/validate_line, rigcore/gate/validate.py:168,
    200) and pre_review_gate save the record through rigcore.records.save_goal. goal-watch then writes its
    own stale `row` back with save_row at goal-watch.py:563, 573 and 596 (reviewer start), then 617-691
    (verdict landing)."
  - "save_row (goal-watch.py:23-29) is a plain open(path,'w') + json.dump: not atomic, and exceptions are
    swallowed. records.write_row documents the same truncation risk (rigcore/records.py:427)."
  - "validate_gate passes when validate_ok is None ('validate ще не міряно', rigcore/gate/validate.py:221).
    So an overwritten validate result opens the merge condition until the next pass re-measures."
  - "Round budget: AUTO_FIX_ROUNDS_MAX=2 (rigcore/common/config.py:440), yet review rounds per room are
    median 1.5, p90 11, max 17 (78 goal records since 09-16)."
  - "Two verdict consumers: goal-watch.py:600-700 re-implements collect_reviewer_verdicts /
    land_review_round (bridge.py:9978) with a hard-coded 2-round handoff, no arbiter, and no
    review_models."
  - "review_ok is set at rigcore/review/reviewer.py:950, bridge.py:4977, 8871 and goal-watch.py:689 and
    is never cleared when the branch head moves; review_head is recorded only for changes/diagnosis
    (reviewer.py:961-964)."
acceptance: "(1) No code path in goal-watch writes a goal record from a copy read before a rigcore
  helper saved it. Every write is a read-modify-write through rigcore.records under one per-record lock,
  proven by a unit test that runs validate_gate_run between goal-watch's read and write and still finds
  validate_ok on disk. (2) Exactly one function lands a reviewer verdict. (3) review_ok is bound to
  review_ok_head and reads as false when the branch head differs, proven by a unit test and by merge_allowed
  refusing an approved-then-changed branch. (4) Over the next 10 reviewed rooms no goal record shows
  auto_fix_rounds or review_rounds above the configured maximum plus one escalation."
generated_by: independent-review
proposed_on: 2026-10-03
---

# goal-watch writes back a stale record

## Why

The rig's protections live in the goal record: the round budget, the validate result, the hygiene head and the review head. goal-watch overwrites them with a copy it read before its own helpers updated them. That makes the round budget unenforced (rooms reach 17 review rounds against a budget of 2) and can reopen the validate gate.

A second verdict consumer with different limits makes the loop count depend on which process saw the verdict first. An approval that survives new commits lets an unreviewed change merge.

## Stages

- **s1: one write path.**
  - Replace `save_row` with `rigcore.records.update_goal(cid, fn)`. It takes an flock on `<cid>.goal.json.lock`, reads fresh, applies `fn`, and writes atomically through `write_row`.
  - Convert the 22 `save_row` sites in goal-watch to small field updates.
  - Add a unit test for the interleaving in the acceptance.
- **s2: one verdict consumer.**
  - Delete goal-watch's own verdict landing (`goal-watch.py:600-700`) and call the bridge/rigcore `land_review_round`.
  - Keep goal-watch's role as the "start a reviewer" pass only.
  - Delete the `if False:` auto-merge block (`goal-watch.py:715-745`).
- **s3: approval is per head.**
  - Record `review_ok_head` when `review_ok` is set, from the same `branch_head` read at `reviewer.py:958`.
  - `merge_allowed` and `automerge_conditions` treat `review_ok` as false when the head differs, except when the only new commit is the bridge's own `git_commit_task` of left work. In that case the diff of that commit goes through a re-review.

## Out of scope

- Moving goal-watch into the events loop: `rig-core-2026-09-29-step-18-the-events-loop-moves-and-bridge-py-becomes-an-entry-point`.


## Outcome

Proven cause (2026-10-03, by running the old file): goal-watch read `row` once at the top of its pass, helpers
(`validate_gate_run`, `hygiene_auto_fix`, `autofix_gate_run`, `pre_review_gate`) saved the record through
`records.save_goal`, and goal-watch then wrote its own copy back with `save_row` (`open(path, "w")` + `json.dump`).
On the pre-fix file the whole-pass test loses `validate_ok` (`KeyError: 'validate_ok'`) and the fix-round count.
The pass also landed reviewer verdicts itself (hard-coded 2 rounds, no arbiter, no `review_models`) beside the
bridge's `collect_reviewer_verdicts`, and `review_ok` was never tied to a head.

Fix:
- **s1 one write path.** `rigcore.records.goal_lock` (flock on `<cid>.goal.json.lock`, re-entrant per thread) and
  `records.update_goal(cid, fn)` (read fresh, apply, atomic `write_row`, all under the lock; failures logged, not
  swallowed). `save_goal` takes the same lock for its write. goal-watch's `save_row` is gone: every write is
  `put(cid, row, *fields)`, which writes only the fields the pass changed over the fresh record and refreshes the
  local copy; `reload_row` re-reads after the helpers. The 22 sites and the three raw `json.dump` writes are converted.
- **s2 one verdict consumer.** `reviewer.land_reviewer_verdict(rcid)` (per-task landing lock + `verdict_taken`
  re-read under it; a second caller lands nothing; a verdict written as text gets the one tool nudge first) is called
  by both `collect_reviewer_verdicts` and goal-watch. goal-watch's inline landing and the dead `if False:` merge block
  are deleted.
- **s3 approval per head.** `land_review_round` writes `review_ok_head` beside `review_ok`;
  `policy.review_approval_stale` / `merge_allowed` refuse an approval whose head differs (the bridge's own commit of
  left work included: its diff goes back through a review), an overrule and a record without `review_ok_head` are not
  bound, a bound approval whose head cannot be read is refused but not thrown away; `reviewer.drop_stale_approval`
  clears it so the next pass reviews the new head.

Tests (fail on the old code, pass on the new; run on LXC 109, slot `goalwatch-bugs` vs `goalwatch-old`):
`tests/test_goal_watch_writes_back_a_stale_record.py` (15 tests, all failing on the old code: the interleaving with the real `put`, the lock held
inside `update_goal`, no deadlock for a nested `save_goal`, one landing and a second caller landing nothing,
`review_ok_head`, `merge_allowed` refusing approved-then-changed, overrule/legacy/unreadable-head cases) and the
whole-pass test in `tests/test_goal_watch_stops_measuring_dead_rooms.py::test_a_validate_result_saved_mid_pass_...`.

Not yet proven: acceptance (4), "over the next 10 reviewed rooms no record shows `auto_fix_rounds` or
`review_rounds` above the configured maximum plus one escalation", needs the install and ten rooms. Read it with
`python3 -c` over `run-snapshots/*.goal.json` (fields `auto_fix_rounds`, `review_rounds`, `escalated`). The exception
from the task text that a bridge `wip:`/left-work commit does not invalidate the approval was NOT taken: every head
change re-reviews (stricter; one extra review per left-work commit).
