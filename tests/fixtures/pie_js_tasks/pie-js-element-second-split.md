---
id: pie-js-element-second-split
project: components/pie-js
source: review
severity: major
depends_on:
  - "pie-js-blank-document-and-size-presets"
  - "pie-js-object-groups"
evidence:
  - "packages/element/src/pie-editor.ts is 2918 lines; docs/ARCHITECTURE-2026-09-29.md section 2.7 set the target 'surface + composition (target < 900 lines)'. Measured over time with `git show <sha>:packages/element/src/pie-editor.ts | wc -l`: 4984 (a51bcac, 09-10) -> 2938 (7b84692, 09-16 split) -> 2349 (711797f, 10-11, after s03/s04) -> 2908 (a2d54e3, 10-14) -> 2918 today: the owner's UX burst of 10-11..10-13 regrew it by 570 lines"
  - "`git log --since=2026-08-22 --name-only` counts: pie-editor.ts touched by 63 commits, styles.ts 59, i18n.ts 39, tool-panel.ts 34 - the four most-churned files of the repository are all in the element"
  - "collaborators reach 98 distinct `host.*` members (`grep -rhoE 'host\\.[a-zA-Z]+' packages/element/src/pie-editor/*.ts | sort -u | wc -l`) through 14 `extends EditorHost` interfaces; six modules (export-dialog.ts, export.ts, focus.ts, layers.ts, layout.ts, phone.ts) still import the whole `PieEditor` class instead of a host interface"
  - "pie-editor.ts:2460-2620: fifteen `op*`/`*Operation` methods (toggleOps, opEntries, renderOps, opButton, selectOperation, loadOperationParams, paintPick, toggleOperation, travelTo, removeOperation, moveOperation, reanchor, replayOperations, focusOp) are thin wrappers around pie-editor/layers.ts free functions - two halves of one History panel split across two files"
  - "packages/element/src/pie-editor/styles.ts is 1635 lines in one template string (one file for every component's CSS)"
acceptance: "pie-editor.ts is under 1200 lines and holds only lifecycle, attributes, events and composition; the History panel (layers.ts + the fifteen element methods) is one controller class with its own host interface; no module under pie-editor/ imports the `PieEditor` class (a boundary unit test fails if one does, the same pattern as the plugins' boundary.test.ts); styles.ts is split per controller (rail, panel, sheet, selection, layers, bar) and concatenated by one module; unit and desktop e2e counts are unchanged."
generated_by: review
proposed_on: 2026-10-22
priority: P2
estimate_h: 24
---

# Second split of the element: back under the architecture's line count, collaborators on narrow hosts

pie-js-16 and pie-js-24 s03/s04 split the element once; the October UX work (action bar, quick props, phone sheet, drawer, toast, context menu) landed most of its glue back into `pie-editor.ts`, which is now 3x the architecture's target and the most-churned file of the repository. Finish the controller model: one class per panel, each on a host interface it owns, and the element as composition only.
