---
id: rig-canvas-26-diff-smells-same-master-bug
project: free-llm
source: measurement
severity: minor
depends_on: []
evidence:
  - "`diff_smells(projects, branch)` (bridge.py, right after `code_hunks`) builds two of its own shell
    probes with the literal branch name `master` spliced in: `git -C %s diff -U0 master..%s 2>/dev/null |
    head -4000` and `git -C %s diff --numstat master..%s 2>/dev/null | awk '$2 > 100 {print $3}' | head -4`
    - confirmed live on LXC 109, 2026-09-12, same file, same bug rig-canvas-24 fixed in `branch_load`,
    `branch_summary`, and `diff_is_docs_only`."
  - "same silent failure mode as rig-canvas-24: against a `components/pie-js` branch (real default branch
    `main`, not `master`), `git diff -U0 master..<branch>` fails with an 'unknown revision' error rather
    than a diff, `code_hunks()` finds nothing to keep, and the function returns an empty list - reading as
    'this branch has no smells to flag' rather than 'this branch's diff could not be read at all'. Unlike
    `branch_load`'s digit-parsing, there is no visible `None`/'unknown' signal here at all: an empty list
    and a genuinely clean branch look identical to every caller."
  - "found while fixing rig-canvas-24 (docs/TASKS/done/rig-canvas-24-branch-helpers-assume-master.md) -
    `diff_smells` was not named by that task's acceptance criterion, so left unfixed there on that task's
    own stated boundary (a neighbouring problem noticed along the way is not to be attached)."
  - "reproduced live before touching anything (2026-09-12, inside `agent-canvas` on LXC 109):
    `git -C /projects/components/pie-js diff -U0 master..future` -> `fatal: ambiguous argument
    'master..future': unknown revision or path not in the working tree`, while `main..future` ->
    4000 lines, of which `code_hunks()` keeps 294 and `DIFF_SMELLS` matches one: `додано відладку або
    TODO (2)`. So the branch was never clean - the diff was never read."
  - "the same reproduction through the live bridge, before the patch: `bridge.diff_smells(['vicus'],
    'leftover/vicus-2026-08-24')` -> six findings (a `master`-based project, working), and
    `bridge.diff_smells(['components/pie-js'], 'future')` -> `[]`."
  - "fix: both of `diff_smells`'s probes now prepend `base_branch_cmd(root)` and diff against `\"$BASE\"`,
    exactly as rig-canvas-24 did for `diff_is_docs_only`, `branch_load` and `branch_summary` - the shared
    helper, not a fourth literal. `git symbolic-ref refs/remotes/origin/HEAD` was not reintroduced: the
    remote in these checkouts is named `mirror` and none of vicus/kontrl/components/pie-js has a symbolic
    HEAD ref, which is what rig-canvas-24 measured and rejected it for."
  - "verified live on the restarted container, both directions (2026-09-12), by calling the real patched
    function - `docker exec oh-telegram python3 -c 'import bridge; ...'`, not a rebuilt copy:
    `bridge.diff_smells(['components/pie-js'], 'future')` -> `['components/pie-js - додано відладку або
    TODO (2)', 'components/pie-js - велике вилучення: docs/TASKS/pie-js-02-refactor-to-modern-library.md']`
    - real findings from both probes, where the same call returned `[]` an hour earlier. Regression on the
    `master` case: `bridge.diff_smells(['vicus'], 'leftover/vicus-2026-08-24')` -> the same six findings as
    before the patch, string for string."
  - "deployed live on LXC 109 (2026-09-12): idempotent patch script (`ast.parse` before install, `os.replace`
    after `fsync`), `bridge.py.bak-rig-canvas-26` written beside the live file, `docker restart oh-telegram`,
    container back `Up` and `вебхук: слухаю порт 8099`, no traceback - only the pre-existing
    `TOPIC_NOT_MODIFIED`/`TOPIC_ID_INVALID` Telegram noise and the `datetime.utcnow()` DeprecationWarnings
    that were there before the restart."
  - "noted, not fixed, on this task's own boundary: `REVIEWER_BRIEF` (bridge.py, the text handed to a
    reviewing model) also spells `master` - `git diff master..%(branch)s`, `git log master..%(branch)s` and
    a check that the branch is not `master`. That is prompt prose rather than a shell probe, and a model
    running git itself can see what the base really is, so it degrades differently from this bug."
acceptance: "diff_smells resolves the project's actual default branch (reuse `base_branch_cmd(root)`, the
  shared helper rig-canvas-24 introduced for exactly this, rather than a fourth independent literal) instead
  of assuming the literal name `master` - verified by diff_smells returning real findings (not silently
  empty) for a components/pie-js branch whose diff is known, by inspection, to contain at least one of the
  patterns in DIFF_SMELLS."
generated_by: measurement
---

# `diff_smells` has the same hardcoded-`master` bug rig-canvas-24 just fixed elsewhere

`rig-canvas-24` fixed `branch_load`, `branch_summary`, and `diff_is_docs_only`, all of which built their own
`git rev-list`/`git diff` commands with the literal branch name `master`, by introducing a shared
`base_branch_cmd(root)` helper that resolves a project's real default branch (`master`, else `main`, else
whatever is actually checked out) and having each function compute `$BASE` through it.

`diff_smells` (bridge.py, used to warn a person about risky patterns in a branch before merge - removed
guards, silent catches, and the like) has the identical bug in its own two inline probes and was not touched
by that fix, because it was not named in that task's acceptance criterion. For any project whose default
branch is not literally `master` (`components/pie-js`, confirmed real example), `diff_smells` silently
returns no findings at all for every branch - not because the branch is clean, but because the diff command
itself failed and `code_hunks()` had nothing to parse. This is quieter than the bug rig-canvas-24 fixed: that
one at least produced a distinguishable `None`; here a genuine "no smells" and a broken diff read exactly
the same to whoever is deciding whether to merge.

## The fix

Reuse `base_branch_cmd(root)` (bridge.py, next to `branch_name`) in `diff_smells`'s two probes, the same way
rig-canvas-24 already applied it to the other three call sites, rather than writing a fourth independent
`master`-then-`main` literal. Done: both probes prepend the helper and diff against `"$BASE"`, and the
function's docstring now says why, so the next person does not put the literal back.

## Proof, on the real restarted container

|                                        | before the patch | after |
| -------------------------------------- | ---------------- | ----- |
| `diff_smells(['vicus'], 'leftover/vicus-2026-08-24')` | six findings | the same six, string for string |
| `diff_smells(['components/pie-js'], 'future')`        | `[]`         | two findings, from both probes |

The pie-js findings after the patch are `додано відладку або TODO (2)` (the pattern probe) and `велике
вилучення: docs/TASKS/pie-js-02-refactor-to-modern-library.md` (the numstat probe), which matches what the
hand-run `git diff -U0 main..future` carries. Both were measured through `docker exec oh-telegram python3
-c 'import bridge; ...'` against the live file, not a copy.
