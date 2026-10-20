---
id: rig-canvas-24-branch-helpers-assume-master
project: free-llm
source: measurement
severity: minor
depends_on: []
evidence:
  - "`branch_load` (bridge.py, next to `branch_summary`) runs `git -C <root> rev-list --count master..<branch>`
    with `master` hardcoded. `components/pie-js`'s real default branch is `main`
    (`git -C /workspace/components/pie-js branch --list master main` inside the `agent-canvas` container
    shows only `main`; its checked-out HEAD is a third branch, `future`) - confirmed live, 2026-09-12."
  - "the failure is silent and reads as 'unknown' rather than an error: `rev-list --count master..<branch>`
    against a repo with no `master` fails with `fatal: bad revision 'master..<branch>'` (or 'unknown
    revision'), and `branch_load`'s own parsing (`for token in reversed(said.split()): if token.isdigit():
    ...`) finds no digit in that error text and returns `None` - which every caller already treats as
    'do not know', not as zero. So nothing crashes and nothing shows a wrong number; it just never learns
    anything about a pie-js branch's real state."
  - "found while verifying rig-canvas-23 (docs/TASKS/done/rig-canvas-23-ask-merge-wired-guarded.md) against
    real live rooms - not fixed there, on that task's own stated boundary (a neighbouring problem noticed
    along the way is not to be attached to the task that found it)."
  - "fix: extended the already-existing `base_branch_cmd(root)` helper (bridge.py, used by
    `switch_to_branch`) with a third fallback - the repo's own currently checked-out branch - and made
    `diff_is_docs_only`, `branch_load`, and `branch_summary` (both its commit/diff/log probe and its
    numstat-weight probe) compute `$BASE` through it instead of splicing in the literal `master`.
    `git symbolic-ref refs/remotes/origin/HEAD` was checked and rejected as the primary mechanism: the
    remote configured in every project checkout under `agent-canvas` is named `mirror`, not `origin`
    (`git -C /projects/<project> remote -v` on vicus/kontrl/components/pie-js all show `mirror ->
    /srv/git/<project>.git`), and none of the three had a symbolic HEAD ref recorded for either remote name
    (`git symbolic-ref refs/remotes/origin/HEAD` and `refs/remotes/mirror/HEAD` both answer 'not a symbolic
    ref') - confirmed live, 2026-09-12. The `master`-then-`main`-then-checked-out-HEAD fallback chain
    `base_branch_cmd` already used for `switch_to_branch` needed only the third link added, not a new
    mechanism."
  - "verified live, both directions (2026-09-12), by calling the real, patched functions inside the running
    `oh-telegram` container (`docker exec oh-telegram python3 -c 'import bridge; ...'`), not a rebuilt
    copy: `bridge.branch_load('components/pie-js', 'future')` -> `11` (a real integer, against pie-js's
    real base `main` - previously this returned `None`, unconditionally, for every pie-js room).
    `bridge.diff_is_docs_only(['components/pie-js'], 'future')` -> `False` (finds real non-doc files
    against `main`). `bridge.branch_summary(['components/pie-js'], 'future')` -> a full accounting, `11
    комітів, 366 files changed, ...`, matching `branch_load`'s count."
  - "regression check on the working `master` case (2026-09-12): `bridge.branch_load('vicus', 'master')` ->
    `0` (resolves to `master` against itself). To rule out `master` accidentally resolving via the new
    HEAD-fallback rather than the intended first branch of the chain, cut a disposable one-commit branch
    off vicus's real `master` (`git checkout -b rig-canvas-24-verify master && git commit --allow-empty`),
    called `bridge.branch_load('vicus', 'rig-canvas-24-verify')` -> `1` (matches the one commit exactly),
    then deleted the disposable branch (`git branch -D rig-canvas-24-verify`) - nothing left behind."
  - "deployed live on LXC 109 (2026-09-12): `bridge.py.bak-rig-canvas-24` written beside the live file
    before the patch (idempotent patch script, `ast.parse` run before and after), `docker restart
    oh-telegram`, container back `Up`, listening on 8099, no traceback in logs - only the pre-existing,
    unrelated `TOPIC_NOT_MODIFIED`/`TOPIC_ID_INVALID` Telegram noise already present before the restart."
  - "left out of this patch's scope, filed separately: `diff_smells` (bridge.py) has the identical
    hardcoded-`master` bug in its two `git diff ... master..%s` probes but was not named by this task's
    acceptance - see rig-canvas-26-diff-smells-same-master-bug.md."
acceptance: "branch_load (and, by the same fix, branch_summary's and diff_is_docs_only's own inline
  rev-list/diff commands, which hardcode the same literal 'master') resolve the project's actual default
  branch (or try master, then main, then the repo's own HEAD) instead of assuming the literal name -
  verified by branch_load returning a real integer (not None) for a components/pie-js room's branch
  against its real base."
generated_by: measurement
---

# Three helpers assume every project's base branch is called `master`

`branch_load`, `branch_summary`, and `diff_is_docs_only` all build their own `git rev-list`/`git diff`
commands with the literal branch name `master` spliced in. That is true for `vicus` and `kontrl`, and not
true for `components/pie-js`, whose real default branch is `main` (confirmed live: `git branch --list
master main` inside `agent-canvas`'s `/workspace/components/pie-js` shows only `main` exists; the
checked-out HEAD there is a third branch again, `future`).

The failure mode is quiet rather than loud: the git command fails with an "unknown revision" error,
`branch_load`'s parsing finds no digit in that error text, and the function returns `None` - which every
caller already reads as "did not find out" rather than a wrong answer. So today this shows up as pie-js
rooms simply never getting a branch-load-dependent answer (a merge question, a docs-only diff check, a
commit count in `branch_summary`'s message) rather than a crash or a visibly wrong number. `rig-canvas-23`'s
new guard (`maybe_offer_merge`) already treats this `None` the same conservative way - "do nothing this
cycle, try again next poll" - so nothing there is unsafe, but it also means pie-js rooms will never get
either a merge card or the "nothing to merge yet" notice until this is fixed.

## What was checked before fixing

- Whether `git symbolic-ref refs/remotes/origin/HEAD` is available and reliable for every project this rig
  touches: no. The remote in every project checkout is named `mirror`, not `origin`, and none of the three
  projects checked had a symbolic HEAD ref recorded for either remote name inside `agent-canvas`. A
  `master`-then-`main`-then-checked-out-HEAD fallback chain is what the rig already uses elsewhere
  (`base_branch_cmd`, written for `switch_to_branch`) - extended here with the third link rather than
  replaced.
- All three call sites used the same literal `master` independently. They now share `base_branch_cmd`,
  so this cannot drift apart again the way three independent literals could.

## The fix

`base_branch_cmd(root)` (bridge.py) gained a third fallback - the repo's own currently checked-out branch,
for a project with neither `master` nor `main`. `diff_is_docs_only`, `branch_load`, and `branch_summary`
now prepend `base_branch_cmd(root)` to their shell probes and diff/rev-list against `"$BASE"` instead of
the literal `master`. Deployed live on LXC 109 and restarted; verified against both a `master`-based project
(`vicus`) and the `main`-based project named in this task (`components/pie-js`) - see evidence above.
