---
id: rig-repo-2026-09-27-kontrls-moved-task-file-keeps-un-committing-itself
project: kontrl
source: measurement
severity: minor
depends_on: []
evidence:
  - "measured 2026-09-27 on the app host (192.168.1.247): kontrl's canonical checkout on master has
    ` D docs/TASKS/kontrl-repo-35-crlf-drift.md` and `?? docs/TASKS/done/kontrl-repo-35-crlf-drift.md`
    - the same file, byte-identical (md5 95e94b32cf52dc51f32cb962405b16b6 both sides, no CRLF
    involved), moved from docs/TASKS/ to docs/TASKS/done/ on disk but never `git mv`'d or committed."
  - "kontrl's own stash list already carries `stash@{0}: On master: a 09-14 uncommitted move of
    kontrl-repo-35 to done/ blocked its merge`, dated 2026-09-26 - the identical move, at a different
    blob (index 9fdd9b6 there vs 79e49e1 now), was set aside once already and has since recurred."
  - "not CR-only: `git diff --ignore-cr-at-eol` over the whole repo is non-empty (the tracked delete
    shows as a full-file removal, which no CR-ignoring flag suppresses), so rig-apphost-2026-09-27's
    new merge-gate tolerance correctly still refuses this tree - this is a different, real bug, not a
    duplicate of that one."
acceptance: "the process that moves a finished kontrl task file from docs/TASKS/ into docs/TASKS/done/
  (the rig-tasks workflow, or whatever room/step runs it against this project) does it with `git mv`
  and a commit, in kontrl's own worktree, not as a bare filesystem move against the shared canonical
  checkout - proven by: closing one more kontrl task through that workflow and finding the canonical
  checkout's `git status --porcelain` empty afterward, not carrying a D/?? pair for it."
generated_by: measurement
proposed_on: 2026-09-27
---

# kontrl's moved task file keeps un-committing itself

## Why it happened

Found while surveying every project's checkout for CRLF-only dirt for rig-apphost-2026-09-27. kontrl's
canonical checkout was dirty in a shape that looks superficially similar (a task file present at a new
path, dirt on master, blocking a merge) but is not CRLF: the file was moved to `docs/TASKS/done/` on
disk without `git mv`, leaving a plain delete-plus-untracked-add. This is the second time - kontrl's
own stash list holds an earlier, already-set-aside instance of exactly the same move on the exact same
file, from the day before.

Two moves of the same file in two days, un-committed and left on the canonical checkout, is a process
recurring somewhere - most likely whatever step in this rig's task workflow marks a kontrl task "done"
by moving the file, run directly against the shared checkout rather than a room's own worktree.

## Boundaries

- Do not "fix" this by restoring the file to `docs/TASKS/` and calling it done - a task genuinely was
  finished, and the record belongs in `done/`, committed, not reverted.
- Do not fold this into rig-apphost-2026-09-27: that task's merge-gate CR-only tolerance correctly
  leaves this tree refused, and it should keep doing so until this is fixed properly.
