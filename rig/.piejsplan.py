# -*- coding: utf-8 -*-
"""The refactor plan for pie-js, as a task file the canvas agent works from.

Written after reading the package (1459 lines of own JS, 2020 vintage) and after looking at what the
competitors ship, because the question "what should it be" is answered by the gap in the market, not by
taste: there is no maintained, MIT, framework-agnostic image editor with a complete UI. Filerobot is
React/vanilla only and still on a beta line, tui.image-editor's last release is five years old, Pintura is
commercial. That gap is the brief.

The four decisions the owner made are written into the plan as decisions, not options: Fabric.js v6 as the
engine, a web component plus thin adapters as the shape, shadow DOM with CSS variables for styling, and a v1
that stops at the base editor with text, annotations, stickers and frames.
"""
import io
import os

PATH = "/opt/data/cloud/mega/Domains/components/pie-js/docs/TASKS/pie-js-02-refactor-to-modern-library.md"
os.makedirs(os.path.dirname(PATH), exist_ok=True)

TEXT = """---
id: pie-js-02-refactor-to-modern-library
project: components/pie-js
source: owner-request
severity: major
evidence:
  - "measured 2026-09-07: 1459 lines of own JS across 11 files, largest is src/js/editor.js at 312; src/js/tabs/filters.js and shapes.js are 0 lines (declared, never written)"
  - "src/libs ships vendored copies: jquery, bootstrap, fabricjs, fontawesome, nunjucks, ruler, sortable, i18n - 3.6 MB in build/libs"
  - "build is gulp 4 + node-sass 4.14; `sk-run install pie-js` fails: node-sass cannot compile on node 22 (---EXIT:1---), so the package cannot even be installed today"
  - "no test suite of any kind (project-map: 'no test suite found'); 2 locales (en, ru); engine field says node ~9.4.0"
  - "the market gap, measured against the competition 2026-09-07: Filerobot (MIT) ships React + vanilla only and is on 5.0.0-beta.159; tui.image-editor has Vue/React wrappers but its last release is ~5 years old; Pintura covers every framework and both layouts but is commercial"
acceptance: "@pie-js/core + @pie-js/element publishable from a vite library build with TypeScript types, no vendored libraries and no gulp; the editor works in a Bootstrap app, a Tailwind app and a bare page without style collisions; mobile and desktop layouts both pass their Playwright runs; unit coverage of core over 80% with the number printed by the run; and every phase below closed with the line its command printed"
generated_by: owner-request
---

# pie-js, second edition: a maintained, framework-agnostic, MIT image editor

## Why this is worth doing rather than adopting something

There is a hole in the open-source landscape, and it is exactly the shape of this package. A maintained MIT
editor with a complete UI that drops into **any** framework does not exist today: Filerobot is React and
vanilla only and still ships a beta line; tui.image-editor has the wrappers but has not been released in
about five years; Pintura does everything and is commercial. Konva and Fabric are engines, not editors.

So the goal is not "modernise the old code". The goal is the thing that is missing: **one editor, every
framework, both layouts, MIT, tested.**

## What exists today (read before planning anything)

* 1459 lines of own JavaScript, ES5-era, jQuery-driven, 11 files. `src/js/editor.js` (312 lines) is the
  centre; `src/js/tabs/filters.js` and `src/js/tabs/shapes.js` are **empty files** — the tabs exist in the
  UI and do nothing.
* Vendored dependencies inside the repository (`src/libs`): jQuery, Bootstrap, Fabric.js, FontAwesome,
  nunjucks, a ruler, sortable, an i18n shim — 3.6 MB of `build/libs`.
* Templates are nunjucks `.tpl` files compiled into `build/templates.js` by gulp.
* Configuration as JSON: `src/config/stickers.json`, `fonts.json` (Google Fonts list), locales `en`/`ru`.
* The build does not run: `node-sass@4.14.1` needs node-gyp against a node from 2019.

What is worth keeping: the **feature idea** (tabs for basics/filters/text/stickers/shapes over a Fabric
canvas), the sticker and font configuration as data, and the layer panel concept. Everything else is a
rewrite, and the tests are what make it a rewrite rather than a gamble.

## Decisions already made (do not re-open)

1. **Engine: Fabric.js v6.** SVG in and out matters here — frames, templates and our own page builder speak
   SVG — and Fabric is oriented at image editing with brushes included. The current object model ports
   rather than being thrown away.
2. **Shape: a framework-agnostic core plus a web component, with thin adapters.**
   `@pie-js/core` (headless: document model, history, export pipeline, no DOM assumptions beyond canvas),
   `@pie-js/element` (`<pie-editor>`, the whole UI), then `@pie-js/vue`, `/react`, `/svelte`, `/angular` —
   each a wrapper of about fifty lines, not a second UI.
3. **Styling: shadow DOM plus CSS custom properties.** Host styles cannot leak in, ours cannot leak out, and
   the theme is a token set (`--pie-accent`, `--pie-radius`, `--pie-surface`, …). An opt-out
   (`shadow="false"`) exists for people who want to restyle from the outside.
4. **v1 scope:** crop/rotate/flip/resize, finetune, filters, text, annotations, stickers, frames, export.
   Redaction, templates, AI hooks and video are v2 and must not be started in v1.

## Target architecture

    packages/
      core/         @pie-js/core     document model, tools API, history, export; Fabric v6; zero UI
      element/      @pie-js/element  <pie-editor>: shadow DOM, tokens, mobile + desktop layouts
      vue/          @pie-js/vue      wrapper
      react/        @pie-js/react    wrapper
      svelte/       @pie-js/svelte   wrapper
      angular/      @pie-js/angular  wrapper
    apps/
      playground/                    the demo that is also the e2e target
    packs/
      stickers/ fonts/ frames/       data, versioned separately from code

### The core's public surface (design it before writing it)

* `createEditor({ image, tools, locale, output })` → an editor instance with an explicit lifecycle
  (`load`, `destroy`), and **no** globals.
* A **document model** that serialises to JSON and to SVG, and loads back from either. Every user action is
  a command against this model; the model does not know about the DOM.
* **History** as a command log — `undo`/`redo` operate on commands, not on canvas snapshots, so memory does
  not grow with image size.
* **Tools as plugins**: a tool declares its id, its icon, its panel schema and its command handlers. The
  built-in tools are registered the same way third-party ones are — if a built-in tool needs a private hook,
  the plugin API is wrong.
* **Export pipeline**: source → operations → target, with the target declaring format (`jpeg|png|webp|avif|
  svg`), quality, maximum dimensions and a size budget. Export must be available **headless**, without the
  element, for server-side or off-screen use.

### Images and frames: the part that is usually done badly

* **EXIF orientation** honoured on load, and stripped on export unless asked to keep it.
* **Large images**: work on a downscaled preview and apply the operation log to the original at export
  time, so a 40-megapixel photo does not freeze the tab. Measure and record the threshold.
* **Frames** are data, not code: an SVG/CSS-described frame with its safe area and bleed, loaded from a pack.
  The same mechanism gives crop overlays (profile-picture circles, print bleed guides).
* **Colour**: keep the source colour space where the browser exposes it; do not silently convert.
* Formats: whatever the browser decodes for input (JPEG, PNG, WebP, AVIF, GIF, SVG, BMP); output at least
  JPEG, PNG, WebP and SVG.

### Two layouts, one editor

* **desktop**: tool rail on the left, canvas centre, contextual panel right, layers panel dockable.
* **mobile**: canvas fills the screen, a bottom tool bar, panels as bottom sheets, gestures (pinch to zoom,
  two-finger pan, long-press for context) and hit areas of at least 44 px.
* The switch is by container size, not by user agent, and is overridable (`layout="mobile|desktop|auto"`).
* Both layouts are the **same** component and the same tests; a feature is not done until both pass.

## Feature bar for v1 (from what the competition actually ships)

| tool | what v1 must do |
|---|---|
| crop | free, fixed ratio, list of ratios, ratio changeable at runtime, rotate, flip, straighten, zoom by wheel/pinch |
| resize | client-side resize and format conversion with a size budget |
| finetune | brightness, contrast, exposure, saturation, clarity, gamma — as a live preview |
| filters | preset set, extendable by consumers, UI generated from the registry |
| text | fonts from a pack, size/colour/alignment, multi-line, editing on canvas |
| annotate | rectangle, ellipse, line, arrow, freehand; move/resize/rotate/duplicate/z-order/delete |
| stickers | packs as data, custom packs, SVG and raster |
| frames | frame packs with safe area, plus crop overlays and guides |
| export | jpeg/png/webp/svg, quality, max size, headless mode |
| mount | inline, modal and overlay mounting modes |
| i18n | every label translatable; en and uk shipped, ru kept |
| a11y | full keyboard operation, visible focus, aria on every control, no keyboard trap |

Explicit non-goals for v1: redaction, saved templates, AI (background removal, generative fill), video.

## Testing, because this is what makes it a library rather than a demo

1. **Core, unit (vitest, no DOM)**: the document model, the command log, the export pipeline. Coverage over
   80%, with the number printed by the run.
2. **Element, component tests**: mount `<pie-editor>`, drive it through the public API, assert on the
   emitted document rather than on pixels.
3. **Golden images**: for each operation, one small fixture in, one expected PNG out, compared with a
   tolerance. This is what catches a filter changing by accident.
4. **Playwright e2e, both layouts**: crop → finetune → text → export in each, plus a run in a Bootstrap host
   page and a Tailwind host page to prove the shadow DOM isolation.
5. **Every framework adapter** gets a smoke test that mounts it and exports one image, so "works in Vue" is
   a line from a run and not a claim in the README.
6. **Build guard**: the published bundles are size-checked (core, element, and the sum) with the numbers in
   the task, so a dependency creeping in is visible.

## Phases, each closed by its own run

**Phase 0 — make it buildable.** Remove gulp and node-sass; vite library build; TypeScript; `sk-run install
pie-js` and `sk-run npm pie-js build` both `EXIT:0`. Nothing else changes in this phase.
*Acceptance:* both commands green, with their lines in this file.

**Phase 1 — the core, headless.** Document model, command log, export pipeline over Fabric v6; no UI.
*Acceptance:* vitest over 80% coverage on `packages/core`, plus one golden image per operation.

**Phase 2 — the element.** `<pie-editor>` with shadow DOM, tokens, both layouts, crop/finetune/filters.
*Acceptance:* Playwright green in both layouts and inside a Bootstrap page and a Tailwind page.

**Phase 3 — text, annotations, stickers, frames.** The plugin API is proven by writing these as plugins.
*Acceptance:* one third-party-style plugin written in the test suite, registered without touching core.

**Phase 4 — adapters and the playground.** Vue, React, Svelte, Angular wrappers; the playground doubles as
the e2e target and the docs.
*Acceptance:* a smoke test per adapter, each exporting an image.

**Phase 5 — release readiness.** README with a copy-paste example per framework, CHANGELOG, licence headers,
bundle-size numbers, published `dist` and types, i18n en/uk/ru.
*Acceptance:* `npm pack` produces a tarball whose contents are listed in this file, and the size guard passes.

## How this is run on the rig

    sk-run install pie-js               # dependencies, into the runner's own volume
    sk-run npm pie-js build             # vite library build
    sk-run npm pie-js test              # vitest
    sk-run npm pie-js lint

The toolchain is declared by the package: put `node22` in `.rig/toolchain` (the allowlist also has node20 and
node24). **Phase 0 is a hard prerequisite** — until node-sass is gone, `install` fails and nothing else can
be measured.

## Boundaries

* Do not commit — leave the work in the tree, the commit is the owner's.
* Do not start v2 features (redaction, templates, AI, video), and do not add a dependency without saying in
  the report what it costs in bundle size.
* Anything you notice outside this task is a **separate task file** in `docs/TASKS/`, not a fix in passing.
* `pie-js` has no git repository of its own yet — say so in the report rather than creating one; that is the
  owner's call.
"""

io.open(PATH, "w", encoding="utf-8", newline="\n").write(TEXT)
print("wrote", PATH.rsplit("/", 1)[-1], "(%d chars)" % len(TEXT))
