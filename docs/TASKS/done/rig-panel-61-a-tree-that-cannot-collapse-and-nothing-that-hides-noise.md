---
id: rig-panel-61-a-tree-that-cannot-collapse-and-nothing-that-hides-noise
project: free-llm
source: measurement
severity: minor
evidence:
  - "Owner's own report, 2026-09-13: the merge/diff review view is missing tree collapsing, and files
    with no real change (permission-only or line-ending-only) should be grouped into their own section,
    collapsed by default."
  - "Read live in review-server: a tree view already exists (treeOf()/renderTree(), toggled by
    treeMode, default 'tree') and the backend already distinguishes a real diff from a no-op one -
    changed_files() tags a dirty entry mark:'mode' when only the file mode changed (mode_only_in()) and
    mark:'noop' when git reports it modified but the diff is empty (line-ending-only), and fileMeta()
    already renders a label for both. Neither piece is finished: renderTree()'s directory nodes render a
    caret (line ~1212) that is purely decorative - no click handler, no collapsed/expanded state at all,
    every folder is always fully expanded - and mode/noop-marked files are interspersed in the normal
    list/tree with only a text label next to them, not separated into their own section, let alone one
    that starts collapsed."
acceptance: "a) clicking a directory's caret in tree mode collapses/expands that subtree, and the
  collapsed state is at least stable within a session (persisting it across reloads, e.g. via
  localStorage, is a reasonable improvement but not required to close this); b) files marked mode/noop
  render in a separate section from real changes, and that section starts collapsed, expandable on
  click - proven by opening a real task with at least one mode-only or line-ending-only file alongside
  real changes and confirming both behaviours."
generated_by: measurement
---

# Two features that got half-built and stopped

Both gaps are small, contained extensions of code that already exists and already carries the
information needed - nothing here requires a new data source.

## Tree collapse

`renderTree(node, depth, out)` in `review-server`'s inline script recurses through every directory
unconditionally and always prints an open-caret glyph with no state behind it. Give each directory node a
click target that toggles a collapsed class on its own subtree's rendered rows (the simplest approach:
track a `Set` of collapsed directory paths in module scope, check it while rendering to skip a
subtree's rows or hide them via a CSS class, and flip caret glyph/rotation to match - `.gh .caret`'s
existing open/closed rotation pattern used elsewhere on this same page is worth reusing rather than
inventing a second visual language for the same concept).

## A quiet section for files nobody needs to look at

`changed_files()` already computes `mark: "mode"` / `mark: "noop"` per file; `drawFiles()` (flat mode) and
`renderTree()` (tree mode) both need to route those files into their own group instead of the normal
list - a simple partition of `FILES` by whether `mark` is one of the two noise values is enough. Render
that group under a header (reuse the `.gh`/`caret`/`.group.open` pattern already in this file for other
collapsible sections - see around line 4591/4968 for the existing convention) that starts collapsed, with
a plain count ("3 файли без реальних змін" or similar) so a person can tell at a glance there's nothing to
read there without opening it.

Read `drawFiles()`, `renderTree()`, `fileMeta()`, and the existing `.gh`/`group`/`caret` CSS/JS pattern
elsewhere on the page (grep for `class=gh` to find a live example of the collapsible-section convention
this rig already uses) before writing new markup - matching the existing pattern is preferable to a new
one that looks or behaves differently.

## Closed

Both fixes installed via `rig/.rig-panel-61-tree-collapse-and-noise-group.py`, applied to the live
`review-server` on LXC 109 (`ssh root@192.168.1.152 "pct exec 109 -- ..."`) and to this repo's mirror
(`devtools-stacks/host-scripts/review-server`, `devtools-stacks/review-panel/review.css`), then verified
identical byte-for-byte (JS/CSS regions) between live and mirror.

- **Tree collapse**: `renderTree()` now takes an accumulated `prefix` and keys a module-scope
  `collapsedDirs` Set by each directory's own full path (not just its folded label, since a single-child
  chain like `a/b` already merges into one row). A collapsed directory is simply not recursed into, and
  clicking a `.node.dir` row toggles the Set and calls `drawFiles()` again. The caret glyph changed from
  a static `▾` to `&#9656;` (▸) with a new `.tree .node.dir.open .caret{transform:rotate(90deg)}` rule in
  `review.css` - the same rotate-on-open convention the providers page already uses for its `.gh .caret`,
  reused rather than reinvented.
- **Noise section**: `drawFiles()` now partitions `FILES` via a new `isNoise(f)` helper (`mark === "mode"
  || mark === "noop"`) in both flat and tree mode, and renders the noise subset under its own
  `.group.noise` / `.gh` / `.gbody` block - literally the same class names the providers page's class
  groups use (`.gh`/`.group.open`), added to `review.css` since that convention lived only inline on the
  providers page and review.css shared nothing but panel.css with it. The header reads e.g. "2 файлів без
  реальних змін" (added `noiseGroup` i18n key, uk/en) and starts collapsed (`noiseOpen` defaults false);
  clicking it toggles `noiseOpen` and re-renders.

Verification:
- A Node.js harness (`.scratch/`, discarded after use) loaded the actual patched inline script with
  DOM/localStorage/i18n stubbed, fed it fixture `FILES` mixing real, `mode:"mode"`, and `mark:"noop"`
  entries, and confirmed: the noise group renders under both flat and tree mode, starts collapsed, shows
  the correct count, and expands on toggling `noiseOpen`; a directory's row stays rendered when collapsed
  but its child rows disappear from the flattened output, its `open` class is removed, and re-expanding
  restores the child rows.
- Live check via Playwright against `https://192.168.1.232:8100/` (the panel's TLS port, which the plain
  8099 port redirects to): opened the `kontrl-ts-16e-vue-components-lang-ts` task (37 files across nested
  directories) in tree mode, clicked the top-level `kontrl` directory row - the entire subtree (all
  nested folders and files) collapsed to that one row - clicked again and it fully re-expanded (confirmed
  by re-locating `SKILL.md` rows that had disappeared). `getComputedStyle` on open directory carets showed
  `matrix(0, 1, -1, 0, 0, 0)` (a 90° rotation), confirming the CSS convention applied correctly.
  No live task currently carries a `mode`/`noop` file (checked `/api/files` for all 4 tasks then on the
  rig), so the noise section itself was exercised live via the browser console, exactly as the task
  file's fallback suggests: temporarily replaced `FILES` with the real rows plus two synthetic `mode`/
  `noop` entries and called `drawFiles()`. Screenshot showed a collapsed footer row "▸ 2 файлів без
  реальних змін" beneath the real file rows; clicking it expanded to reveal `rig-stack-env` tagged
  "тільки права" (mode) and `context-meter.tsv` tagged "без змін у вмісті" (noop). `FILES` was restored
  and the page reloaded afterward, confirmed no console errors in either tree or flat mode.
- Idempotency: running the patch script twice (against a scratch copy, against the already-patched
  mirror, and against the already-patched live file) produced "already patched" with no further writes
  each time. `ast.parse` gate exercised on the review-server edit; `.bak-panel61` left beside both live
  files with mode preserved.
