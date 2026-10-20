---
id: rig-panel-2026-09-29-the-inbox-counts-the-rigs-own-work-as-mine
project: free-llm
source: measurement
severity: major
evidence:
  - "Owner, 2026-09-29: 'on the review page I see 11 tasks that need me - what about auto-merge?'"
  - "Measured the same hour (GET /api/tasks, state live, 10 rows): only 1 was mergeable (kontrl-tariff-34, merge_ok). Six were 'review asked for changes', where the rig's auto-fix round or escalation acts next, not the owner. One was a stale record of a task already closed (pie-js-23, 92a814c9). One was a 'no_verdict' review. One had no measured run (poster-gen-01). One overlapped uncommitted files (vicus-prod-47)."
  - "The page counts 'needs me' by state, not by who acts next."
acceptance: "the review page's 'Потребує мене' lists only rows whose next actor is the owner (merge refused or auto-merge off, an overlap with the owner's files, a question addressed to the owner, a task the rig has given up on), each with a one-line reason and the action; every other live row sits in a collapsed 'У роботі rig' group, naming what the rig will do next and when; a closed task's leftover records are hidden; proven by a tier-3 test on a fixture with each case and by the live count matching a hand count."
generated_by: measurement
proposed_on: 2026-09-29
---

# The inbox counts the rigs own work as mine

Part of docs/research/2026-09-29-panel-information-architecture.md.

The shared 'who acts next' vocabulary already exists (statuses reworked 2026-09-27). This task applies it to the inbox count and grouping.

## Closed 2026-10-11

Built by 42eb31b2 (archive: «panel: Potrebuie mene, the inbox (slice 2): /inbox, /api/inbox…») (the Потребує мене inbox, slice 2) and 89b109d3 (archive) ('queue agrees with the inbox, real gave-up causes'): rigcore/panel/inbox.py lists only rows whose next actor is the owner, everything else is the rig's own work on the Зараз page; tests/test_panel_inbox.py and tests/tier3/test_inbox_page.py.
