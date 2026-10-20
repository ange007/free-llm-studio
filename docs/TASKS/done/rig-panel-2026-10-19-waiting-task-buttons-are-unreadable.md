---
id: rig-panel-2026-10-19-waiting-task-buttons-are-unreadable
project: free-llm
source: tier3
severity: minor
priority: P3
estimate_h: 0.2
depends_on: []
evidence:
  - "2026-10-19, first tier 3 run on CT 109 (`rig/slot-test t3 --tier3 tests/tier3/test_projects_page.py`): six cases of test_projects_has_no_sideways_scroll_no_low_contrast_and_big_enough_controls: text under WCAG AA: '3.21 12.5px «запустити» BUTTON.btn', '3.21 «редагувати»' (light), 4.35 (dark)."
acceptance: "A task row's run/edit buttons stay at AA contrast while a room works the task (they are disabled then)."
generated_by: operator
proposed_on: 2026-10-19
---

# The run and edit buttons of a task a room works are half transparent

`taskctl.js` draws `.tbtns` buttons disabled while a room works the task (`off_working`). `.btn:disabled{opacity:.5}` left the label at 3.21:1 (light)
and 4.35:1 (dark). A card's own waiting button (`.pcard .btn:disabled`) already used the dim ink with a dashed border instead.

## Outcome (2026-10-19, branch feat/slot-test-tier3)

`panel.css`: `.tbtns .btn:disabled{opacity:1;background:transparent;color:var(--dim);border:1px dashed var(--line)}`. Proven by the six tier 3 cases above.
