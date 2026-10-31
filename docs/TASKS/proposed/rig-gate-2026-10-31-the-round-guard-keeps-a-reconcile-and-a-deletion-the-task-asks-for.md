---
id: rig-gate-2026-10-31-the-round-guard-keeps-a-reconcile-and-a-deletion-the-task-asks-for
project: free-llm-studio
status: proposed
priority: P2
evidence:
  - "c630e563: round 1 resolved the EditFormInputs.vue conflict (event 00867), round 2 found the branch back at round-0 2ac8d8e (event 00904) -> red_gate_same park"
  - "gate/rounds.py worse_reasons counts every deleted base test; pie-js-remove-source-text-assertion-tests names its two specs for deletion and its branch head 65fc66a re-adds them"
acceptance: "(1) worse_reasons does not count a deleted test the task's files: names; (2) a reconcile round's merge commit is never reset by the round guard (compare against the base-merged best); tests for both"
---

# The round guard keeps a reconcile round and a deletion the task asks for
