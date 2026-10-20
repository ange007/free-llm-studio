# -*- coding: utf-8 -*-
"""File the core finding a browser run produced, and record it in the demo task rather than closing it.

The demo page was rewritten (it was TypeScript inside `<script type="module">`, so a browser ran none of it
and the canvas had 0 opaque pixels). With valid JavaScript the pipeline runs and exports a PNG, which is
most of pie-js-03's acceptance - but the acceptance also asks for undo, and undo is where the **core** turns
out to be broken. Measured in Chromium, in a module instance nothing else had touched:

    forward 1 ops -> Blob 1924 B, canvas 336x240
    forward 2 ops -> FAIL drawImage: the provided value is not of type (…ImageBitmap…)
    forward 3 ops -> FAIL drawImage
    replay 2 ops  -> FAIL drawImage
    replay 1 ops  -> FAIL drawImage
    replay 0 ops  -> Blob 1913 B, canvas 282x192      <- no operations, and not the source size

    at In.execute (pie-core.js:7295) | at Yr.rebuild (pie-core.js:7544) | at Yr.applyOperations (7519)

So `applyOperations` can apply one operation and cannot replay two, and a document with an empty log does
not return to its source dimensions. That is the seam the unit tests do not cover - which is exactly why
this page was worth an hour.
"""
import io
import os

TASKS = "/mnt/mega/components/pie-js/docs/TASKS"

NEW_TASK = """---
id: pie-js-04-operation-replay-is-broken
project: components/pie-js
source: measurement
severity: major
evidence:
  - "in Chromium, on a module instance nothing else had used: `applyOperations` with one operation exports a 1924 B PNG at 336x240; with two it throws `Failed to execute 'drawImage' on 'CanvasRenderingContext2D': The provided value is not of type (CSSImageValue or HTMLCanvasElement or HTMLImageElement or HTMLVideoElement or ImageBitmap or OffscreenCanvas or SVGImageElement or VideoFrame)`"
  - "the stack names the seam: `at In.execute (pie-core.js:7295) | at Yr.rebuild (pie-core.js:7544) | at Yr.applyOperations (pie-core.js:7519)`"
  - "after the failures, `applyOperations([])` exports at 282x192 - a document with an empty log does not return to its source size of 400x300"
  - "the same sequence run forward one operation at a time through `createCommand` does not throw but produces dimensions a colour operation cannot explain: crop 336x240, rotate 192x282, filter 226x161"
  - "unit tests cover the tools and the export separately; nothing covers replay, which is what History and undo are built on"
acceptance: "`applyOperations` replays any prefix of a recorded log from the source image: crop -> rotate -> filter exports a PNG at each of 1, 2 and 3 operations, replaying back down to 0 returns the source dimensions, and every step is asserted in a headless browser run of examples/headless.html with the exported sizes printed"
generated_by: measurement
---

# The command log cannot be replayed, so undo cannot work

`Document.applyOperations` is the only path a UI has for undo: drop the last record and re-apply what is
left. The core rebuilds from the source image on every call - and the rebuild throws on the second
operation, every time, with a `drawImage` type error that says it was handed something that is not an
image.

## What the measurement says

Three separate facts, and they are probably one bug:

1. **the second operation in a replay throws.** One operation rebuilds and exports; two do not. The stack is
   `applyOperations -> rebuild -> execute`, so the value handed to `drawImage` is produced by the rebuild
   between the first and second command - the intermediate surface, not the source;
2. **an empty log does not restore the source size.** `applyOperations([])` exported 282x192 from a 400x300
   source. Something is mutating the document's canvas outside the rebuild, and the rebuild trusts it;
3. **applying forward, one at a time, is a different code path** and does not throw - but a `filter`,
   which cannot change dimensions, moved the canvas from 192x282 to 226x161. So the forward path is wrong
   in a quieter way.

## Why it matters more than it looks

Every other piece is real: the tools are registered, `loadSourceImage` works, `exportDocument` returns a
PNG. This one function is what turns them into an editor. Until it replays, `History` is a list nobody can
walk, `<pie-editor>` cannot have an undo button, and `examples/headless.html` can demonstrate a pipeline
but not the thing that makes a pipeline editable.

## Where to look

`packages/core/dist/pie-core.js` is a bundle; the sources are `packages/core/src`. The stack points at the
crop/rotate command `execute` and at `Document.rebuild`. Two questions answer the whole task: what does
`rebuild` pass to the next command's `execute`, and who resizes `doc.canvas` when the log is emptied.

## Boundary

Fix the replay and cover it with a unit test at the seam - source -> two operations -> export - plus the
browser assertion in the demo page. Do not rewrite the tools, and do not touch the demo's shape: it is the
reference the UI has to match.
"""

path = os.path.join(TASKS, "pie-js-04-operation-replay-is-broken.md")
if os.path.exists(path):
    print("  the replay task already exists")
else:
    io.open(path, "w", encoding="utf-8", newline="\n").write(NEW_TASK)
    print("  filed pie-js-04-operation-replay-is-broken")

# ---- and pie-js-03 stays open, with what the run proved and what it did not
DEMO_TASK = os.path.join(TASKS, "pie-js-03-headless-demo-page.md")
text = io.open(DEMO_TASK, encoding="utf-8").read().replace("\r\n", "\n")

BLOCK = """
## Run 2026-09-08: the page works, the core does not replay

The page was rewritten because it could never have run: it was TypeScript inside
`<script type="module">`, so the browser failed on the first type annotation and executed none of it - the
original canvas measured **0** opaque pixels - and it imported `../packages/core/dist/pie-core.js`, which is
outside the directory the demo serves. It now imports the `./pie-core.js` that travels with the example.

What a headless Chromium run proves today:

```
HTTP 200 http://192.168.1.247:8400/headless.html
ORIGINAL {"width":400,"height":300,"opaque":120000}
· sample image        23.4 ms  145197 bytes, drawn on the original canvas
· loadSourceImage      3.4 ms  400×300, orientation 1
· new Document         2.8 ms  400×300
· ToolRegistry         0.2 ms  crop, rotate, flip, resize, finetune, filter
· operation: crop      1.3 ms  1 in the log, canvas 336×240
· operation: rotate    2.0 ms  2 in the log, canvas 192×282
· operation: filter    2.3 ms  3 in the log, canvas 226×161
· export              13.4 ms  16.2 KB, magic PNG
CANVASES original opaque=120000 sum=51878532 | result opaque=61200 sum=25590216
```

So: the page opens over http, the bundled sample loads with no network, three operations go through the
registry with the elapsed milliseconds each, the export is a real PNG by its magic bytes, and both canvases
are non-empty with the result differing from the original.

**What is not done, and why this task stays open:** the acceptance also asks for undo, and undo throws -
inside the core, not in the page:

```
! undo   TypeError: Failed to execute 'drawImage' on 'CanvasRenderingContext2D':
         The provided value is not of type (…ImageBitmap…)
```

Reduced to the core alone, on a page that had run nothing: one operation replays, two do not, and an empty
log exports at 282×192 from a 400×300 source. That is filed as **pie-js-04-operation-replay-is-broken**
with the stack frames. This task closes when that one does and the browser run asserts the undo step too.
"""

if "the page works, the core does not replay" in text:
    print("  pie-js-03 already carries the run")
else:
    io.open(DEMO_TASK, "w", encoding="utf-8", newline="\n").write(text.rstrip() + "\n" + BLOCK)
    print("  pie-js-03 carries the run and names what blocks it")

# ---- clean up the temporary fixture: it was for one measurement, not for the demo
probe = "/mnt/mega/components/pie-js/examples/probe.html"
if os.path.exists(probe):
    os.remove(probe)
    print("  removed the temporary probe.html from the demo directory")
