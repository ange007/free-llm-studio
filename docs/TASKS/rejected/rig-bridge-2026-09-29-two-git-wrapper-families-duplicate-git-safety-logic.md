---
id: rig-bridge-2026-09-29-two-git-wrapper-families-duplicate-git-safety-logic
project: free-llm
source: measurement
severity: important
evidence:
  - "devtools-stacks/oh-telegram/bridge.py owns one family of git helpers: git_secrets_in_staged (9896), git_commit_task (10110), git_start_branch (10678), git_finish_branch (12592), git_changes/git_commits/git_commit_changes/git_diff (19196-19216)."
  - "devtools-stacks/host-scripts/review-server owns a second, unrelated family: git_in (72), git_ok_in (87), git_ok (105) — its own 'run git safely in a project dir' wrapper, independent of bridge.py's."
  - "The rig-architecture skill documents git_finish_branch() as the sole gate for a merge ('it refuses when the main tree is dirty, unless the dirt is CR-only') — a safety rule that lives only in bridge.py's family; review-server's family has no equivalent and does not need one for its own (read-only: status/diff) purposes today, but a future review-server write path would either need to duplicate the CR-only-dirt logic a third time or reach across into bridge.py's module, which the two are not currently structured to allow."
acceptance: "This task is not itself the fix (see 'what changes' below); it is accepted once the filed bridge.py split task (rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app) explicitly names review-server's git_in/git_ok/git_ok_in family as a consumer of whatever git-safety module the split produces, i.e. the design doc or first commit of that split lists review-server as a second caller, not just bridge.py's own internals."
generated_by: measurement
proposed_on: 2026-09-29
---

# Two git-wrapper families duplicate git-safety logic

## Why
`bridge.py` and `review-server` each independently reimplement "run git safely in a project directory."
Today the two do different things (bridge.py's family does full lifecycle: commit, branch, merge, with
the CR-only-dirt safety rule baked in; review-server's family is read-only: status, diff, log for
display), so this is not yet a bug. But it means the one safety-critical rule the architecture skill
calls out by name — merges refuse on a dirty tree unless the dirt is CR-only — lives in exactly one of
the two families, and the moment review-server needs a write path (or bridge.py needs a read-only
display helper review-server already has), the choice will be either duplicate the logic a third time or
reach across module boundaries that were not designed for it.

## What changes
Nothing is changed by this task directly — it is a design note, not a code change, because the right fix
depends entirely on how `bridge.py` gets split (already filed and higher-priority). What changes is that
the split's design explicitly considers review-server's `git_in`/`git_ok_in`/`git_ok` as a second
consumer of whatever git-safety module comes out of the split, so the two families converge on one shared
module instead of the split producing a bridge.py-only package that review-server still can't use.

## Out of scope
- Doing the bridge.py split itself — tracked by `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`.
- Any change to review-server's own structure — tracked by `rig-panel-2026-09-29-the-panel-server-carries-its-whole-front-end-as-python-strings`.
- Changing the CR-only-dirt merge rule itself.

## Depends on
`rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app` (bridge.py split — this task's
acceptance criterion is a condition on that task's design, not independent work).

## Closed 2026-10-13 (triage): merged into rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app

Every requirement and acceptance item was carried to the target under `## Merged from rig-bridge-2026-09-29-two-git-wrapper-families-duplicate-git-safety-logic.md (2026-10-13)`.
