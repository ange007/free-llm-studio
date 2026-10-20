---
id: rig-review-2026-10-04-the-reviewer-watchdog-ignores-stuck-reviewers
project: free-llm
source: measurement
severity: high
evidence:
  - "Reviewer rooms f2f056fd (for 6f0a390a, last event 2026-10-03 23:47) and 771df0f5 (for d26bb8f8, 22:40): canvas `execution_status: stuck`, 0 gateway calls, three `Your last response did not include a function call` replies after the one verdict nudge. Goal records: `reviewer_stuck_since` empty, `verdict_taken` unset. 6f0a390a still carries `review_cid` 652d8616."
  - "`rigcore/review/reviewer.py:1306`: `if status not in (\"error\", \"idle\"): ... continue` - `stuck` is skipped, so no retry, no `retire_reviewer`, no `review_cid` pop."
  - "`reviewer.py:634-651` `verdict_nudge_once` asks once and nothing falls back to another review lane."
acceptance: "The watchdog treats `stuck` like `error`; a reviewer stuck for `REVIEWER_STUCK_GRACE_MINUTES` is retried once, then retired, its parent's `review_cid` cleared and the next review lane tried (`next_review_lane`). After two empty replies the reviewer is retired without waiting the grace. A unit test with a stuck canvas status shows retire + unlink. Both rooms f2f056fd and 771df0f5 are cleaned up by the first pass after deploy."
generated_by: rig-triage
proposed_on: 2026-10-04
---

# The reviewer watchdog ignores stuck reviewers

A reviewer that returns empty messages ends up `stuck`, which the watchdog never looks at. The lock on the parent
(`review_cid`) refuses any new reviewer, so the task cannot get a verdict for hours.

## Closed 2026-10-11

Fixed by 3690fd84 (archive: «fix: the rig bugs that kept reviews from ever approving a branch») (item 6: the reviewer watchdog handles stuck - retire, release review_cid, one retry on another lane) in rigcore/review/lifecycle.py; see also 489bc9f1 (archive: «fix: a reviewer conversation that stops mid-review is retried once…»).
