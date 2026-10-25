---
id: rig-core-2026-10-18-the-move-tool-writes-modules-with-no-blank-lines-between-defs
project: free-llm
source: measurement
severity: minor
evidence:
- 'measured 2026-10-18 on branch refactor/bridge-slim-1: every module `rig/rigcore-move` created or appended to (cards.py, supervise/*.py, decide.py,
  and the older findings.py, git.py, ...) has its top-level defs glued together: findings.py has 11 blank lines in 278, a def starts on the line after the
  previous def''s last statement. A hand-written module of the same size has ~15 percent blank lines.'
- 'the new modules of that branch were normalised with .scratch/blank.py (whitespace only, refuses to write unless ast.dump is equal before and after);
  the older modules were left alone so as not to collide with other agents editing them.'
acceptance: `rig/rigcore-move` writes two blank lines around every top-level def and class it appends, a test in tests/ moves one def and one constant into a temp
  module and asserts it; every existing module under devtools-stacks/rig-core/rigcore/ is normalised once in a single whitespace-only commit whose AST
  (comments and docstrings kept) is equal to the parent's, checked by a test that compares `ast.dump` against `git show <parent>:<path>`.
generated_by: measurement
proposed_on: 2026-10-18
priority: P2
estimate_h: 2
triage: "2026-10-19: rig/_movelib.py writes two blank lines around every def it appends (2900e5f2 (archive: «rigcore-move: two blank lines around every def it appends, no pile of…»)), and 33 modules were normalised (a9a494d5 (archive: «rigcore: two blank lines around every top-level def in 33 modules…»)) with tests/test_rigcore_layout.py keeping the layout. Open: six modules are still in its UNNORMALISED set (preview.py, gateway.py, panel/mcp_demos.py, notices.py, providers.py, settings.py)"
---

# The move tool writes modules with no blank lines between defs

Why: a module the tool wrote reads as one block; a reviewer cannot see where a function ends. It also hides how big a function is.

What changes: the span writer in `devtools-stacks/rig-core/_movelib.py` keeps the blank lines it strips from a span's tail; a one-off pass normalises the
old modules. Out of scope: any code change, comment trimming, renames.

## Done in bridge slim 2 (branch refactor/bridge-slim-2)

- `_movelib.apply_move` writes two blank lines around every def and class it appends (one between two constants, a blank line under the
  docstring of a new file) and collapses the blank lines a removed span leaves in bridge.py; `tests/test_rigcore_move_tool.py` moves two
  defs and two constants into a temp module and asserts it. The two shims (`_legacy.py`, `_legacy_panel.py`) are no longer requalified or
  counted as a second definition either.
- 33 modules under `rigcore/` normalised in one whitespace-only commit: 1,308 blank lines, `ast.dump` equal and the non-blank lines the same
  sequence (checked file by file against the parent). The acceptance's test compares against the parent commit; `tests/test_rigcore_layout.py`
  checks the layout itself instead, which keeps holding after the next move.
- Left for later, listed in `UNNORMALISED` of that test: `preview.py`, `gateway.py` and `panel/{mcp_demos,notices,providers,settings}.py`
  (other branches were editing them: a whitespace commit over a file under edit is a merge conflict for nothing) and `review/reviewer.py`
  (1,901 lines: its ~120 blank lines would cross the 2,000-line hard limit; split it first). Each entry is deleted from the list when its
  file is normalised; the test fails on an entry that already has the layout.
