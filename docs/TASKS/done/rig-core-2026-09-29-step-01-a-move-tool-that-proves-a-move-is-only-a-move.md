---
id: rig-core-2026-09-29-step-01-a-move-tool-that-proves-a-move-is-only-a-move
project: free-llm
source: measurement
severity: important
depends_on:
- rig-core-2026-09-29-step-00-a-package-the-bridge-and-the-host-can-both-import
evidence:
- Tests assign 95 distinct attributes on loaded modules, about 70 of them bridge functions (canvas 15, conversation_status
  14, sk_call 13, merge_allowed 11, merge_tree_clean 11, deliver_review 11, branch_load 11, oh_post 10, lane_available
  10) - a hand move that leaves a caller bound to a stale name passes review and fails only in production.
- 'Local names collide with the natural module names: `state` 47 times, `findings` 25, `outcome` 10, `room` 8 in
  bridge.py; review-server defines top-level `canvas` and `git`.'
- Only one global is rebound with `global` (_BUDGET_LAST, lanes); gate_caller() routes notices by caller function
  names, so a rename in a move changes behaviour.
acceptance: 'rig/rigcore-move and rig/rigcore-move-check exist and are proven on a scratch branch that moves the
  common cluster (36 functions) out of bridge.py and back: the check passes on the moved tree, fails when one moved
  function has a changed token, fails on an introduced rename and on a local-name collision, and tier 1 of `rig/run-tests`
  is green on the moved scratch tree with the same test count.'
generated_by: measurement
proposed_on: 2026-09-29
---

# Step 01: A move tool that proves a move is only a move

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

Repo-only tooling (design section 4.1). Nothing is installed.

- `rig/rigcore-move --names a,b --to rigcore/<module>.py [--constants X,Y]`:
  - cuts the defs and their leading comment blocks;
  - rewrites bare cross-module references to `_<module>.<name>` (from `devtools-stacks/rig-core/moves.json`),
    and names still in bridge.py to `_legacy.<name>`;
  - requalifies `_legacy.<name>` everywhere in rigcore for the names this run moves;
  - adds the imports, `__all__` and the bridge.py re-export line, and updates `moves.json`.

  It works on the token stream, so comments and layout survive. It refuses on: a local-name collision; a
  `global` whose other writers are not moving; a default argument or decorator that reads a global
  changing owner; any rename.
- `rig/rigcore-move-check <base-ref>`: every def and constant of the base bridge.py (and of review-server,
  for the panel track) must exist exactly once in the new tree, AST-equal after normalising
  `_mod.name` -> `name`. The only additions allowed are imports, `__all__`, re-exports and the `_legacy`
  binding.
- `tests/test_rigcore_move_tool.py` covers the refusals, on fixtures.

## Closed 2026-09-29

`rig/rigcore-move` + `rig/rigcore-move-check` (`devtools-stacks/rig-core/_movelib.py`), commit
`df30340` (archive: «refactor: rig-core step 01 - a move tool that proves a move is only a…»). `tests/test_rigcore_move_tool.py`: 13 fixture-based tests - round trip, changed-token/
rename/smuggled-code check failures, all four refusals plus their positive cases, and a regression
test for a real bug the rehearsal below found.

Proven on a real rehearsal (never a synthetic scratch branch - `git clone --local` of this
worktree turned out to share its git-dir via the worktree pointer file, so plain-directory
`cp`/`git checkout --` round trips against the real repo took its place): moved bridge.py's actual
common cluster (35 functions + 147 constants, per step 02's own commit) out to
`rigcore/common/*.py` and proved it, all live in this session:
- `rig/rigcore-move-check <parent-sha>` passed;
- a deliberately changed token in a moved function made it fail (`'cur_backend': changed by the
  move ... - a move changes no behaviour`);
- an introduced rename made it fail (`'cur_backend': defined in bridge.py at <ref> but not found
  anywhere in the current tree`);
- `rig/run-tests` tier 1 on Windows, with the move applied: 1208 passed/6 failed/10 skipped. The 6
  failures are pre-existing and unrelated (two files, neither touching bridge.py or rigcore) -
  confirmed identical with this step's and step 02's new files moved aside entirely (1206 passed);
  the remaining +2 are this step's own new fixture test (the Cyrillic regression) and step 02's
  canary, both accounted for by name, not just by count;
- reverted (`git checkout --`, the new files removed) between each rehearsal, per the acceptance's
  "and back".

The rehearsal is what found the two real bugs the commit body describes (a UTF-8 byte-offset bug
that corrupted a Cyrillic-adjacent line, and an import-form the layer test's own AST check could
not tell apart from a banned one) - both fixed in the tool before this file closes, not worked
around in the move itself.

One incident during the rehearsal, unrelated to the tool's own correctness but worth recording:
a `git clone --local --no-checkout .` run from inside this worktree did not produce an independent
repository - its `.git` was a plain pointer file to this worktree's own
`.git/worktrees/agent-a7814541e91f91c05`, so a `git sparse-checkout set` run "inside" the clone
narrowed *this* worktree's real working tree to five paths, silently. Caught because `rig/run-tests`
failed collection on a missing `devtools-stacks/host-scripts/review-server`; fixed with
`git sparse-checkout disable` (restores the working tree from the existing, unaffected index - nothing
was lost). Recorded here rather than filed as a separate task: the fix is "don't `git clone --local`
a linked worktree, `cp` a plain directory copy instead if a real rehearsal needs one" and that is
now this task's own note for whoever moves the next cluster.
