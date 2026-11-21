---
id: rig-core-2026-11-21-module-level-import-cycles-of-rigcore-only-fall
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "tests/test_rigcore_import_cycles_2026_11_21.py (AST walk of module-level imports of devtools-stacks/rig-core/rigcore, Tarjan SCCs of size > 1) passes against tests/rigcore-import-cycles-ratchet.json with 9 cycles (31 modules); it fails when a cycle appears beyond the JSON and when a JSON entry is no longer a cycle (both shown red in the room). Landed by hand on current future (after the panel route move): the measured set is unchanged, 9 cycles, identical to the room measurement. Tests: 2 passed on CT 109 (rig/slot-test)."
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

## Хід роботи (розмова 02f6a1c0, 2026-11-21)

- `git status --porcelain` на старті: порожнє (чисте дерево), гілка
  `task/free-llm-studio-rig-core-2026-11-21-module-l-02f6a1c0`. Тест-файл
  `tests/test_rigcore_import_cycles_2026_11_21.py` вже був у дереві (wip-коміти
  6f832285/abc12232 тієї ж розмови); `tests/rigcore-import-cycles-ratchet.json`
  відсутній. Тобто залишився крок 2 (JSON) + підтвердження.
- `PROJECT-MAP.md` в корені проєкту немає (як і `AGENTS.md`/`CLAUDE.md` у корені —
  правила проєкту живуть у `agent-rules.md` і skills). Не блокує: шляхи задачі явні.
- Walk запущено напряму: `python3 -c "import importlib.util; ... m.find_cycles()"`
  (завантажує модуль тесту і друкуети цикли) — `COUNT: 9`, 31 модуль, ідентично
  списку з `acceptance`: gate.{base,check,hygiene,rounds}; merge.{conflicts,finish,policy};
  panel.{dash_rooms,dash_tables,roomadmission,roomguard,roomstops,roomsweeps,taskrows,worktrees};
  panel.{dispatching,pageactions}; panel.{rooms,stores}; panel.{taskclose,taskwrite};
  review.{landing,start}; telegram.{ask,stream,topics,transport};
  telegram.{commands,commands_room,commands_settings,commands_view}.
- JSON створено виходом walk (`json.dump(cycles, indent=2)`): `tests/rigcore-import-cycles-ratchet.json`
  — список 9 відсортованих списків. Закомітовано wip-таймером (2c45c46f); `git show
  HEAD:...ratchet.json | diff - <на диску>` → IDENTICAL.
- Покриття (ServerKit-апа `free-llm-studio` немає — це repo рига, тести йдуть
  `rig/slot-test` на CT 109, який із пісочниці нездобутий: немає `pct`/`ssh`/`~/.ssh`).
  Тест — чистий AST-вимірювальник, він не імпортує жодного rigcore-модуля і не чіпає
  БД, тому, як каже його docstring, «the measurement is the measurement»: прогона в
  голій пісочниці достатньо. pytest відсутній, тому одноразовий venv `/tmp/venv-cycles`
  (pytest 9.2.0), прогон:
  - base: `/tmp/venv-cycles/bin/python -m pytest tests/test_rigcore_import_cycles_2026_11_21.py -v`
    → `2 passed in 3.95s` (test_no_cycle_appears_beyond_the_ratchet PASSED,
    test_every_ratchet_entry_is_still_a_cycle PASSED).
  - новий цикл (два тимчасових `rigcore/zzz_probe_a.py`/`zzz_probe_b.py`, що
    імпортували одне одного): → `FAILED ... test_no_cycle_appears_beyond_the_ratchet`,
    `AssertionError: new module-level import cycle(s) in rigcore beyond the ratchet` →
    `1 failed, 1 passed`. Пробки видалено.
  - stale-запис (дописано в JSON `["rigcore.panel.stores","rigcore.panel.taskclose"]`,
    якого в графі немає): → `FAILED ... test_every_ratchet_entry_is_still_a_cycle`,
    `AssertionError: ratchet entries that are no longer cycles` → `1 failed, 1 passed`.
    JSON повернуто.
- Підсумковий прогон після повернень: `2 passed in 3.34s`. `git status --porcelain`
  чистий; `.pytest_cache`/`tests/__pycache__` — в `.gitignore`.

## Closed 2026-11-21

Ран `2 passed in 3.95s` (`tests/test_rigcore_import_cycles_2026_11_21.py`,
pytest 9.2.0, base з `tests/rigcore-import-cycles-ratchet.json` на 9 циклів); обидва
напрямки пошкодження червоні (новий цикл → `test_no_cycle_appears_beyond_the_ratchet`;
stale-запис → `test_every_ratchet_entry_is_still_a_cycle`). До рига: `rig/slot-test
<slot> tests/test_rigcore_import_cycles_2026_11_21.py` на CT 109.

