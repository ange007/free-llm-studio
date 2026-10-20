# -*- coding: utf-8 -*-
"""A task file for the demo pie-js can actually give today, written into the project the room is working in.

Asked whether pie-js is ready to show: it is not, and the reason is precise rather than vague. `packages/core`
is real - `Editor`, `Document`, `History`, crop/rotate/flip/resize/finetune/filter, export, an EXIF-aware
loader - and it builds (`---EXIT:0---`). `<pie-editor>` is still a shell: shadow DOM and CSS tokens, with "the
full UI is built in later phases" written in its own header, and a 1.94 kB bundle to match. The only page in
the repository that renders anything is `build/index.html`, dated 21 August 2020 - the vendored editor from
before any of this work. Showing that as "pie-js" would misrepresent both the old project and the new one.

What can be shown today is the core doing real work with no UI at all, and that is worth having on its own:
it makes the phase visible, it is the first thing that would catch a regression in the pipeline end to end,
and it becomes the skeleton the phase-2 UI is hung on.

Written as a task file rather than done directly: a room is editing this repository right now.
"""
import io
import os

TASKS = "/mnt/mega/components/pie-js/docs/TASKS"
NAME = "pie-js-03-headless-demo-page"

BODY = """---
id: pie-js-03-headless-demo-page
project: components/pie-js
source: decision
severity: minor
evidence:
  - "2026-09-08: `npm pie-js build` is green - packages/core/dist/pie-core.js and packages/element/dist/pie-element.js (1.94 kB) ---EXIT:0---"
  - "packages/element/src/pie-editor.ts is a shell: shadow DOM and CSS tokens, its own header says 'the full UI is built in later phases'"
  - "the only renderable page in the repository is build/index.html, dated 2020-08-21 - the vendored editor from before this work"
  - "packages/core exports Editor, Document, History, ToolRegistry, exportDocument, loadSourceImage and the tools crop/rotate/flip/resize/finetune/filter"
acceptance: "examples/headless.html opens over http, loads a bundled sample image, applies crop -> rotate -> filter through the core API, exports, and shows before/after with the elapsed milliseconds per step - proven by a run_e2e spec that asserts the exported blob is a PNG and both canvases are non-empty"
generated_by: decision
---

# A page that proves the core, before there is a UI to show

The question this answers is "can we show pie-js yet". Today the honest answer is no: the core is real and
the element is a shell, so a demo would be an empty bordered stage - and the 2020 build in `build/` is a
different program.

A headless page closes that gap without waiting for phase 2. It uses the library the way an integrator would
- import the bundle, build a document, run commands, export - and it renders the result with plain canvases
rather than any editor chrome.

## What it does

1. loads a sample image shipped with the example (no network, no upload dialog);
2. runs a fixed sequence through the public API: `crop` -> `rotate(90)` -> a filter, each through the
   command log, so `History` is exercised and undo is demonstrable;
3. calls `exportDocument` and draws the result next to the original;
4. prints the elapsed milliseconds per step and the exported size, because "it works" is not a measurement.

## Boundaries

* **no editor UI.** Buttons to run the sequence and to undo, nothing else - the moment this grows a toolbar
  it starts competing with phase 2.
* **no new dependency.** It imports the built bundle from `packages/core/dist`, the way a consumer would.
* **it does not replace `build/`.** The 2020 directory stays until the new editor can take over; this page
  lives in `examples/` and says at the top what it is and what it is not.

## Why it is worth the hour

* the demo mechanism on the dashboard raises any directory with an `index.html`, so this makes pie-js
  demonstrable with one click and no explanation;
* it is the first end-to-end exercise of loader -> document -> commands -> export in one place; the unit
  tests cover the pieces, nothing covers the seam between them;
* when phase 2 lands, this page is the reference the UI has to match.
"""

os.makedirs(TASKS, exist_ok=True)
path = os.path.join(TASKS, NAME + ".md")
if os.path.exists(path):
    print("  already there: %s" % NAME)
else:
    io.open(path, "w", encoding="utf-8", newline="\n").write(BODY)
    os.chmod(path, 0o644)
    print("  written: %s" % path)
