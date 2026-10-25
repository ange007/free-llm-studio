---
id: rig-merge-2026-10-22-the-task-close-route-reads-an-attempt-merged-whose-work-never-landed
project: free-llm-studio
source: review
severity: minor
depends_on: []
evidence:
  - "An independent review of F1 step 1 (2026-10-22) read `common/mergetruth.py`: the `task` route (`closed()`, `MERGED:task`) says a room is merged when the base carries a
    commit `file: <slug> merged, task moved to done/` made after the room began whose task-file diff names the room in its `rooms:` line.
    That proves the TASK was closed with this room named in the Outcome - not that this room's own work is in the base."
  - "Why it can matter: an attempt that never landed but is listed in the close commit's `rooms:` line (a sibling attempt that was superseded, or a
    reviewer-less attempt the Outcome names) would read merged. `gone_branch_result` (merge/finish.py) asks the same probe, so a missing branch of such
    an attempt could be answered `already` and its record flagged merged. Not measured on a live record; the review read the code, nothing was run."
  - "Why the route exists: a merge a person made, with the branch and its heads gone, leaves only the close commit as evidence
    (docs/research/2026-10-13-independent-improvement-audit.md); dropping it would send those back to `unknown`."
acceptance: "a test with a close commit that lists two rooms - one whose work is in the base, one superseded and never landed - answers merged for the first and
  not merged for the second; the measured live count of rooms read merged only by the `task` route (merge-crosscheck, read-only) is in the task file; the route
  is kept for a room whose own head, merge commit or patch is in the base, or dropped for the gone-branch proof only, whichever the count supports."
generated_by: review
proposed_on: 2026-10-22
priority: P3
estimate_h: 2
---

# The task-close route can read an attempt merged whose work never landed

See evidence. Decide from a read-only count of the rooms the `task` route alone marks merged on the live records; do not change the route before that count.
