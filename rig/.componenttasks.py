# -*- coding: utf-8 -*-
"""File the lint state of both components, now that it can be measured.

Until today neither suite could be run on this host at all, so "green" was a word in a closed task rather
than a line from a run. With the node stacks in place the numbers exist, and two of them are red — style
errors that fail `npm run lint`. They go into the task files in the same shape as the rest, with the run line
as evidence, rather than being fixed in passing: a formatting sweep across two component trees is its own
change, and it needs a review of its own.
"""
import io

TASKS = {
    "/opt/data/cloud/mega/Domains/components/vue-block-builder/docs/TASKS/vbb-05-lint-red.md": """---
id: vbb-05-lint-red
project: components/vue-block-builder
source: measurement
severity: minor
evidence:
  - "sk-run npm vue-block-builder lint (2026-09-06): 1454 problems (61 errors, 1393 warnings), ---EXIT:1---"
  - "57 of the 61 errors are fixable by `eslint --fix`: padding-line-between-statements (20), brace-style (12), arrow-parens (7), comma-dangle (3)"
  - "the warnings are almost all @typescript-eslint/no-explicit-any and vue/require-default-prop"
acceptance: "sk-run npm vue-block-builder lint -> ---EXIT:0---, with the test suite still at 73 files / 680 tests passed"
generated_by: measurement
---

# `npm run lint` is red on style, and now that can be seen

The suite is green (`73 passed (73) | 680 tests`), the build passes, and the linter fails — on formatting.
This was invisible until 2026-09-06, because there was no way to run node for this package on the rig: no
npm on the host, and `sk-run` knew only the two applications.

The errors are mechanical and almost all fixable by the tool:

```
✖ 1454 problems (61 errors, 1393 warnings)
  57 errors and 16 warnings potentially fixable with the `--fix` option
```

## Boundary

`eslint --fix` first, then read the diff: a formatting sweep touches most of the tree, so it is worth one
commit of its own and a look at what it changed. The `no-explicit-any` warnings are **not** part of this
task — replacing `any` with real types is design work, not formatting, and it belongs with the typing tasks.

## How it is run

```
sk-run install vue-block-builder      # once, into the stack's own volume
sk-run npm vue-block-builder lint
sk-run npm vue-block-builder test
```
""",
    "/opt/data/cloud/mega/Domains/components/vue-edit-form-inputs/docs/TASKS/efi-04-lint-red.md": """---
id: efi-04-lint-red
project: components/vue-edit-form-inputs
source: measurement
severity: minor
evidence:
  - "sk-run npm vue-edit-form-inputs lint (2026-09-06): 1545 problems (26 errors, 1519 warnings), ---EXIT:1---"
  - "19 of the 26 errors are fixable by `eslint --fix`: arrow-parens, semi, comma-dangle"
  - "both suites are green the same day: vue3 80 files / 1243 tests, vue2 596 passed / 6 skipped"
acceptance: "sk-run npm vue-edit-form-inputs lint -> ---EXIT:0---, with both suites unchanged (vue3 1243 passed, vue2 596 passed)"
generated_by: measurement
---

# `npm run lint` is red on style, while both suites are green

Measured on 2026-09-06, the first day this package could be run on the rig at all — it had no `node_modules`
here and no way to install them.

```
✖ 1545 problems (26 errors, 1519 warnings)
  19 errors and 2 warnings potentially fixable with the `--fix` option
```

The suites, the same day and through the same runner:

```
sk-run npm vue-edit-form-inputs test        -> 80 files, 1243 tests passed, ---EXIT:0---
sk-run npm vue-edit-form-inputs test:vue2   -> 596 passed, 6 skipped,      ---EXIT:0---
sk-run npm vue-edit-form-inputs build       -> ---EXIT:0---
```

## Boundary

Formatting only. The 1519 warnings are `no-explicit-any` and `require-default-prop`; those are typing and API
decisions, and putting them in the same change would bury the part that can be reviewed at a glance.
""",
}

for path, text in TASKS.items():
    with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print("wrote %s (%d chars)" % (path.rsplit("/", 1)[-1], len(text)))
