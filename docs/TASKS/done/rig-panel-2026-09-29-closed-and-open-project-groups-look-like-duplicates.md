---
id: rig-panel-2026-09-29-closed-and-open-project-groups-look-like-duplicates
project: free-llm
source: measurement
severity: moderate
evidence:
  - "Live, 2026-09-29, https://192.168.1.232:8100/tasks, 1440x900: the page renders seven open-project
    group rows (components/pie-js 10, components/poster-gen 1, free-llm 3, kontrl 4, libs/@foundation 5,
    libs/php-foundation 1, vicus 5), immediately followed - same row style, same indent, no heading or
    divider between them - by eleven more project rows, each reading only '<project> Закриті (N)'
    (components/JQueryFormStyler-Modern Закриті (1), components/jQuery.myData Закриті (1),
    components/pie-js Закриті (14), components/vue-block-builder Закриті (6),
    components/vue-edit-form-inputs Закриті (6), components/vue-image-crop Закриті (1), free-llm Закриті
    (20), kontrl Закриті (20), libs/@foundation Закриті (14), libs/php-foundation Закриті (2), vicus
    Закриті (20)). Screenshot: docs/TASKS/evidence/rig-panel-2026-09-29-ux-audit/08-tasks-desktop.png."
  - "`components/pie-js` appears twice in the same flat list, four rows apart: once as '10' (open) and
    once as 'Закриті (14)' (closed) - a project name repeated in a list that has no section boundary
    reads, at a glance, like a rendering duplicate rather than two intentionally different groups."
  - "The only distinguishing text is the word 'Закриті' inside the smaller, dimmer count badge - there
    is no page-level heading (e.g. a 'Закриті задачі' section title) anywhere between the two halves of
    the list."
acceptance: "on /tasks, a single visible section heading or divider (e.g. 'Закриті' as an `<h3>` or
  equivalent) separates every closed-project row from the open-project rows above it, so the two groups
  are visually distinguishable without reading each row's badge text - proven by rig/panel-smoke or a
  tier-3 test asserting a heading element with 'закрит' (case-insensitive) text appears before the first
  '*Закриті (' row and after the last open-project row."
generated_by: measurement
proposed_on: 2026-09-29
---

# Closed and open project groups look like duplicates on /tasks

`/tasks` lists every project twice when it has both open and closed work: once in an "open" section
(full status breakdown) and once in an unlabelled tail of "Закриті (N)" rows, styled identically to the
open rows, with no heading or divider marking where "open" ends and "closed" begins. A project with a
long history (e.g. `vicus`, closed: 56) appears once near the top and once again near the bottom, and
the only way to tell the two rows apart is to read the small "Закриті" word inside the count badge.

The page's own intro text says "Закриті задачі - у згорнутій групі нижче" (closed tasks are in a
collapsed group below), which describes the intent correctly - it just is not what the rendered page
shows: there is no single collapsed group, only a second, unlabelled pass over the same project list.

## What changes

Add one visible heading (or equivalent divider) before the first closed-project row, so the list reads
as two sections - "Projects" then "Закриті" - rather than one list that happens to repeat itself. No
change to what data is shown or how a closed group expands; this is a heading/grouping fix.

## Out of scope

Merging the open and closed rows for the same project into a single expandable row (that would be a
larger IA change and is not what this finding is about - the two groups can stay separate lists, they
just need a boundary between them).

## Outcome (2026-09-29)

Acceptance met. One `<h3 class=closedHeading>` (text "Закриті задачі" / "Closed tasks"), rendered once
before the first closed-project row, only when at least one exists - no per-project repetition, no
change to what data is shown or how a closed group expands.

Installed via the idempotent
`rig/.rig-panel-2026-09-29-closed-and-open-project-groups-look-like-duplicates.py` (review-server),
applied on top of another agent's already-live, uncommitted, disjoint change (see the sibling
`nested-clickable-rows` task's Outcome for the full parity note - same install, same host, same
session). Post-install assertion and a new tier-3 test
(`test_tasks_page_shows_a_closed_section_heading_before_the_closed_rows`) both confirm the heading
sits after every open-project row and before every closed-project row; the test fails against the
pre-fix code (no such element exists) and passes after.

Live proof, `/tasks`, `https://192.168.1.232:8100`, after install: `heading.innerText` reads "Закриті
задачі"; screenshot `after-tasks-desktop.png` in this task's evidence folder against the audit's own
`before-tasks-desktop.png` (`08-tasks-desktop.png`) shows the boundary that was missing.
`rig/panel-smoke`: 0 findings. `rig/run-tests` tier 2+3 green (see the sibling task's Outcome for the
combined-run flakiness note and the Linux run: 1273 passed, 1 pre-existing unrelated failure).

Commit: see the shared commit for all four 2026-09-29 UX-audit tasks (message starts "fix: the
panel's nav works on a phone...").
