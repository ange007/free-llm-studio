---
id: rig-model-2026-10-19-a-goal-record-says-nothing-about-commits
project: free-llm-studio
source: agent (Sonnet 5.5)
severity: minor
status: proposed
depends_on: []
evidence:
  - "Measured 2026-10-19 on CT 109 over the 106 goal records: `outcome_bucket` `empty` (no branch, no review round, no test line) is 0 rooms, `committed` is set only by the merge step (30 records) and `left_work_state` is `clean` for 60 of the 74 unmerged rooms, which says the tree is clean and not whether the branch holds a commit. The first-round and outcome ratings (`model-outcomes`, `route-verdicts`, `modelplan.outcome_rank`) therefore count a room that produced no commit and a room that produced a bad one as the same failure."
  - "The task asked for `merged / first-round ok / no-commit` as evidence (rig-model-2026-09-29-the-rig-does-not-rate-models-by-what-their-rooms-achieve); the third is not recoverable from the records without a git walk over worktrees a merge may have torn down."
priority: P3
estimate_h: 2
---

# A goal record says nothing about commits

## What to do

Record, where the bridge already looks at the branch for a review round (`review_head` / `start_head` are on the record), the number of commits the branch holds
beyond `start_head` (`commits_ahead`, set each round, never cleared). `model-outcomes` then adds `no_commit_rooms` per lane and route (a room that ended not merged
with `commits_ahead == 0`), `outcome_rank` prints it beside the merged count, and the analyst can tell "the model wrote nothing" from "the model wrote something the
review rejected".

## Acceptance

- A goal record of a room that reached a review round carries `commits_ahead`.
- `model-outcomes.json` `since.lane_routes[lane][route]` has `no_commit_rooms`, counted only from rooms that carry the field; a record without it counts in neither bucket.
- A test with a fixture record of each kind (no commits, one commit, field absent).
