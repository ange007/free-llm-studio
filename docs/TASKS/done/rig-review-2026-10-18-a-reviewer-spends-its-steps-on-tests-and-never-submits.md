---
id: rig-review-2026-10-18-a-reviewer-spends-its-steps-on-tests-and-never-submits
project: free-llm
source: operator-audit
severity: major
priority: P1
estimate_h: 2
depends_on: []
evidence:
  - "Reviewer room 180df90e (kontrl-api-40-push-notifications-have-no-endpoint, 2026-10-18): 515 events, terminal 97 calls, run_tests 22,
    one call to a tool `invoke` that does not exist ('Tool invoke not found. Available: [terminal, submit_rev...'), then
    ConversationErrorEvent 'Agent reached maximum iterations limit (80).' No submit_review call. The task needed a second reviewer (cdb11371)."
  - "The same room's panel row: review_rounds 0, calls 145, status paused; the task waits on a review that the first reviewer spent entirely on
    re-running tests."
acceptance: "(1) A reviewer is told, at a fixed share of its step limit (for example 60% and 85%), how many steps remain and that it must submit a
  verdict with what it has; the message comes from the existing nudge path (rigcore/supervise/nudges.py), not a new loop. (2) A reviewer that ends
  on max_steps without a verdict is recorded as void (not as a review), and the next reviewer's brief carries the first one's last test result so
  it does not re-run the same suite from scratch. (3) Repeated identical run_tests calls with no file change between them get the existing loop
  nudge. (4) Tests for each, including the 180df90e shape (80 steps, 22 test runs, no submit)."
generated_by: operator-audit
proposed_on: 2026-10-18
triage: "Implemented on branch fix/reviewer-submits (not installed; no live proof yet): see Triage 2026-10-18 below (2026-10-18)"
---

# A reviewer spends its steps on tests and never submits

A reviewer room has a small step limit (80). One reviewer ran the suite 22 times, tried a tool that does not exist, and reached the limit
without a verdict. Nothing told it the limit was near, so the task waited for a second reviewer that started from zero.

## Triage (2026-10-18)

Implemented on branch `fix/reviewer-submits` (from `installed`); deploy = rigcore install. Read against the real event log of 180df90e on CT 109:
the room hit `MaxIterationsReached` at step 82, went `error`, and ten minutes later the stale-reviewer nudge ("your verdict was text") woke it for 39
more steps with no verdict; its 22 test runs were 13 of one filter and 9 of a probe it wrote itself, with other calls in between.

1. Budget. `supervise/reviewpace.py` (`pace_reviewers`, called from `loop._fast_passes`) runs `nudges.nudge_budget(role=reviewer)` for every `running`
   reviewer: the same `BUDGET_RUNGS` (50, 75, 90 percent), reviewer wording (`budget_hint_reviewer`: "N of M steps used, K left. Submit your verdict
   now ... Run no more tests"), state kept on the reviewer's goal record. For 180df90e that is steps 40, 60 and 72 of 80.
2. Void round. `review/verdict.reviewer_verdict` returns `no_verdict` when the newest act is `MaxIterationsReached` (`room.max_steps_stop`);
   `landing.land_reviewer_verdict` skips the "verdict was text" nudge, lands a void round (`void_why: max_steps`, no round counted,
   `retry_void_round` starts the next reader), and says so on the task card (`review.reviewer.max_steps*`). The reviewer's last test run is kept
   (`review/spent.py`, `review_carried_test`) and `brief.build(carried=...)` puts it in the next brief while the head is the same. The watchdog's
   retire path keeps it too.
3. Loop. `common/testruns.repeated_run` reads a room's events: the same test call (timeout, worktree and `--in` ignored) made three times since the
   last edit. `supervise/testloop.nudge_repeated_tests` sends the existing loop advice (`stall.loop_advice`, reviewer tail `loop_tail_reviewer`), from
   `loop._watch_run` for rooms and from `reviewpace` for reviewers. Said again only after three more runs of the same call.
4. Tests: `tests/test_reviewer_submits.py`, with the 180df90e shape (80 steps, 22 test runs, an `invoke` call, the limit, no submit).

Not proven live: that the three rungs reach a real reviewer through `room.inject` (cool-down 120 s may merge two messages into one), and that
`retry_void_round` starts a reader whose brief carries the block on a real max_steps end. Rule added to docs/OPERATOR.md section 4.

## Closed 2026-10-19

On `installed` (291b762b (archive: «review: a reviewer is paced, a step-limit end is a void round…»), d9696155 (archive: «review: a reviewer that a message resumed is not stopped at its step…»); merge 8962aea5 (archive: «Merge branch 'fix/reviewer-submits' into ship/rvs»), 2026-10-18; code installed as release f8f4cf43 (archive: «Merge branch 'fix/paused-room-reason' into ship/pr») in `/usr/local/lib/free-llm/.rigcore-releases/` on CT 109): rigcore/supervise/reviewpace.py (budget rungs at 50/75/90 %, reviewer wording),
void round on `MaxIterationsReached` with the last test run carried into the next brief, repeated-test loop nudge; tests/test_reviewer_submits.py (the 180df90e shape). Acceptance is the four code/test clauses. Live
still unproven for a reviewer specifically: no reviewer has run since the install, so none has been paced yet (the same `nudges.nudge_budget` path is live for work rooms: three conversations on CT 109 carry `budget_told` 1-3 in the bridge state).
