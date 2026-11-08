---
id: free-llm-2026-11-08-an-approval-survives-a-branch-that-only-moved-by-the-base
project: free-llm-studio
status: proposed
priority: P3
severity: moderate
source: measurement
estimate_h: 4
files: devtools-stacks/rig-core/rigcore/common/reviewstrength.py, devtools-stacks/rig-core/rigcore/merge/policy.py, tests/test_an_approval_survives_a_base_move_2026_11_08.py
check: rig/slot-test <slot> tests/test_an_approval_survives_a_base_move_2026_11_08.py
evidence:
  - "2026-11-06..08: approvals voided because the branch moved after the verdict: 00a45114, d58ced8c (51 calls), and 'approval not valid on this head' in 1c331ac1, 520cad23, b06a7cd8 (420 calls)."
acceptance: "tests/test_an_approval_survives_a_base_move_2026_11_08.py: an approval given on head A stays valid on head B when B's diff against the base equals A's (a rebase or a base merge that changed none of the branch's own files), and is voided when the branch's own diff changed; fails before the change and passes after it."
---

# An approval survives a branch that only moved with its base

A review's approval is dropped when the branch head moves, even when only the base moved under it. Compare the branch's own diff.
