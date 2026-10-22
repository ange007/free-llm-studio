---
id: pie-js-pdf-export
project: components/pie-js
source: review
severity: major
depends_on: [pie-js-export-scale-transparency-filename]
evidence:
  - "packages/core/src/types.ts:843 `format: 'jpeg' | 'png' | 'webp' | 'svg'` - no PDF; `grep -rni pdf packages/*/src` matches one comment"
  - "packs/frames/print.pack.json ships print bleed/safe guides (plugin-frames), so the print use case is already half-acknowledged, but the only print-ready output is a PNG"
  - "the SVG writer (packages/core/src/objects/svg.ts) already produces vector text, shapes, strokes and stickers, which is the input a PDF needs"
acceptance: "`format: 'pdf'` exports one page at the document's size in points (`dpi` option, default 300: a 2480x3508 document becomes A4) with the raster base embedded as JPEG/PNG and objects drawn as vectors (text as glyph outlines or embedded TrueType subset), via an optional peer dependency (pdf-lib or jsPDF) loaded lazily so the core bundle does not grow; the dialog offers PDF with a DPI field; unit test parses the PDF bytes and asserts page size and that the text is selectable (a /Font resource exists); the size budget records the lazy chunk."
generated_by: review
proposed_on: 2026-10-22
priority: P2
estimate_h: 10
---

# PDF export for press releases and print

Press releases, one-page flyers and print banners end as PDF. The vector SVG writer exists; add a PDF target over an optional, lazily-loaded PDF library with DPI-based page sizing.
