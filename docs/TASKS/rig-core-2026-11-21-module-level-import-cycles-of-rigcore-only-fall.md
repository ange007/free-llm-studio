---
id: rig-core-2026-11-21-module-level-import-cycles-of-rigcore-only-fall
project: free-llm-studio
source: measurement
severity: moderate
evidence:
  - "devtools-stacks/rig-core/rigcore - 325 modules, 9 import cycles, 31 modules in them (ast measurement, origin/future, 2026-11-21)."
  - "tests/test_flow_builders_ratchet.py - the existing ratchet whose layout to follow."
acceptance: "tests/test_rigcore_import_cycles_2026_11_21.py (new) passes on the base with tests/rigcore-import-cycles-ratchet.json listing 9 cycles, fails when a cycle is added to rigcore or when an entry of the JSON is no longer a cycle."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 3
files: devtools-stacks/rig-core/rigcore
new_files: tests/test_rigcore_import_cycles_2026_11_21.py, tests/rigcore-import-cycles-ratchet.json
---

# A ratchet test counts the module-level import cycles of rigcore and lets them only fall

## Why

rigcore has 9 groups of modules that import each other at module level (measured 2026-11-21: ast import graph over 325 modules of devtools-stacks/rig-core/rigcore, strongly connected components of size > 1; 31 modules in cycles). A cycle works only because of the import order and breaks on an unrelated import; no test notices a new one.

## What changes

1. Create tests/test_rigcore_import_cycles_2026_11_21.py: walk every .py under devtools-stacks/rig-core/rigcore, build the graph of imports that run at import time (statements directly in the module body, including those inside a top-level `if` / `try`; NOT inside a function or class), resolve `import a.b`, `from a import b`, `from . import b` to rigcore modules, find the strongly connected components with more than one module (Tarjan), and sort each as a list of dotted names.
2. Create tests/rigcore-import-cycles-ratchet.json: a list of the 9 cycles as sorted member lists, exactly as the walk finds them on the base (the room runs the walk once and writes its output; the 9 groups are: panel.{dash_rooms,dash_tables,roomadmission,roomguard,roomstops,roomsweeps,taskrows,worktrees}; gate.{base,check,hygiene,rounds}; telegram.{ask,stream,topics,transport}; telegram.{commands,commands_room,commands_settings,commands_view}; merge.{conflicts,finish,policy}; review.{landing,start}; panel.{rooms,stores}; panel.{taskclose,taskwrite}; panel.{dispatching,pageactions}).
3. The test fails when the walk finds a cycle that is not in the JSON (a new cycle) AND when the JSON names a cycle the walk no longer finds (the allow-list never outlives its reason), so a fixing task must delete its entry. Follow the layout of tests/test_flow_builders_ratchet.py (module docstring that says what is counted and why; `# slot-test: reads every source file`).

## How to verify

Run the new test.

## Out of scope

Fixing any cycle (one task each follows); function-level imports.

