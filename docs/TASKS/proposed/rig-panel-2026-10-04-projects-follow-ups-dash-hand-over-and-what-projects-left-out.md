---
id: rig-panel-2026-10-04-projects-follow-ups-dash-hand-over-and-what-projects-left-out
project: free-llm-studio
source: measurement
severity: minor
depends_on:
  - rig-panel-2026-10-04-dash-main-says-what-is-burning-first
  - rig-panel-2026-10-04-one-vocabulary-and-a-phone-nav-that-shows-it-scrolls
evidence:
  - "other-pages-review.md covers /tasks, /dash and hand-over. The Projects slice (rigcore.panel.projects, pages/projects.html)
    applied what touches only projects and tasks: no wrong plurals (counts are 'name: N'), no 'parent' in Latin, closed
    count says 'показано N із M', about lines are scrubbed (no markdown, cut at a word), an umbrella shows its stages and
    no 'ще не почато', English words come from codes, automation has its own row. docs/TASKS/evidence/rig-panel-2026-10-04-projects/"
  - "Left for later because they touch /dash or the hand-over page: dash.html still has its own 'Задачі' block and the
    legacy groupByProject/reasonSummary helpers in panel.js (only the links now point to /projects); hand-over is English
    only, always dark, and its box touches the edges at 390 px."
  - "Left out of Projects on purpose: the stage bar on an umbrella row, the 'why not merged' line on every task row, the live
    rooms strip, $ spend only when non-zero, a search or filter for closed work older than the 20 the done/ folder lists."
acceptance: "(1) /dash Головне drops its Задачі block and the panel.js helpers only it used are deleted with it;
  (2) the hand-over page is Ukrainian first with the en text behind the language switch, follows the system theme and keeps
  16 px margins at 390; (3) a Projects task row can show the one-line merge conditions from the task page's `why.merge`
  without a second request per row; (4) closed work older than the listed 20 is reachable by a search box. Each proven by a
  tier 3 test at 1440, 390 and 360 in both themes."
generated_by: claude-opus-5.5 (projects slice)
proposed_on: 2026-10-04
priority: P2
estimate_h: 3
triage: "unverified (2026-10-13)"
---

# Projects follow-ups

See the evidence above. Items 1 and 2 are the dash and hand-over rest of other-pages-review.md; 3 and 4 are what the
design lists for Projects and this slice did not build.
