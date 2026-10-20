---
id: rig-repo-2026-09-27-the-card-hygiene-key-has-no-panel-renderer
project: free-llm
source: owner
severity: moderate
evidence:
  - "rig-bridge-2026-09-27-a-branch-carries-junk-and-nobody-checks (docs/TASKS/done/), its own closing
    note: 'What the panel needs (not touched here - another agent was editing review-server/panel.js at
    the same time): the card JSON at /api/card?cid=<id> now carries a hygiene key -
    {\"ok\": bool, \"line\": \"<summary>\", \"items\": [{\"project\", \"path\", \"kind\", \"what\"}, ...]}
    ... A section \"сміття в гілці\" can read this directly ... the panel only needs to display it, not
    gate anything itself.'"
  - "Confirmed on origin/main: bridge.py's hygiene_card_publish() (line ~10327) writes exactly that shape
    into every ended room's card; review-server's loadCard() (review-panel/panel.js is loaded first,
    review-server's own inline <script> second) had no `c.hygiene` read anywhere before this task."
  - "merge_allowed() (bridge.py) already folds hygiene_gate()'s answer into facts.gate.open/why - the
    merge button's own guard is backend-only today (no per-button client-side disable anywhere in this
    file for gate/verdict/run either), so a hygiene block that reads `false` already refuses a merge
    attempt with the same reason surfacing through cGate's text and the /api/decide toast."
acceptance: "the card renders a 'сміття в гілці' section grouping card.hygiene.items by kind, with a uk
  and en label for each kind bridge.py actually emits (junk, binary, mass_delete, root_file); a merge
  attempt while hygiene.ok is false is refused the same way a red run or a rejected review already is (no
  new client-side gate needed, since merge_allowed() already folds hygiene_gate() into facts.gate); a
  tier-1 (panel.js pure function) or tier-2 (fixture card round-trip) test proves it."
generated_by: owner
proposed_on: 2026-09-27
---

# The card's hygiene key has no panel renderer

`hygiene_card_publish()` (bridge.py) has written `card.hygiene = {ok, line, items}` onto every ended
room's card since 04ee8c0 (archive: «feat: every room ending runs a deterministic hygiene check on its…»), and `/api/card` already forwards it unchanged - but nothing on the review
page ever read it. The section review.css's own card renderer promises ("сміття в гілці") never
existed.

## What changed

- `devtools-stacks/review-panel/panel.js`: a new shared, pure `hygieneGroups(items)` (with
  `HYGIENE_KIND_ORDER = ["junk", "binary", "mass_delete", "root_file"]`, the exact four kinds
  `hygiene_scan_project()` ever emits - `junk` already covers both "matches the fixed junk set" and
  "the base's own .gitignore already ignores it", per that function's own docstring) - grouping and
  ordering logic the review page's card renderer uses, factored out so a node test can prove it without
  a browser.
- `devtools-stacks/host-scripts/review-server`: `loadCard()` renders a new section right after
  `cSmells`, styled `err` when `hygiene.ok` is false (the same visual language `pill.err`/severity
  badges already use for a failed condition); new i18n keys `cHygiene`/`hyg_junk`/`hyg_binary`/
  `hyg_mass_delete`/`hyg_root_file` in both languages, in review-server's own card-page dictionary
  (separate from panel.js's DICT).
- No merge-button change: `card_actions()`/`merge_allowed()` (bridge.py, out of scope - "do not edit
  bridge.py") already gate the merge button through `facts.gate.open`/`why`, which already includes
  `hygiene_gate()`'s answer (`merge_allowed()`, cd8d0f8 (archive: «fix: an unmeasured hygiene check must not block a merge the gate…»)). A hygiene failure therefore already refuses a
  merge attempt server-side with its own reason surfacing through the existing `cGate` line and the
  `/api/decide` toast, the same as every other failed condition on this page - nothing new needed here.

## Tests

- `tests/js/panel.test.mjs`: four new cases for `hygieneGroups()`/`HYGIENE_KIND_ORDER` - fixed display
  order over first-seen order, an unknown future kind still rendering (sorted after the known ones), no
  items producing no groups, and the exact kind list. `node --test tests/js/panel.test.mjs
  tests/js/panel_prefix.test.mjs`: 25/25 pass.
- `tests/tier2/test_review_server_api.py`: a fixture card (`_write_card(..., hygiene={...})`) proves
  `/api/card` hands the `hygiene` key back byte-for-byte. `pytest tests/tier2`: 18/18 pass.

## Outcome (2026-09-27)

Acceptance met: the section renders, grouped by kind with a uk/en label each, and both new tests pass
(node 25/25, tier-2 18/18) alongside the rest of the suite (tier-1 786/786, tier-3 15/15 + 1 skip).
Deployed to 109 together with the other `review-server`/`panel.js` changes of this same session (parity
checked before and after: `panel.js` `00e2554c…` -> `12e97d97…`, `review-server` `e3bd9e14…` ->
`ad6941ed…`), `review-server.service` restarted, `/` and `/dash` both answer 200, tier-4 live smoke
(`rig/panel-smoke`) 0 findings. See
`docs/TASKS/done/rig-repo-2026-09-27-rig-code-falls-back-to-this-rigs-addresses.md` for the full
per-host deployment record - both changes shipped in the same install.
