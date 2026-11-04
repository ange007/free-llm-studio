# pie-js: own engine or an off-the-shelf one? Independent review, 2026-11-04

Read-only. Sources: pie-js tree (MEGA copy, sources as of today), git mirror `/srv/git/pie-js.git` (branch `future`, 983 non-merge commits),
docs/ARCHITECTURE-2026-09-29.md, docs/research/2026-10-22-independent-review.md, docs/TASKS (115 task families, 313 files).
Engine sizes for Konva/Pixi/Paper are published figures from memory, not measured here (none is in node_modules); Fabric was measured.

## 1. The decision, as the history shows it
- 2026-09-07, pie-js-02 "decisions already made": **Engine: Fabric.js v6** (SVG in/out, brushes, the 2020 editor was Fabric).
  The same file says why not adopt an editor: Filerobot = React+vanilla beta, tui.image-editor dead, Pintura commercial; "Konva and Fabric are engines, not editors".
- Phase 1 (09-07..09-10) built a **replayable command log over one raster `Surface`**, shown as Fabric's `backgroundImage`. Fabric objects
  added with `addObject` died on the next undo (`rebuild()` clears the canvas) and `loadFromJSON` never read them (pie-js-02 l.4342-4356).
- 2026-09-28, pie-js-14 option B (owner): a live object tier **derived from the same log**. 09-29 the tier landed in one day (s05 data model
  19fe7a7, s06 compositor f0d5ba5, s07 annotate, s08 select/move/resize/rotate 5a6f3b6); 10-11 strokes as objects, crisp zoom (s18).
- **No document ever weighed "build the object tier on Fabric objects (or Konva) vs our own".** The own engine followed from the log-first
  model: objects must be rebuilt by replay, stored as normalised boxes, and painted at preview size and again at source size for export.
  Fabric shrank by omission; the 10-22 review counted what was left and filed drop-fabric (P3).
- Today Fabric does: `StaticCanvas` holding one background bitmap, `renderAll/setDimensions`, `toSVG()` only when there are no objects
  (document.ts:734), `FabricImage` as an image wrapper in loader/export/surface. Zero Fabric objects, events or controls.

## 2. What our engine costs
Non-test TS lines today: 42 656 total (element 19 797, core 11 475, plugins 11 384). The parts an engine would replace:
| area | own lines | an engine gives this? |
|---|---|---|
| object model + object commands (core/objects) | 1 687 | Fabric/Konva: node tree, yes; history/replay: **no** (neither has undo) |
| compositor (document.ts paintStack/paintObjects/groups/cache) | ~250 of 1 242 | yes (scene render, opacity, blend, groups) |
| type renderers in plugins (shapes, stroke geometry, stickers, text, image, frames) | 3 170 | partly: Rect/Ellipse/Path/Text/Image yes; stroke smoothing, frames no |
| hit-testing (default rotated box + 2 per-type) | ~19 + ~60 | Fabric (perPixelTargetFind), Konva (hit canvas, hitStrokeWidth), Paper (geometric, tolerance) |
| transform controls, overlays, snap, marquee, pointer routing | 4 112 | Fabric controls / Konva Transformer cover ~selection-overlay (815) + marquee; not path/point editors, not snap guides |
| zoom/pan/HiDPI | 464 | Fabric/Konva: zoom + pixelRatio yes |
| SVG writer + export + format + PDF | 1 162 | Fabric toSVG yes; Konva/Pixi **no SVG**; Paper excellent SVG; PDF/format: none |
| history | 678 | none of them |
| text layout, font packs, in-place editor | 1 374 | Fabric Textbox (wrap, in-canvas edit, charSpacing, stroke, shadow); Konva Text (no editing) |
So at most ~6-8 k of 42.6 k lines (15-20%) is the kind of code an engine would delete; the rest (UI 19.8 k, i18n, tool panel, layout,
phone sheet, raster ops, packs, actions/AI) no engine supplies.
Rework hotspots are **not** the engine: most-changed sources are pie-editor.ts 68 commits, styles.ts 68, types.ts 47, i18n.ts 45,
tool-panel.ts 43; engine files (objects/, document.ts, overlays, input, view, history, export) are 82 of 412 package commits (20%),
selection-overlay 12, path-overlay 10. Engine-shaped bugs that did cost rooms: pie-js-40 (picked by box, not ink: 2 stages),
pie-js-32 (filter entry recomposited whole stack: 5 stages), reuse-composite-canvas / lower-stack-cache-key (45 MP composite per move),
s18 crisp zoom. Open engine-shaped epics an engine would shorten: object masks (9 stages; Fabric clipPath), text styles (6; Fabric has
weight/spacing/stroke/shadow), per-object effects (Fabric/Konva filters), polygons. Neither Fabric nor Konva would shorten snapping
(10 stages), touch object gestures (4), align/distribute, PDF, multi-page, font embedding in SVG, collaboration op stream.
Fabric is also a source of friction, not only weight: its retina scaling made an 8 MP preview a ~55 MP canvas and OOM-killed WSL on the
mobile project (pie-js-02 l.6287); display-resolution.ts fights `setDimensions` resetting the backing store on every rebuild;
`StaticCanvas.destroy()` disposes the caller's image (export.ts:319); node needs `@types/jsdom` and dies on Fabric's env probe.
Size: Fabric's `index.min.mjs` is bundled whole into pie-core.js: 316 082 B raw / 93 733 B gzip-9 (measured). pie-core.js was
394 789 B on 09-10 (Fabric = 80%); ~474 KB on 10-23 per pie-js-size-budget-re-record-or-trim, so our own core is now ~158 KB raw.

## 3. Alternatives
| | gives | costs / risks | size (min/gz) | touch & mobile | licence |
|---|---|---|---|---|---|
| **Fabric full** (v6) | objects, controls, Textbox editing + IME, ActiveSelection, clipPath, image filters, toSVG + SVG import | two sources of truth (Fabric objects vs log-derived PieObjects) or rebuild Fabric objects per replay; controls drawn on canvas = not focusable, breaks our a11y overlay (focusable body, announcements); retina-scaling memory already bit us; no undo | 316 KB / 94 KB (measured) | v6 has no pinch/rotate object gestures (I believe dropped); upper+lower canvas x dpr | MIT |
| **Konva** | scene graph, Transformer (anchors, rotationSnaps, keepRatio), hit canvas incl. thin strokes, filters via cache(), pixelRatio | no SVG export at all (we ship vector SVG + font embedding work); text editing = textarea overlay, which we already have; one canvas per Layer | ~150 KB / ~45 KB | good pointer/touch events; pinch is DIY | MIT |
| **PixiJS v8** | GPU compositing, GPU filters, thousands of sprites | WebGL/WebGPU: mobile max texture size (often 4096) vs 40 MP photos -> tiling; context loss; no controls, no SVG; text is weak; wrong tool for an editor of a few dozen objects | ~100-150 KB gz | fast, but memory/texture limits are the mobile risk | MIT |
| **Paper.js** | best vector maths: geometric hitTest with tolerance, path simplify/smooth, boolean ops, SVG in/out | no controls, weak raster, no wrapping text, slow release line (0.12.x for years); global-scope design | ~65-70 KB gz | no gesture layer | MIT |
| others | Leafer (MIT, active, editor plugin) - less known outside CN; tldraw SDK - not MIT for production; Polotno (Konva) / Pintura / img.ly - commercial editors; Filerobot (MIT, Konva, React-only) | | | | |
Migration now, for any of them: rewrite the compositor and the 3.2 k lines of type renderers to engine nodes, re-cut the plugin contract
(`PieObjectType.render(ctx)` -> engine node factories; PIE_PLUGIN_API major), re-prove every golden/e2e test, and keep the log as the
truth with an engine-view sync layer. Rough cost: 3-6 weeks of rooms, with regression risk in exactly the areas that are now green
(selection, groups, masks-in-progress, export at source size, 2-resolution replay).

## 4. Verdict
**Stay on the own engine; drop Fabric as proposed. Confidence: high (~80%) on staying, medium-high (~75%) on dropping Fabric now.**
- The product's core is a log-first, two-resolution, plugin-rendered document; every engine would sit beside it as a second model.
  What an engine replaces is ~15-20% of the code and a minority of the churn; rework is concentrated in UI that no engine supplies.
- The one strong case for an engine was Fabric's object layer in September, before s05-s18. That window is closed: the own tier,
  controls, hit-tests and SVG writer exist and are tested; the a11y DOM overlay is something canvas-drawn controls would take away.
- Fabric earns nothing today and costs ~94 KB gzip of every embed plus the retina/setDimensions/dispose friction.
- Hybrid, narrowly: no scene-graph engine, but small focused libraries are fair where the maths is hard and isolated (e.g. path
  boolean ops for masks/polygons, an SVG path parser for SVG import), judged per task, behind the plugin boundary.
- What would change the verdict: a requirement for SVG **import** into editable objects at Fabric's fidelity, or hundreds of objects
  per document on low-end phones (then a GPU compositor for display only, not a scene graph).

## 5. Next 3 steps
1. Fix drop-fabric's acceptance before dispatch: its "pie-core.js under 80 KB raw" target is from the 09-10 build (394.8 - 316 = ~79 KB
   own code); own core is now ~158 KB raw. Set the target from a fresh build (Fabric-free core minus 316 KB), add retiring the Fabric
   workarounds (display-resolution.ts setDimensions fight, export.ts:319 destroy, `blobToFabricImage` rename, fabric-smoke test,
   `@types/jsdom`), and an own `toSVG` for the zero-object case. Ship as the 0.1.0 major with pie-js-split-core-types.
2. Record the decision as a short ADR in pie-js docs: "own Canvas-2D engine; the log is the truth; no scene-graph dependency;
   criteria for adding a focused library". The history has none, which is why this question had to be reconstructed.
3. Prove the own engine where it is least proven - mobile: a memory/paint budget test in a VM 105 slot (max backing-store MP at dpr
   2.625, composite allocations per pointermove, 100-stroke document), then let masks/text-styles/touch-gestures epics reuse it.
