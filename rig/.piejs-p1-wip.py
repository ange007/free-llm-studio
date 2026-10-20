# -*- coding: utf-8 -*-
"""Record what phase 1 of pie-js actually is right now, and commit it as work in progress.

The run wrote 2629 lines of TypeScript and then hit its iteration limit without putting a single line into
the task file - which is the same failure three earlier rooms had, so the record is written here instead,
from measurements rather than from the report.
"""
import io
import subprocess

PROJECT = "/opt/data/cloud/mega/Domains/components/pie-js"
TASK = PROJECT + "/docs/TASKS/pie-js-02-refactor-to-modern-library.md"

NOTE = """
## Phase 1, work in progress as of 2026-09-07 (measured by the operator)

The dispatched run produced a real core and stopped on `MaxIterationsReached` after 679 steps, with nothing
written here. What exists in the tree:

```
packages/core/src: document.ts, editor.ts, export.ts, history.ts, loader.ts, registry.ts, tools.ts,
                   types.ts, commands/{base,crop,rotate,flip,resize,finetune,filter}.ts,
                   utils/{exif,geometry,uid}.ts, __tests__/{document.test.ts,helpers.ts}
2629 lines of TypeScript across packages (was ~80 after phase 0)
```

Measured, not reported:

```
sk-run install pie-js     ->  added 242 packages in 6s   ---EXIT:0---
sk-run npm pie-js build   ->  dist/pie-element.cjs 1.70 kB, built in 71ms   ---EXIT:0---
sk-run npm pie-js test    ->  1 file failed / 3 passed, 14 tests failed     ---EXIT:1---
```

**Fixed here, because it was one line and it hid everything else:** `document.test.ts` imported
`FabricImage` with `import type` and then called `new FabricImage(canvas)`. A type import erases at compile
time, so eleven of the fourteen failures were the same `ReferenceError: FabricImage is not defined`. After
making it a value import:

```
sk-run npm pie-js test    ->  1 file failed / 3 passed, 5 tests failed      ---EXIT:1---
```

The five that remain are disagreements between the tests and the implementation, not environment problems,
and each one is a real question about the core's own API:

* `should be created empty` - `AssertionError: expected 100 to be 1`;
* `should restore source metadata from JSON when no source image loaded` and
  `loadFromJSON defaults orientation to 1` - `TypeError: Cannot read properties of null (reading 'set')`;
* `addObject adds and renders` and `removeObject removes the object` - `TypeError:
  doc.canvas.createObject is not a function`.

Two things the run added that need a decision rather than acceptance:

* `canvas@^3.2.3` (node-canvas, a native module) as a dev dependency, for headless tests. It installs here,
  but it is a compiler dependency on every machine that runs the suite;
* `.npmrc` with `legacy-peer-deps=true`, which silences peer conflicts for the **whole** workspace. That is
  a workaround for one conflict applied to everything, and the conflict it hides was never named.

`PLAN-phase1.md` in the tree carries the run's own checklist: 1 of 12 items ticked, the rest open - including
coverage and the golden images, which are the acceptance.

Phase 1 stays open. The next dispatch starts from this commit, and its first job is those five tests.
"""

text = io.open(TASK, encoding="utf-8").read()
if "Phase 1, work in progress as of 2026-09-07" not in text:
    io.open(TASK, "a", encoding="utf-8").write(NOTE)
    print("  task file updated")

MESSAGE = """Phase 1 in progress: the headless core, from the dispatched run

2629 lines of TypeScript where phase 0 left placeholders: a document model, a command log, a tool registry,
an export pipeline, an image loader with EXIF handling, and seven commands (crop, rotate, flip, resize,
finetune, filter, base). Committed as work in progress, mid-phase, so the next run starts from a clean tree.

It does not pass yet, and this is the state, measured rather than reported:

    sk-run install pie-js     added 242 packages in 6s   EXIT:0
    sk-run npm pie-js build   built in 71ms              EXIT:0
    sk-run npm pie-js test    5 tests failing            EXIT:1

One of the fourteen original failures was fixed here because it masked the rest: the document tests imported
`FabricImage` with `import type` and then used it as a constructor, so eleven tests died on the same
ReferenceError. The five that remain are disagreements between the tests and the core's own API
(`doc.canvas.createObject is not a function`, `expected 100 to be 1`, a null `sourceImage` on
`loadFromJSON`), and they belong to whoever finishes the phase.

Carried in and not endorsed: `canvas@3` as a native dev dependency for headless tests, and an `.npmrc` with
`legacy-peer-deps=true` that silences peer conflicts across the whole workspace.
"""


def run(args):
    out = subprocess.run(args, cwd=PROJECT, capture_output=True, text=True)
    line = (out.stdout + out.stderr).strip()
    if line:
        print(line[:400])


run(["git", "add", "-A"])
run(["git", "commit", "-q", "-m", MESSAGE])
run(["git", "push", "-q", "mirror", "future"])
run(["git", "log", "--oneline", "-3"])
run(["git", "status", "--short"])
