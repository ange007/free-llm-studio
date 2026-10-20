---
id: rig-bridge-2026-09-27-a-conflict-proposal-still-truncates-dirty-status-at-five-lines
project: free-llm
source: measurement
severity: minor
depends_on: []
evidence:
  - "devtools-stacks/oh-telegram/bridge.py, apply_conflict_patch(): the dirty-tree read is
    `git status --porcelain 2>/dev/null | head -5 | tr \"\\n\" \"|\"` - the same shape
    rig-apphost-2026-09-27 found and fixed in git_finish_branch()'s own dirty-tree check (that one
    used to be a plain `... | head -5`, no CR-only tolerance either)."
  - "not fixed by that task: its own scope was the check named in the task text ('the dirty-tree
    check near the text has незакомічені зміни'), which is git_finish_branch()'s - a different
    function, apply_conflict_patch(), carries the identical shape and was left alone on purpose so
    one task proved one fix rather than two changes going in under one measurement."
acceptance: "apply_conflict_patch()'s dirty-tree read sees the full `git status --porcelain` output
  (not head -5), and treats CR-only dirt (git diff --ignore-cr-at-eol and git diff --cached
  --ignore-cr-at-eol both empty, no non-allow-listed untracked file) as clean the same way
  git_finish_branch() now does - ideally by calling the same crlf_only_dirt() rig-apphost-2026-09-27
  already installed, rather than a second copy of the logic. A real conflict-blocking edit still
  refuses exactly as today."
generated_by: measurement
proposed_on: 2026-09-27
---

# A conflict proposal's dirty-tree check still truncates at five lines

## Why it happened

Measured while fixing rig-apphost-2026-09-27 (a project's main checkout drifts to CRLF outside git):
`git_finish_branch()`'s own dirty-tree check had the identical `head -5` truncation and the identical
lack of CR-only tolerance that task fixed. `apply_conflict_patch()` - the function that lands a
conflict resolver's proposed patch - reads the tree's dirt the same way, in the same file, and was not
touched, because the task that found this named one check by its own text and taking two functions at
once is exactly the "mixed work" this project's own task discipline rules out.

## Boundaries

- Reuse `crlf_only_dirt()` (already in `devtools-stacks/oh-telegram/bridge.py`) rather than writing a
  second version of the same logic; if this function's own status line's shape does not fit that
  helper's input directly (it currently builds a `|`-joined single line via `tr "\n" "|"`, not one
  line per entry), change the read to match `git_finish_branch()`'s shape rather than adapting the
  helper to two different callers.
- A real conflict-blocking edit must still refuse - prove it the same way rig-apphost-2026-09-27 did:
  a scratch clone, not a real project.

## Closed 2026-10-11

Fixed by 8a0d3c33 (archive: «fix: apply_conflict_patch() no longer refuses a conflict-patch apply…») and 6265a360 (archive: «fix: a merge no longer refuses a project tree CRLF alone made dirty»): devtools-stacks/rig-core/rigcore/merge/conflicts.py reads the full `git status --porcelain` (line 471, no head -5) and treats CR-only dirt as clean through the same crlf_only_dirt() the finish path uses (line 518); tests/test_crlf_only_dirt.py.
