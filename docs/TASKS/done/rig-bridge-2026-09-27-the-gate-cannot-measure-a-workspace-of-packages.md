---
id: rig-bridge-2026-09-27-the-gate-cannot-measure-a-workspace-of-packages
project: free-llm
source: measurement
severity: important
evidence:
  - "Room 3fb8ede1 (libs/@foundation, foundation-dx-12): the goal record says test_unmeasured =
    \"libs/@foundation: sk-run відмовив: '@foundation' declares no toolchain and has neither package.json
    nor composer.json\". So its gate can never turn green, and no room on libs/@foundation can merge except
    as docs-only or 'merge anyway'."
  - "libs/@foundation is a directory of packages (app-kernel and others), each with its own toolchain.
    The fallback from 49ce001 (archive: «fix: a library project with no test script can now turn the merge…») (build, else syntax, for a library with no test script) needs a package.json
    at the project root, so it does not apply here."
acceptance: "for a room on libs/@foundation, the gate runs the suites of the packages the branch's diff
  touches (a diff under app-kernel/ runs app-kernel's own suite) and records green/red with test_scope
  naming the packages; a diff touching only docs stays docs-only; proven on 3fb8ede1's next head."
generated_by: measurement
proposed_on: 2026-09-27
---

# The gate cannot measure a workspace of packages

`gate_run` measures a project as one unit. `libs/@foundation` is a set of packages. The gate should map
the changed files to their nearest package root (the closest ancestor with package.json or
composer.json) and run each such package's suite through sk-run, with the same `component_gate_run`
fallback for a package that has no test script.

## Progress (2026-09-27, session 2) - not moved to done/, see what remains below

Live: bridge.py ae626271 -> 5582a7ba, parity-checked against origin/main before every write,
`docker restart oh-telegram` after each change with a clean log (no traceback; two unrelated pre-existing
`editMessageText`/"message is not modified" lines, not from this change).

**What changed (`devtools-stacks/oh-telegram/bridge.py`):** `component_gate_run()` now detects a
workspace project (`package_roots()` finds 2+ immediate subdirectories with their own `package.json` -
an ordinary component has none) and, only then: reads the branch's changed files
(`changed_file_paths()`, already existed), maps each to its nearest package root
(`nearest_package_root()`), and, if none are touched, returns green with `test_scope="тільки
документація"` and no sk-run call at all. If some are touched, it still runs the one combined `npm
test` sk-run can address (sk-run's own app-naming is one path segment under `components/`/`libs/`; it
cannot name a package nested inside a workspace directly) but reads the verdict only from the touched
packages' own `== <pkg>` section of that output (`split_workspace_sections()`,
`verdict_for_touched_packages()`) - the workspace root script this was measured against
(`libs/@foundation/package.json`'s own `test` script) already prints exactly one such marker per
package, in a shell loop that stops at the first failure (`|| exit 1`), which the verdict function
accounts for: a touched package with no section at all (the loop stopped on an *earlier, untouched*
package first) reads "not measured", not "green".

**Proven live on 3fb8ede1** (full cid `3fb8ede1-d18e-4514-ab88-5d3ff7a20b6d`), from inside the
`oh-telegram` container, using the bridge's own functions:
- Before this change: `gate_run` returned `(None, "libs/@foundation: sk-run відмовив: '@foundation'
  declares no toolchain and has neither package.json nor composer.json")` - the exact failure this task
  was filed from, and permanent (the room's own worktree, measured separately, has no `package.json` at
  `@foundation`'s own root at all - a pre-existing, different problem this task does not fix).
- After: `component_gate_run('libs/@foundation', '3fb8ede1', branch=<the room's branch>)` returns
  `(True, "дифф не чіпає жодного пакета робочої області - прогін тут незастосовний", "", "тільки
  документація")` - the room's current diff (`docs/NEW_PROJECT.md`, `docs/TASKS/...`,
  `tools/php-grounding.cjs`, and a new `template-project/` - a **composer**, not npm, addition, so not
  one of this workspace's own npm packages) touches none of `@foundation`'s five existing npm packages
  (`app-kernel`, `app-widgets`, `base-state`, `theme-core`, `types`).
- End to end: cleared the stale `test_unmeasured*` cache fields on the room's own goal record (the
  original failure was under an hour old and `gate_run` would otherwise have replayed it unmeasured
  without re-running anything) and called `gate_run(cid)` itself - it returned the same green, **and
  persisted `test_green=True`, `test_scope="тільки документація"`, `test_line` matching** onto the
  record via `save_goal()`, exactly as `gate_run` does for any other room.
- Not merged; no other decision made on this room.

**Proven at the logic level, not live** (no room currently holds a diff under an actual `@foundation`
package to click through): `nearest_package_root()` on a synthetic `app-kernel/src/foo.ts` change maps to
`app-kernel` correctly; `verdict_for_touched_packages()` against a synthetic combined-run output returns
green naming `app-kernel` when its own section shows all-passed, red naming `app-kernel` with the failing
lines excerpted when its section is the run's last (the one the loop's own `|| exit 1` stopped on), and
`None` ("not measured") when an *earlier, untouched* package's own section is the last one present -
never a false green for a package whose own suite never got to run.

**Left open, plainly:** a room whose worktree is itself missing `@foundation`'s root `package.json` (as
3fb8ede1's is) cannot get past sk-run's own toolchain check for *any* touched package, whatever this
gate computes - a different, narrower bug than the one this task names. And a package added by a branch
in a *different* toolchain than the workspace's own (3fb8ede1's `template-project`, composer under an
npm workspace) is deliberately left ungated by this mechanism rather than half-handled - it needs its
own gate, the way kontrl/vicus (php, not a components/libs workspace) already have one, not a forced fit
into an npm-workspace-shaped one. Left in `proposed/`, not `done/`, until a room with a real touched
package proves the red/green path live rather than at the logic level, and until those two edges are
either fixed or filed as their own tasks.

## Closed 2026-10-11

Fixed by 7599c747 (archive: «fix: the gate can now measure one package of a workspace instead of…»): rigcore/gate/tests.py verdict_for_touched_packages reads the section of each package the diff touches and records test_scope naming them; a docs-only diff stays docs-only; tests/test_merge_gate.py. The remaining gap, a project script that stops at the first red package, is the separate open foundation- task.
