---
id: rig-panel-2026-10-22-close-task-on-verdict-runs-git-on-every-dash-render-for-mergedgit-rooms
project: free-llm-studio
source: review
severity: minor
depends_on: []
evidence:
  - "An independent review of the cheap F1 step 3 readers (2026-10-22): `panel/taskwrite.py` `close_task_on_verdict` now reads `mergetruth.tags_merged(have)`,
    which is true for a room git proved merged (`mergedgit`), where the old test read only the merge step's `merged` tag. `close_task_on_verdict` runs on
    every `/api/dash` task render (`panel/dash_tables.py`, once per room). For a `mergedgit` room whose task file is still open it now goes on to its git
    checks (is the head in the base, does the base hold the close commit) on every render until the file is closed, where it used to return early."
  - "Not measured: how many open task files sit under a `mergedgit` room on the live rig, nor the cost of one render. The review read the code; nothing was run."
acceptance: "the count of open task files under `mergedgit` rooms and the cost of one /api/dash render with and without them are measured (read-only) and written in
  the task; if the cost shows, a room's answer is kept per head for the process (as `mergetruth.merged_cached` does), proven by a test that counts the git calls over
  two renders; if it does not, the task is closed with the numbers."
generated_by: review
proposed_on: 2026-10-22
priority: P3
estimate_h: 2
---

# close_task_on_verdict may run git on every dash render for mergedgit rooms

See evidence. Measure first; the fix, if any, is a per-head memory, not a rule change.
