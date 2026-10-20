---
id: a-task-is-closed-for-a-branch-nobody-merged
project: free-llm
source: measurement
severity: major
status: done
resolved_on: 2026-10-12
outcome: "review-server closes a task file only when the bridge's merged record is backed by git: the room's branch head (or the recorded merge commit) is contained in the base branch; commit message names the sha"
evidence:
  - "2026-10-12, pie-js room 4301e134 (task pie-js-12-s4-element-save-load): outcome done, mergeok true, never merged, branch not in `future`. review-server actions log: `2026-10-11 08:02:40 task closed 4301e134 ... (the room reported done, and the gate said yes ...)` and again `2026-10-12 06:22:54` right after the operator reopened it - commits 33bc19c and 4098154 with the message `merged, task moved to done/`."
  - "Since 2026-10-11 a task file in done/ stops every room on that task (rigcore.common.taskdone), so the false close blocked the redo."
acceptance: "done + gate open but unmerged: file stays; merged + branch contained in base: moved with `merged at <sha>`; merged tag but branch not in base: file stays and `task NOT closed` is noted"
---

# What was wrong

`close_task_on_verdict()` moved the file when `merged OR (outcome done AND gate open)`, and always wrote
"merged, task moved to done/". "Room said done + gate open" is a request to merge, not a merge.

# What changed

- `review-server`: `work_landed_in_base()` is the one proof (branch head, else the recorded `mergedhead` /
  `mergedcommit`, is an ancestor of `base_branch()`); `close_task_on_verdict()` closes only on `merged` plus that
  proof, writes `file: <task> merged at <sha>, task moved to done/`, and notes `task NOT closed` when the tag is not
  backed by git. Done + gate open alone does nothing.
- `rigcore/records.py`: `merged_head` / `merged_commit` are mirrored as tags so review-server can prove a squash merge
  whose branch is deleted.
- Sweep: `throughput_done_commits()` reports `in_base` per closing commit (report only, no revert); its regex reads
  both message shapes.
- `rigcore/merge/finish.py` and `conflicts.py` write the old message only inside the integration worktree of a real
  merge, so they are unchanged.
