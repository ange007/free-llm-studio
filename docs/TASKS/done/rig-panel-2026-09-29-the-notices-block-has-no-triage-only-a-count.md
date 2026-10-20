---
id: rig-panel-2026-09-29-the-notices-block-has-no-triage-only-a-count
project: free-llm
source: measurement
severity: moderate
depends_on:
  - rig-panel-2026-09-29-nested-clickable-rows-trigger-the-wrong-action
evidence:
  - "Live, 2026-09-29, /dash Головне tab: 'непрочитаних: 211 · найвища urgent · найновіше щойно ·
    усього 1017' on first read, 'непрочитаних: 212 · ... · усього 1018' about a minute later in the
    same session - a real, currently growing backlog, not a stale number."
  - "The block's only controls are one expand toggle and one 'позначити все прочитаним' (mark all
    read) button - no severity filter, no category filter, no per-host filter, no per-item mark-read,
    even though every other data-heavy block on this same panel (providers: access/tag facets; tasks:
    state chips; routing tables: column sort) has some form of filter."
  - "dash.css/PAGE_DASH's own i18n dictionary (devtools-stacks/host-scripts/review-server, origin/main)
    already defines the vocabulary for this: noticesAnyHost, noticesAnyCategory, noticesAnySeverity,
    noticesUnreadOnly, noticeOpenRoom, noticeOpenTask - suggesting a filtered/per-item view was designed
    for, or at least anticipated, but is not what the live block currently renders as its primary
    interaction (only the collapsed count + mark-all-read were reachable in this audit)."
acceptance: "the notices block on /dash offers, in addition to the existing collapsed count: a
  severity filter, a category filter, and a per-item mark-read action distinct from mark-all - proven
  by a test that (1) filters to a single severity and asserts the shown count matches that severity's
  count from /api/dash/notices, and (2) marks one specific notice read and asserts the unread total
  drops by exactly one, leaving the rest unread."
generated_by: measurement
proposed_on: 2026-09-29
---

# The notices block is a count, not an inbox

`/dash`'s notices block currently has two states reachable by a user: some large unread number, or (as
this audit's own incident proved) zero. There is no way to see what the urgent ones are without
expanding into "усього 1017, згорнуто за текстом" (everything, folded by text) and no way to clear one
notice without clearing all of them. For an operator whose primary surface is this panel, an inbox with
211+ unread items and no triage is the single busiest, least actionable block on the dashboard.

The i18n dictionary already shipped for this page names host/category/severity filters
(`noticesAnyHost`, `noticesAnyCategory`, `noticesAnySeverity`) that were not observed rendering as live
controls during this audit - either they exist behind an interaction not tried, or they were designed
for and not finished. Either way, the live behavior measured is: one count, one mark-all button.

## What changes

- A severity filter and a category filter on the notices block, matching the chip pattern already used
  on `/tasks` and `/providers`.
- A per-item mark-read action, so a single notice can be dismissed without touching the rest.
- Keep "mark all read" as an option, but make it a deliberate action once the nested-click hazard is
  fixed (see the dependency above) - this task assumes that fix lands first or alongside.

## Out of scope

A full notifications *page*. At this rig's scale (1018 lifetime notices, one operator, quiet-hours
already handled server-side) a dedicated top-level page would be overkill - the fix belongs in the
existing `/dash` block.

## Closed 2026-10-13 (triage): done

Evidence: notices_mark_read by `keys` (panel/notices.py:245), NOTICE_TIER/RANK, dash.html:745
