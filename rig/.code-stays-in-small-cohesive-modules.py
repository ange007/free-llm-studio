#!/usr/bin/env python3
"""Room skill: code stays in small, cohesive modules.

Owner, 2026-09-29: "give the canvas agents a rule that a project must be split as far as possible into
logically related pieces". The measurement behind it: three pie-js stage rooms quit within 4-16 min
with 0 commits, at 41-52k prompt tokens per call on gemini-3.5-flash-lite and nemotron-3-super, while
the file they had to change, packages/element/src/pie-editor.ts, is 3,058 lines (about 35-40k tokens
per whole read). A small model cannot hold a monolith. The rule stops new monoliths growing and has a
touched file shrink a little, but only within the task's scope, so it never turns into a rewrite.

Idempotent; exact anchor (inserted before "## When a tool refuses"); backup
.bak-code-stays-in-small-cohesive-modules. Usage: python3 this.py <path to 01-workspace.md.tmpl>
"""
import io, os, shutil, sys

MARK = "## Code stays in small, cohesive modules"
path = sys.argv[1]
src = io.open(path, encoding="utf-8").read()
if MARK in src:
    print("already installed")
    sys.exit(0)
ANCHOR = "\n## When a tool refuses\n"
if src.count(ANCHOR) != 1:
    sys.exit("anchor found %d times" % src.count(ANCHOR))
SECTION = """
## Code stays in small, cohesive modules

A module does one thing, and its name says what. Keep source files under about **400-600 lines**. A
file of 3,000 lines costs a whole context to read once, and the models that run rooms here lose the task
inside it. Measured 2026-09-29: three pie-js rooms quit within minutes on a 3,058-line file.

- **New code goes into a new, focused module,** not onto the end of the biggest file. Name it after what
  it does (`crop-overlay.ts`, `TariffBenefits.php`), keep its public surface small, and import it where
  it is used.
- **Before changing a file over ~600 lines,** move out **only the part your task changes** into its own
  module first, as a **separate commit that changes no behaviour** (build, typecheck and tests green,
  the same test count). Then make your change in the new module. Say so in the closing report.
- **Do not split what your task does not touch.** A bigger split is its own task: write it as a stage
  file (see the section above), and do not start it in this sitting.
- **Read by outline, not whole.** For a large file, list its classes and functions first (`grep -n`
  for `class |function |def |export `) and read the line ranges you need. Never open a generated file
  (`_ide_helper*.php`, `.phpstorm.meta.php`, `*.min.js`, built bundles under `examples/`, `dist/`,
  `build/`, `vendor/`, `node_modules/`).
"""
new = src.replace(ANCHOR, "\n" + SECTION.strip("\n") + "\n\n" + ANCHOR.lstrip("\n"), 1)
shutil.copy2(path, path + ".bak-code-stays-in-small-cohesive-modules")
tmp = path + ".tmp-modules"
io.open(tmp, "w", encoding="utf-8").write(new)
shutil.copymode(path, tmp)
os.replace(tmp, path)
assert MARK in io.open(path, encoding="utf-8").read()
print("installed")
