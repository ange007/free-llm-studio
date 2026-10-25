---
id: rig-supervise-2026-10-24-a-room-that-edits-without-testing-is-nudged-at-the-merged-rooms-rank
project: free-llm
source: operator
severity: major
status: done
resolved_on: 2026-10-25
outcome: "nudge_test_stretch replaces nudge_missing_tests: a room whose stretch since its last check (with an edit) reaches the ACTION_BUDGET_PERCENT-th rank of merged rooms test_stretch stamps is told once naming its check tool, then after another N; backfilled by rig/action-stamp-backfill; the 14-day read of failed rooms stretch p50 is still to do"
priority: P2
estimate_h: 3
depends_on: []
evidence:
  - "Measured on CT 109, 2026-10-24, task rooms of the last 30 days with their conversation events: the longest run of actions after a file edit with no test-tool call (run_tests, run_unit_spec, run_phpunit, run_e2e, any `serverkit*` prefix). 44 merged rooms: p50 8, p90 43, max 87; 4 never ran a test tool. 46 failed rooms (rejected or cut short): p50 46, p90 252, max 657; 10 never ran a test tool (3c978745: 482 actions, a483c5e0: 286, 19b22324: 218, d1b5c1df: 207)."
  - "The nudge that exists, `supervise.nudges.nudge_missing_tests`, is PHP-only (`/app/` or `.php` paths), fires after 2 edits, knows only run_tests/run_phpunit and speaks once: not universal and not from data."
acceptance: "(1) A task room whose current stretch of actions since its last test-tool call, with at least one file edit in it, reaches N gets one nudge naming the test tool of its own check (`prompts.check_tools`), then again only after another N; (2) N is read from data, never written: the PERCENT-th rank of that stretch over the merged, not heir-assisted rooms of the last DAYS days (stamped on each goal record like `actions`, with a backfill from the events), the step limit while fewer than MIN rooms say it - the same shape as `common.actionbudget`; (3) it replaces `nudge_missing_tests` (one nudge for one question); (4) tests, and a read of the next 14 days: failed rooms' stretch p50 before and after."
generated_by: operator
proposed_on: 2026-10-24
---

# A room that edits without running its test is nudged at the stretch merged rooms needed

Split out of rig-dispatch-2026-10-21-a-stage-that-burns-rooms-is-split-again-not-reopened (its acceptance (3)): that change cut burned stages smaller;
this one is the nudge inside a room. It did not fit cleanly there: the stretch has to be stamped per room (the loop sees a window of events, not the
whole room) and read back as a budget, which is a second `actionbudget`-shaped module with its own stamp and backfill.
