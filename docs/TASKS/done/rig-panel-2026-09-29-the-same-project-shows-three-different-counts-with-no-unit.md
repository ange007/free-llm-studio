---
id: rig-panel-2026-09-29-the-same-project-shows-three-different-counts-with-no-unit
project: free-llm
source: measurement
severity: moderate
evidence:
  - "Live, 2026-09-29, same project (`components/pie-js`) read on three pages within the same session:
    review list ('/') group header 'components/pie-js 6' (branches currently in review); /tasks group
    header 'components/pie-js 10' (open docs/TASKS files); /dash Головне tab, Кімнати block
    'components/pie-js 13 · 2 можна зливати · 2 рев'ю не прийняло після 2 кіл · 1 рев'ю просить правки
    · 3 чекає рев'ю · 1 інше' (canvas rooms currently held). Three different, individually correct
    numbers for one project name, none labelled with what it counts."
  - "None of the three headers states a unit inline (no '6 гілок', '10 задач', '13 кімнат') - the
    number's meaning is implicit from which page happens to be open."
  - "This is distinct from the /tasks open/closed grouping problem (a separate task): here the same
    label appears once per page, not twice on one page - the confusion is cross-page, not within-page."
acceptance: "on each of the three pages (review list, /tasks, /dash Кімнати), a project's count is
  followed by an inline unit word or short phrase distinguishing 'branches in review' / 'open task
  files' / 'canvas rooms' (exact wording at the implementer's discretion, consistent with the panel's
  existing terse style) - proven by rig/panel-smoke or a tier-3 test asserting each of the three
  headers' text matches a pattern containing both the count and its unit, for the same project on all
  three pages in one run."
generated_by: measurement
proposed_on: 2026-09-29
---

# The same project shows three different counts, with no unit on any of them

An operator watching one project across the panel's three main pages sees three different small
integers next to its name, with nothing on any of them saying what is being counted. All three numbers
are correct - they count different things (branches under review, open task files, canvas rooms held) -
but nothing on the page says so, so the only way to know is to already know the rig's internal model.

## What changes

Add a short unit word or phrase next to each project-count header, specific to what that page counts:
- review list ('/'): branches in review.
- `/tasks`: open task files.
- `/dash` Кімнати block: canvas rooms held.

This is a labelling fix, not a data change - every number already exists and is already correct.

## Out of scope

Unifying the three counts into one metric, or adding a fourth "canonical" count somewhere. The three
numbers are legitimately different views of the same project and should stay that way; only their
labels are missing.

## Outcome (2026-09-29)

Acceptance met. Each of the three headers now carries an inline unit next to its count:
- review list (`/`): "у рев'ю" / "in review".
- `/tasks`: "відкритих задач" / "open tasks".
- `/dash` Кімнати block: "кімнат" / "rooms".

No data changed - every number already existed and was already correct; only the label was missing.

Installed via the idempotent
`rig/.rig-panel-2026-09-29-the-same-project-shows-three-different-counts-with-no-unit.py`
(review-server), applied on top of another agent's already-live, uncommitted, disjoint change (see the
`nested-clickable-rows` task's Outcome for the full parity note - same install, same host, same
session). Three new tier-3 tests (one per page) each proven failing against the pre-fix code (bare
digit, no unit word anywhere in the header text) and passing after.

Live proof, same project (`components/pie-js`), same session, `https://192.168.1.232:8100`, after
install - the exact three numbers the audit itself measured (6/10/13), now each labelled:
- review list: `"components/pie-js 6 у рев'ю · ..."`
- `/tasks`: `"components/pie-js\n10 відкритих задач"`
- `/dash` Кімнати: `"components/pie-js 13 кімнат · ..."`

Screenshots in this task's evidence folder (`after-review-desktop.png`, `after-tasks-desktop.png`,
`after-dash-desktop.png`, against the audit's own `01-review-desktop.png` / `08-tasks-desktop.png` /
`12-dash-main-desktop.png` carried over as `before-*`). `rig/panel-smoke`: 0 findings. `rig/run-tests`
tier 2+3 green (see the sibling task's Outcome for the combined-run flakiness note and the Linux run:
1273 passed, 1 pre-existing unrelated failure).

Commit: see the shared commit for all four 2026-09-29 UX-audit tasks (message starts "fix: the
panel's nav works on a phone...").
