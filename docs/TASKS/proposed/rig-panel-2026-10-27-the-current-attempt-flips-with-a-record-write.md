---
id: rig-panel-2026-10-27-the-current-attempt-flips-with-a-record-write
project: free-llm-studio
source: measurement
severity: important
priority: P2
estimate_h: 2
depends_on: []
evidence:
  - "CT 109, 2026-10-27: pie-js-untrack-example-bundles has two green attempts on two branches, both review `changes`: 0e114731 (created 10-26 11:00, canvas 10-27 03:16) and 26a4895e (created 10-26 11:56, canvas 10-26 12:07). /api/dash/tasks recommended 0e114731 at ~11:20 UTC and 26a4895e at ~13:40: every rank key ties, and the last one is `updated` = the goal record's file mtime (review-server raw_rows: 0e114731 11:15:14, 26a4895e 11:32:11), which any bookkeeping write moves."
  - "The recommended attempt is what the card names, what the fix sweep starts a round for (admission.fix_round_startable / not_current_attempt) and what the decide door acts on - the exact 'three attempts in one row' failure of rig-bridge-2026-10-27-the-owners-fix-is-accepted-then-silently-skipped."
acceptance: "The tie-break of `attemptrank.pick_recommended_attempt` reads a time no bookkeeping write moves (the room's own last step or its `created`), chosen with the owner; the state model passes the same field (`roles.recommend`); a test replays untrack's two records with a record rewritten after the ranking and shows the same answer."
generated_by: operator agent (one-state)
proposed_on: 2026-10-27
---

# The current attempt flips when a record is written

The model now ranks by the same input as the panel (the record's mtime), so the two agree - on a value that is not a fact about the work.
Which attempt is current must not change because the bridge rewrote a record. Needs the owner's word on "the most recent" (started last,
or worked last).
