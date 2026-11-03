---
id: rig-bridge-2026-10-27-a-rooms-checkpoint-commits-are-kept-by-no-ref
status: done
outcome: "each checkpoint head and each head a round reset throws away is kept as refs/rig/checkpoint/<cid>/<n> (rigcore.common.checkpointref); burned_sections names the newest head the branch lacks; the refs are dropped when the merge archives the branch head. tests/test_checkpoint_heads_are_kept_by_a_ref_2026_10_27.py: 5 passed on CT 109. Not installed."
project: free-llm-studio
source: measurement
severity: major
estimate_h: 3
depends_on: []
evidence:
  - "CT 109, 2026-10-27: three goal records name `checkpoint_heads` that no branch or ref contains (`git for-each-ref --contains <sha>` empty): 3c978745 badebb1 (pie-js export-scale: the room's whole implementation, 8 files +223 lines; its tree was later wiped to an empty `.git` and its branch holds only a plan), 2c5428a0 beca221 (round 2, green 1211 unit + 50 e2e, reset to round 0 by the round guard), 6c0abb83 30a998a; a `git gc` would have deleted them"
  - "the rig's per-room best-head ref (under the rig ref namespace, keyed by the room's id) exists for those rooms but points at another head (3c978745: d740ef5, the plan-only commit), so `redispatch_base` and the burned-stage notes never see the work"
  - "the operator kept them under a dated operator ref namespace (2026-10-27, one ref per room's first eight id characters) and as bundles in a dated operator backup directory on CT 109"
acceptance: "tests/test_checkpoint_heads_are_kept_by_a_ref_2026_10_27.py shows that recording a checkpoint head (and a round reset by the round guard) leaves a per-room, numbered checkpoint ref in the rig ref namespace on that commit, that the burned-stage sections (`handover_note.burned_sections`) name the newest such head when it is not on the branch, and that the refs of a room go when its task is done; it fails before and passes after."
check: "tests/test_checkpoint_heads_are_kept_by_a_ref_2026_10_27.py"
files: devtools-stacks/rig-core/rigcore/records.py, devtools-stacks/rig-core/rigcore/gate/rounds.py, devtools-stacks/rig-core/rigcore/common/handover_note.py, tests/test_checkpoint_heads_are_kept_by_a_ref_2026_10_27.py
generated_by: agent
proposed_on: 2026-10-27
---

# A room's checkpoint commits are kept by no ref

A checkpoint the rig records, and a round the round guard resets, are commits only a goal record names: nothing stops `git gc` from deleting
them, and nothing tells the next room they exist. Keep each under a ref and name it in the burned-stage notes. Filed by hand: the panel's door
refused every write on 2026-10-27 because the canonical free-llm-studio tree on CT 109 was dirty.

The ref to create is named refs/rig/checkpoint/<cid>/<n>, with the room's id and a running number.

## Out of scope

The round guard's rules themselves (its new-test exception is done: docs/OPERATOR.md, 2026-10-27).
