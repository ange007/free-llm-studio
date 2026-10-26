---
id: rig-review-2026-10-26-a-static-second-read-that-never-lands-is-retried-every-five-minutes
project: free-llm-studio
source: measurement
severity: minor
depends_on: []
evidence:
  - "Gateway spend log, bridge key, lane `lead`: 1e09d3a4 one call at 2026-10-26 11:03:23Z, aa54c740 two calls 2026-10-25 19:26-19:33Z, each the second review's static read on the author's own model; neither landed a verdict (the agent-pool fallback then started a room)."
  - "Since rig-review-2026-10-26-second-reviews-landed-under-the-bar (review/start.py `second_reader_short`) a fallback pick under the bar starts nothing, so the ask stays `pending` and `sweep_second_review` repeats the same static read every SECOND_RETRY_S (300 s) until SECOND_PENDING_MAX_S (6 h): up to 72 reads of up to two calls each on `lead`."
acceptance: "Measure why the static read on `lead` did not land for 1e09d3a4 and aa54c740 (static review log lines: lane missing, bundle over the cap, no answer, JSON invalid). If it fails the same way again for one head, the next ask of that head does not repeat it (for example: the lane goes on the head's `review_unanswered`, or the static attempt is spaced out), and the record and card still say `pending` honestly. Tests in tests/test_reviewer_answered_by_a_fallback_2026_10_24.py."
generated_by: agent
proposed_on: 2026-10-26
priority: P3
estimate_h: 2
---

# A static second read that never lands is retried every five minutes

The second review's pick may be a one-shot lane (`lead`, `review-static`). When its read does not land, the room is no longer started on a reader under
the bar (the fix this follows), so the record stays `pending` and the sweep asks the same static read again every five minutes for up to six hours.
Not measured: why the static read failed (the bridge log of that time is gone with its restart at 12:22 on 2026-10-26) and whether it fails every time.
