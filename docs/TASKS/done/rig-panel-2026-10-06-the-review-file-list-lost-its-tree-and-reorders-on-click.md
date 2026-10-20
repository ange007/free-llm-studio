# The review file list lost its tree view, and a clicked file jumps to the top

Owner, 2026-10-06, on the task page's "Зміни" section (pie-js-13, 5 files):
- the files can no longer be seen as a tree;
- clicking a file moves it to the top of the list instead of leaving it where it was.

The tree was there before. The standalone review page, `pages/review.html` before e636a05 (archive: «wip: the task page with its Review section»), had a «дерево / списком» toggle: `#btn-tree`, `toggleTree()`, `.scroll.tree #files`, strings `tree`/`flat`. It also had folder collapse and a quiet group for mode/noop files (rig-panel-61, 66a0582 (archive: «rig-panel-61: tree collapse and a quiet group for mode/noop files»)). The task page's Review section replaced that page in e636a05 and 85a35f5 (archive: «panel: the task page with its Review section (slice 4): /task…»). It deleted the page and did not carry the tree or the collapse over. The reordering is new and was never intended.

## Acceptance
- The file list in the task page's Review section has the «дерево / списком» toggle again.
  - The tree groups by folder. Folders collapse, a single-child chain collapses into one row (`packages/core/src`), and mode/noop files sit in the quiet group.
  - The choice is remembered, as before.
  - Ported from the old page, `git show e636a05^:devtools-stacks/review-panel/pages/review.html` (archive: «wip: the task page with its Review section»), as ONE shared component in `review.js`. No second copy.
- Clicking a file selects it and scrolls its diff into view. The list order never changes. The selected row is highlighted in place.
- Each file row keeps its counts (+/-, знахідок N), and so does a folder row (summed).
- Tier 3 at 1440, 390 and 360, light and dark: toggle, collapse, a click keeps the order, no sideways scroll, 44 px rows on a phone.

## Closed 2026-10-11

Built by a6b8b937 (archive: «panel: the lane setting per price class, real-unit quotas, spent/held…»): review.js has the 'дерево / списком' toggle (rv_tree / rv_flat) and the quiet group for mode/noop files (rv_mark_mode / rv_mark_noop) in the task page's Review section.
