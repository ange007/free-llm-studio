---
id: rig-panel-2026-10-22-one-layout-and-token-system-for-every-page
project: free-llm
source: review
severity: major
status: done
resolved_on: 2026-10-22
outcome: "Tokens in panel.css (spacing, type, containers, radius, control height, surfaces and a 3:1 control border per theme); one `main` rule, a page sets only `--w`; review rows 1-14, 16-21 and 27 done, 9 and 15 partly (task page keeps its hero card; `how it works` is still per field). tests/test_panel_tokens_2026_10_22.py plus tier 3 green on CT 109. INSTALL PENDING (not shipped): the operator compares live before/after screenshots (desk+mob, light+dark) after the ship, as the acceptance says."
evidence:
  - "docs/research/2026-10-22-panel-design-review.md: an independent design review of 99 live screenshots (desk/mob, light/dark). 33 findings, 8 of them P1.
    The owner saw the same: content not centred, no padding between some blocks, weak separation, contrast."
  - "Checked by the operator: `panel.css:38` main has no margin:auto and the pages override its width (880/980/1000/1560px);
    `panel.css:84-85` gives checkboxes `min-width:220px` (desk-light-settings-4: a box 110px from its label, a label wrapped into the next column);
    `details.fold` has no margin (desk-light-home-1); `dash.html:548` an inline badge of #fff on #ff9aa2 (2.02:1)."
  - "Root cause: each page sets its own width, padding and sizes; there are 15 font sizes, 25 spacing values, 11 radii, and one `--line` serves both
    decorative dividers and control borders (1.18-1.31:1 where WCAG 1.4.11 asks 3:1)."
acceptance: "one token set in panel.css (spacing, type, containers, radius, control height, surfaces/borders per theme as in section 3 of the review) and every
  page reads it: no page sets main's max-width or padding, only `--w`; the P1 findings 1-8 fixed; the tier 3 suite green; a test reads the CSS and fails on a new
  font-size or spacing literal outside the token set (allow-list for what must stay); before/after screenshots of every page (desk+mob, light+dark) from the
  live panel after the ship, compared by the operator."
generated_by: review
proposed_on: 2026-10-22
priority: P1
estimate_h: 10
---

# One layout and token system for every panel page

See docs/research/2026-10-22-panel-design-review.md. Fix the cause (tokens and one `main`), then the P1 spots; the P2/P3 rows of the review follow as
the same change touches them, the rest stays listed there.
