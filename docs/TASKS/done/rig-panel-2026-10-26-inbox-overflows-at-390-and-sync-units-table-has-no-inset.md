---
id: rig-panel-2026-10-26-inbox-overflows-at-390-and-sync-units-table-has-no-inset
project: free-llm-studio
status: done
resolved_on: 2026-10-26
evidence:
  - "rig/slot-test <slot> --panel-smoke after ship e437207a (2026-10-26): /inbox@390 ul > li > span right edge 430 > 390 (horizontal overflow 40px), dark and light"
  - "/sync@1440 and @390: layout rule 3 - div#units.scrollx > table.rt (and its tr at 390) on its parent's own surface with no inset"
acceptance: "rig/slot-test <slot> --panel-smoke reports 0 findings on /inbox and /sync at 1440 and 390 in both themes"
---

# The inbox overflows at 390 px and the sync units table has no inset

Found by the post-ship panel smoke. The inbox span may be a card reason line that does not wrap (the merge card gained
the "why this project does not auto-merge" text in e437207a): find which span, make long reason text wrap. The /sync
units table needs the inset the layout lint asks for (rig/panel-layout-lint.js rule 3).

**Done 2026-10-26:** 0752476e (.pcard li wraps long words; #units gets a gap inside its scroller). Live panel-smoke after the ship: 0 findings.
