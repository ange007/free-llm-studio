---
id: free-llm-2026-11-08-the-gate-holds-new-code-to-the-size-rules
severity: critical
priority: P0
project: free-llm-studio
status: proposed
source: measurement
estimate_h: 6
files: devtools-stacks/app-host-scripts/sk_riglint.py, devtools-stacks/rig-core/rigcore/gate/validate.py, tests/test_size_rules_gate_2026_11_08.py
check: rig/slot-test <slot> tests/test_size_rules_gate_2026_11_08.py
evidence:
  - "Measured 2026-11-08 (brace-matching count): pie-js on future grew from 43 553 to 51 467 source lines in one day; functions over 100 lines 7 -> 14, over 200 lines 1 -> 5; ToolPanel 1662 lines, PieEditor ~184 members; vue-block-builder has files of 1398/1056/1042 lines, vue-edit-form-inputs 1029/959/825. No project configures a size or complexity rule; pie-js has no linter at all (the gate says 'no linter configured')."
  - "The rig already runs its own default linters for a project with none (`gate.validate.RIG_DEFAULT_TAGS`: eslint(rig), phpstan(rig)) and shows only the findings a branch adds (`_keep_new_default_findings`)."
  - "Owner 2026-11-08: code rules and sizes are part of the rooms' base prompt (devtools-stacks/openhands/skills/00-defaults.md, section 'Code size'); the gate is to hold them."
acceptance: "tests/test_size_rules_gate_2026_11_08.py: for a branch that adds a function over 80 lines, or grows a file past 500 lines (or grows an already longer file), in a TS, JS, Vue, PHP or Python project, the gate's validate step reports it as a size finding naming the file, the function and both numbers, and the fix round carries it; a finding the base already has is not charged to the branch; the same branch without the growth passes; the limits come from one setting (owner-editable, default 80/500) and no project or language is named in code beyond the file extension's counter; fails before the change and passes after it."
---

# The gate holds new code to the size rules

Rooms are told the size rules in their base prompt; the gate checks that a branch does not add an oversized function or grow an oversized
file, using the rig's own default linters and counting only what the branch adds.
