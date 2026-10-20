---
id: rig-panel-2026-09-29-icon-only-buttons-have-no-accessible-label
project: free-llm
source: measurement
severity: minor
evidence:
  - "Live, 2026-09-29, https://192.168.1.232:8100/tasks, 1440x900: every closed-task row carries a
    small button whose entire accessible name, per the Playwright accessibility snapshot, is the single
    glyph '?' (e.g. `generic \"?\" [ref=f2e197]` next to 'pie-js-02-refactor-to-modern-library', and
    nine more identical matches across the closed-task list in the same page)."
  - "No `title`/`aria-label` text was exposed by any of the ten+ matches found via accessibility-tree
    search - a screen reader or a user relying on the accessibility tree has no way to know what the
    control does without first activating it."
acceptance: "every icon-only button on /tasks (the '?' markers on closed-task rows, and any other
  icon-only control found on the same audit pass) exposes a non-empty, descriptive accessible name
  (title or aria-label) distinct from the bare icon glyph - proven by a tier-3 test asserting no button
  on the page has an accessible name matching only punctuation/symbol characters."
generated_by: measurement
proposed_on: 2026-09-29
---

# Icon-only buttons have no accessible label

Closed tasks on `/tasks` each carry a small "?" button next to their title. Its accessible name, as
exposed to the browser's accessibility tree, is the bare glyph "?" - no title, no aria-label, nothing
that says what clicking it does. A sighted user might learn its purpose by trial; a screen-reader user
or anyone relying on the accessibility tree gets no information at all.

## What changes

Add a descriptive `title`/`aria-label` to this control (and audit for the same pattern on any other
icon-only button found while fixing it - the fix is mechanical once the first one is found and named).

## Out of scope

Changing what the button does or how it looks visually - this is strictly a missing-label fix.

## Closed 2026-10-13 (triage): obsolete

Reason: `/tasks` page no longer exists (PAGE_PATHS has no /tasks)
