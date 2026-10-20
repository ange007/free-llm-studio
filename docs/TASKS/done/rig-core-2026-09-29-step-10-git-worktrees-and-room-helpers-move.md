---
id: rig-core-2026-09-29-step-10-git-worktrees-and-room-helpers-move
project: free-llm
source: measurement
severity: moderate
depends_on:
- rig-core-2026-09-29-step-09-notices-go-through-one-sink-and-telegram-becomes-a-transport
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 3.1): git 50 functions 1,041 lines (fan-in 10, 136 in-edges), room 21 functions 256 lines; together they
  retire the `_legacy` references left by gate and merge on branch_head, base_branch_cmd, task_home, release_claims,
  inject, deliver_review.'
- The maintainability audit (rig-bridge-2026-09-29-two-git-wrapper-families-duplicate-git-safety-logic) wants the
  git-safety rules shared with review-server's git_in/git_ok family.
acceptance: Worktree, branch, claim and commit functions live in rigcore/git.py and conversation-level acts in rigcore/room.py,
  room registers the conversation_gone hook, and the `_legacy` ratchet is lowered to the measured count; `rig/rigcore-move-check`
  passes against the parent commit, `rig/run-tests` tiers 1-3 are green on Linux with the parent's test count plus
  this step's new tests (layer test and `_legacy` ratchet included), `devtools-stacks/rig-core/install` reports
  every module and bridge.py md5-equal to origin/main on 109, and after the install `rig/panel-smoke` passes, `automerge_conditions()`
  for three recently reviewed rooms prints the same before and after, the next goal-watch run exits 0 and one real
  room reaches its card with no Traceback in `docker logs oh-telegram`.
generated_by: measurement
proposed_on: 2026-09-29
---

# Step 10: Git worktrees and room helpers move

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

Only a move. The pure predicates that review-server could share (dirty-tree rules, untracked salvage)
are marked with a `# shared-candidate` comment for step 31. They are not changed.

## Closed 2026-09-30

Moved git (50 fn, 1,041 lines) and room (21 fn + `_GONE_TOLD`, 256+ lines) via `rig/rigcore-move` into
`rigcore/git.py` (already holding step 1's own `safe_prune_command`) and the new `rigcore/room.py`.
bridge.py: 15,690 -> 14,387 lines. `room` now registers itself as `common.hooks`'s own
`on_conversation_gone` handler at import time; bridge.py's own registration line (from step 07) is
deleted - a second registration would be redundant, not wrong, but the point of the move is that room
owns this outright now.

One hand correction inside the same commit, found by `rig/rigcore-move`'s own "left bare" report:
`drop_empty_branch` (moved verbatim) called `_rigcore_git.safe_prune_command(repo)` - a bridge.py-side
alias for item 1's own fix, from before `rigcore.git` existed as a real move target - correctly left
unresolved by the tool rather than silently kept as a dangling name, and requalified by hand to the
bare `safe_prune_command(repo)` call, since `drop_empty_branch` now lives in the very module that
function already lives in. Two `STATE["bindings"]` direct reads this step's move exposed (`room.py`'s
own `conversation_gone`, moved verbatim from a context where this was legal) were fixed through
`rigcore.records.bindings_matching(cid)` - the same accessor step 09 added, reused rather than
duplicated.

Tests: `tests/test_rigcore_git_room_canary.py` (3 new) - the standard forwarding-shim canary for one
name from each new module (`branch_head`, `last_agent_text`), plus proof `rigcore.room` really does
register `conversation_gone` at import and that bridge.py's own registration line is gone.
`tests/test_rigcore_layers.py`'s full suite green: imports point downward, no name defined twice, no
HOST_SAFE module references bridge.py's globals, `STATE["bindings"]` reached only through records,
the `_legacy` ratchet lowered 140 -> 111.

Proof: `rig/rigcore-move-check origin/main` reports `drop_empty_branch` and `conversation_gone` as
"changed by the move" (the `_rigcore_git`/`STATE["bindings"]` hand corrections above, the same
documented, unavoidable false-positive class steps 04/06/07/08/09 already established) - nothing
else. Targeted local suite green (the same pre-existing, unrelated failures already documented in
this session's earlier items, none new). Full suite and Linux (109) proof land with this session's
final, combined pass (operator-approved batching, narrowed test policy for speed).
