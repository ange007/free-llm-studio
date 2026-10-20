---
id: rig-review-2026-10-04-converge-by-fresh-attempts-selected-by-the-check
project: free-llm
source: research
severity: high
evidence:
  - "OR 2026-10-03 section 3: 66% of review rounds reject (81 of 122), 6% of rejections are followed by an ok (5 of 81), 0 of 39 rooms rejected even once went on to merge."
  - "WRN 2026-10-04: of 13 task rooms 8 never received a review-driven fix round; fix rounds that did run were sent into broken worktrees or judged the same head twice; three reviewers gave three disjoint finding sets on one task."
  - "Agentless (arXiv 2407.01489, Table 4): selection by majority vote alone 25.67%, plus regression tests 27.00%, plus reproduction tests 32.00%, with no review dialogue at all. Trae: regression filter plus one picker 62.8% to 68.2%, and voting degraded as samples grew, so N stays small."
  - "SWE-agent RetryAgent: a new attempt starts fresh with the remaining budget and a chooser picks among attempts (swe-agent.com/latest/reference/agent/)."
  - "SMS 2026-10-05: a small model finishes a 22-75 line stage with a green check in 10-60 calls when the gateway answers, so a second fresh attempt is cheap against a long fix round."
depends_on:
  - rig-review-2026-10-04-hygiene-and-review-share-one-fix-budget (superseded by this task if both are taken; do not do both)
acceptance: "(1) A stage whose check: is red after attempt 1, or whose single review says changes, gets attempt 2 as a NEW room cut from the stage base (not a fix goal sent into the old room), on a lane whose SERVED model (spend log, not lane name) differs from attempt 1; its brief is the stage file plus the failing check output plus at most 5 line-anchored findings. (2) At most 2 attempts per stage; after the second red/changes the stage returns to scout/split to be split smaller or is marked needs-a-person, with both attempts' branches kept. (3) Selection is explicit and recorded on the goal record: green check first, then ok review, then smaller diff. (4) One review call per head; no second review of the same head; a green check whose diff stays inside the stage's files: is not blocked by a review verdict with no line-anchored finding. (5) The code removed: auto_fix_round, review_fix_note, the fix_goals/fix_rounds_history writers, round_regression_check (s1), the goal-watch.py second verdict consumer; AUTO_FIX_ROUNDS_MAX is gone or applies only to attempts (max 2). Net line count of rigcore/review, rigcore/gate/rounds.py and goal-watch.py decreases. (6) Proof in a 109/105 slot, not locally: one stage run with a deliberately red first attempt shows attempt 2 on another served model and a recorded selection; the panel shows attempts, not rounds."
generated_by: rig-research
proposed_on: 2026-10-04
---

# Converge by fresh attempts selected by the check, not by a review dialogue

Source: `docs/research/2026-10-04-orchestration-projects-survey.md`, idea 1.

Today a rejected room is asked to fix its own work in the same conversation, a few times, against findings that change
with every reviewer. The measured result is that almost nothing recovers. The projects that converge do not talk to the
author: they generate a small number of independent candidates, filter them by executable tests, and let one picker choose
among survivors.

This rig already has the executable test (`rigcore/gate/check.py`), stage-sized work (`scout.py`, `split.py`) and the
attempt tags (`attempt/<task>/N`, `refs/rig/best/<room>`). What is missing is to make the second try a fresh room instead
of a fix round, and to delete the fix-round code it replaces.

## Design notes

- New small module `rigcore/attempts.py`: `next_attempt(row)` decides stop / retry / re-split; the dispatcher launches the
  room through the same call that dispatches a stage.
- The lane for attempt 2 is chosen by served model (`rigcore/lanes.py rotate_worker`), to end the "same model on every rung"
  problem from OR section 2.
- Keep the reviewer's existing anchor filter. Findings without a path:line are dropped, as today.
- Cost bound: worst case is two attempts per stage, and attempt 2 only runs after a red result. Do not add more samples:
  Agentless and Trae both show diminishing or negative returns as N grows, and lane capacity is our scarce resource.

## Closed 2026-10-13 (triage): obsolete

Reason: replaced by the rejected-task ladder (common/ladder.py, research 2026-10-12). N-candidates-plus-picker is not built and costs calls
