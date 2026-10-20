---
id: rig-panel-2026-10-19-the-priority-box-on-a-project-is-under-a-thumb
project: free-llm
source: tier3
severity: minor
priority: P3
estimate_h: 0.2
depends_on: []
evidence:
  - "2026-10-19, tier 3 on CT 109: test_projects_has_no_sideways_scroll_no_low_contrast_and_big_enough_controls[p390-*, p360-*] failed with 'controls under 44px: 70x30 INPUT' x6 (one per project): the per-project priority box added by 4eea9d7c (archive: «Add a per-project development priority: settings field, dispatcher…»)."
acceptance: "On a phone every control of a project's automation fold is at least 44 px tall."
generated_by: operator
proposed_on: 2026-10-19
---

# The per-project priority box is 70x30 on a phone

`.pset input[type=number]` had `padding:4px 8px` and no minimum height; the page's other controls are 44 px on a phone.

## Outcome (2026-10-19, branch feat/slot-test-tier3)

`pages/projects.html`: `@media (pointer:coarse),(max-width:720px){.pset input[type=number],.pset select{min-height:44px}}`. The four phone cases pass.
