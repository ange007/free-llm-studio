---
id: pie-js-touch-object-gestures
project: components/pie-js
source: review
severity: minor
depends_on: []
evidence:
  - "docs/ARCHITECTURE-2026-09-29.md 6.4: 'Touch: pinch-to-resize and two-finger rotate of a selected object - later'; packages/element/src/pie-editor/view.ts handles pinch for the VIEW only; selection-overlay.ts resizes through the 8 handles, which on a phone are small targets next to the object's own body"
  - "live demo 2026-10-22 at 390x844: a created text's resize handles are ~10 px squares (screenshot piejs-mobile-text-added.png); there is no gesture that scales the object itself"
acceptance: "With one object selected, a two-finger pinch over it scales it (aspect kept) and a two-finger twist rotates it, previewed live and committed as ONE object.set on release; a pinch that starts outside the selection still zooms the view; handles on the touch layout are at least 24 px with a 44 px hit area; mobile-project e2e drives a synthetic two-finger gesture and asserts the object's box grew and the history has one new step."
generated_by: review
proposed_on: 2026-10-22
priority: P3
estimate_h: 6
---

# Pinch to resize and twist to rotate the selected object on touch

Phones resize objects with two fingers, not with 10 px corner handles. Add the gesture on the selected object, keeping the view pinch outside it.
