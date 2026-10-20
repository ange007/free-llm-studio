---
id: rig-bridge-2026-10-04-a-finished-room-with-uncommitted-work-is-settled-as-empty
project: free-llm
source: measurement
severity: important
evidence:
  - "Room 4c985b71 (vicus-prod-47-s2-..., panel-dispatched, finished 2026-10-04 01:11 UTC, outcome done) was never
    gated or reviewed. Its tree held 5 changed files (`tree_dirty` = {'vicus': 5}); the branch head stayed at base.
    Its goal record carries `settled_head` = base and `settled_at` 01:30 UTC, i.e. goal-watch decided 'the branch
    carries nothing yet' and settled it for SETTLE_SECONDS (6 h) without `commit_left_work` landing."
  - "The sibling room f66ec078 (same project, 11 minutes earlier) was committed (bc48de2), gated (check green) and
    reviewed within 25 min, so the commit path works; what differs is that the event-triggered pass for 4c985b71
    logged 'інший прохід уже йде - виходжу' three times and the pass that did run settled it as empty."
  - "Invoking the gate by hand (`bridge.check_gate_run`) measured the check green on the dirty tree, so the work was
    sound; only the pipeline had stopped."
acceptance: "goal-watch never `settle()`s a finished room whose tree is dirty: the empty-branch settle is taken only
  after `commit_left_work` has run and `tree_dirty` is empty; a test with a finished room, a dirty tree and a base
  head ends in a commit, not in `settled_head`."
generated_by: owner
proposed_on: 2026-10-04
---

# A finished room with work left in its tree can be settled as "empty" for six hours

Evidence above. Found during `docs/research/2026-10-05-small-models-on-concrete-stages.md`.

## Done 2026-10-12

Partly fixed already: `goal-watch.commit_left_work` commits a finished room's tree before the branch is asked, and
`drop_empty_branch` refuses a dirty tree. Closed in code and tests (`tests/test_no_lost_room_work.py`):

- `goal-watch.py` `commit_left_work` records its look at the tree on the goal record (`left_work_state`:
  `clean` / `committed` / `unread` / `refused`, `left_work_at`, `left_work_heads`); the one commit path stays
  `git_commit_task`.
- The empty-branch `settle()` is skipped while `tree_dirty` is non-empty (a refused commit, a key-shaped diff).
- `rigcore.records.work_pending` is the shared predicate for "the bridge has not secured this room's work".
