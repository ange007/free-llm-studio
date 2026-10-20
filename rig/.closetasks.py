# -*- coding: utf-8 -*-
"""Close the two language tasks with their run lines, and file what pie-js hit on arrival.

A task moves to done/ only with the line a command actually printed — that is the rule the agents are held
to, and it is the same one here.
"""
import io
import os

ROOT = "/opt/data/cloud/mega/Domains/"
TODAY = "2026-09-07"

CLOSES = {
    "libs/@foundation/docs/TASKS/foundation-ui-14-one-language-switch-per-form.md": """

## Closed {today}

The rule is implemented where the form is assembled: `editFormMixin` counts the text-carrying inputs
(text, textarea, editor, rich-editor, at any depth), and when more than half of them are translatable it
hands EFI `is-multi-lang` plus the application's `lang-list` (`$i18n.availableLocales`). The schema it passes
sets `language_selector_position: 'none'` on those fields, so the per-field controls disappear and the
decision has exactly one control. A form that needs the opposite says `formOptions: {{ multiLang: false }}`.

Deliberately **not** done through EFI's internal `isMultiLangMode`: flipping that changes how values are read
and written for every field, translatable or not, and 141 of EFI's own tests said so within one run. The
prop-level path is the one its tests use.

Measured on the kontrl tariff form (2 of 3 text fields translatable) through the browser:

```
sk-run e2e kontrl form-language
   language selectors: 1 | field badges: 2
   first badge reads: "EN"
  2 passed (11.2s)   ---EXIT:0---
```

And nothing else moved:

```
sk-run npm kontrl build   -> ---EXIT:0---      sk-run tests kontrl -> 430 passed ---EXIT:0---
sk-run npm vicus  build   -> ---EXIT:0---      sk-run tests vicus  -> 304 passed ---EXIT:0---
```

The acceptance test lives in `kontrl/tests/e2e/form-language.spec.ts`.
""",
    "components/vue-edit-form-inputs/docs/TASKS/efi-05-multilang-badge.md": """

## Closed {today}

`isMultiLangInput()` and `languageOf()` on the composable, and a badge on the label in `EditFormInputs.vue`
that shows the language the field is being edited in. It reads the shape the backend actually sends
(`options.multi_lang`) as well as the camelCase one, and it is per-input aware: a field with its own language
override shows that language, not the form's.

```
sk-run npm vue-edit-form-inputs test       -> 81 files, 1249 tests passed  ---EXIT:0---
sk-run npm vue-edit-form-inputs test:vue2  -> 32 files,  602 tests passed  ---EXIT:0---
sk-run npm vue-edit-form-inputs build      -> ---EXIT:0---
```

Six of those tests are new (`tests/vitest/unit/composables/multiLangBadge.spec.ts`) and cover what the badge
must never do: claim a plain field is translated. In the browser, on kontrl's tariff form:

```
   language selectors: 1 | field badges: 2 | first badge reads: "EN"
```
""",
}

for path, note in CLOSES.items():
    full = ROOT + path
    text = io.open(full, encoding="utf-8").read()
    io.open(full, "w", encoding="utf-8", newline="\n").write(text + note.format(today=TODAY))
    done_dir = os.path.join(os.path.dirname(full), "done")
    os.makedirs(done_dir, exist_ok=True)
    os.rename(full, os.path.join(done_dir, os.path.basename(full)))
    print("closed", os.path.basename(full))

PIE = ROOT + "libs/pie-js/docs/TASKS/pie-js-01-node-sass-eol.md"
os.makedirs(os.path.dirname(PIE), exist_ok=True)
io.open(PIE, "w", encoding="utf-8", newline="\n").write("""---
id: pie-js-01-node-sass-eol
project: libs/pie-js
source: measurement
severity: major
evidence:
  - "sk-run install pie-js (2026-09-07): npm error path /libs/pie-js/node_modules/node-sass, `node scripts/build.js` fails to compile with node-gyp on node 22 — ---EXIT:1---"
  - "npm warn deprecated node-sass@4.14.1: Node Sass is no longer supported. Please use `sass` or `sass-embedded` instead"
  - "the package has no test script and 0.0.1 in package.json; its build is gulp-based"
acceptance: "sk-run install pie-js -> ---EXIT:0--- on a toolchain from the allowlist, and the styles still build"
generated_by: measurement
---

# pie-js cannot install: node-sass 4.14 does not build on a current node

The package moved into `libs/` today and became runnable on the rig — and the first run showed that its
dependencies do not install at all. `node-sass@4.14.1` compiles a native binding through node-gyp and was
abandoned before node 18; on node 22 the build fails outright.

The cheap-looking fix is to add an ancient node to the runner's allowlist. That is the wrong trade: it keeps
a dead compiler alive on this rig forever. The dependency itself is what should move — `sass` (dart-sass) is
the drop-in the deprecation notice names, and the gulp pipeline is small.

Until then `pie-js` is a directory we sync, not a package we can build.
""")
print("wrote pie-js-01-node-sass-eol.md")
