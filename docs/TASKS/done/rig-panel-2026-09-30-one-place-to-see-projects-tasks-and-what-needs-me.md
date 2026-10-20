---
id: rig-panel-2026-09-30-one-place-to-see-projects-tasks-and-what-needs-me
project: free-llm
source: owner
severity: important
evidence:
  - "Owner, 2026-09-30: the work with tasks should be visualised again - a list of projects, in it the tasks, per task
    its information, review etc., with a clear view of the state, icons, colour highlights, actions and cards; the
    design has to be thought through first, because today it is scattered and it is not clear where to look and what
    to do."
  - "Owner, same day: is there a 'questions' card in the panel, not only in Telegram? Today: the review page's
    'Потребує мене' holds merge decisions; a room's pending question is shown as text on its row (pending_action) and
    can be answered only by a free-form note (/api/send); the option buttons exist only in Telegram; tasks that wait
    for the owner (a decision: pie-js-21, pie-js-22, kontrl-prod-28; a verdict: pie-js-07; 'a second empty run wants
    a person': foundation-test-14/15, pf-03, kontrl-e2e-61) are skipped by rig-autodispatch and shown nowhere as
    'yours'."
  - "Pages today: dash, rooms, tasks, review, handover, providers, settings - a task's state is spread over several of
    them. Earlier work to build on: docs/research/2026-09-29-panel-ux-audit.md,
    docs/research/2026-09-29-panel-information-architecture.md and the rig-panel-2026-09-29-* tasks (inbox, task page,
    rooms flags, stages under their umbrella, live apps page, notices triage, the front end as Python strings)."
acceptance: "Stage 0, design, before any code, approved by the owner:
  (a) one navigation model: Projects -> Tasks (stages under their umbrella) -> Task page (rooms/attempts, runs,
  review rounds and findings, merge gate with its reason, branch/base, lane and model switches, spend) plus one
  'Потребує мене' inbox across projects;
  (b) a single state vocabulary for a task with one icon and one colour each (e.g. queued, working, reviewing,
  mergeable, merged, needs me, given up, blocked/waiting, paused with reason) and the rule that maps rig records to it;
  (c) the inbox card types and their actions: a room's question with its option buttons (the answer reaches the room
  as from Telegram); a decision or verdict task; a task the rig gave up on (re-run from a clean base / split / close);
  a merge decision; each with a one-line reason; only items whose next actor is the owner;
  (d) wireframes or an HTML mock for Projects, Task page and Inbox, light and dark, on desktop and phone;
  (e) a migration plan that folds the existing pages in step by step, each step a finished working slice.
  Stages 1..n, after approval: implement slice by slice, each with tier 3 tests on 109 and a live check in the browser
  (docs/research/ui-analysis-needs-a-live-run rule). Telegram keeps working as a channel; the panel becomes the place
  where every card lives."
generated_by: owner
proposed_on: 2026-09-30
---

# One place to see projects, tasks and what needs me

Today the state of one task is spread over dash, rooms, tasks and review, and the questions a room asks the owner
have buttons only in Telegram. The fix starts with a design the owner approves, not with code.

## Owner addition, 2026-10-04: what is happening now and how it works

Besides "what needs me", the panel answers explicitly "what is happening right now":
- Live rooms: task/stage, lane and model, current step, calls/tokens/time so far, progress vs stuck.
- What the rig is doing: queue, what dispatches next and why, what is being split, reviewed or check-run now.
- Rig health: gateway and canvas up, quota left per provider with reset time, lanes short of fallbacks, failed timers.
- Why something is not moving, in one line.
A first-class "Now" view, mocked in every variant. The independent visual review (from the user role) walks this
scenario too.

## Closed 2026-10-11

Built across the panel redesign slices: Зараз (7bf9e2ae (archive: «panel: the Now page, the shared state vocabulary and /api/now (slices…»)), the inbox (42eb31b2 (archive: «panel: Potrebuie mene, the inbox (slice 2): /inbox, /api/inbox…»)), the task page (85a35f53 (archive: «panel: the task page with its Review section (slice 4): /task…»)) and the Projects page (8d385334 (archive: «panel: the Projects page (slice 5): /projects, /api/projects…»), 1feb1339 (archive: «panel: idempotent install for the Projects page over the 57a2144 files»)), after the stage-0 design with the owner's variant choice and three live reviews (docs commits 91ce663c (archive: «docs: panel redesign stage 0 - three variants to choose from, with…»), d6b1674f (archive: «docs: the operator's visual review of the three panel variants»), bad0fb5b (archive: «docs: panel redesign v2 - review fixes in A/B/C, variant D (B plus…»), b9979cf3 (archive: «docs: live review 1 of Zaraz and Potrebuie mene - scorecard, defects…»), 89191e4d (archive: «research: live review 2 of Зараз, inbox and the task page»), c95382dc (archive: «docs: live review 3 of the panel - four pages, including Проєкти»)). Pages at HEAD: now, inbox, projects, task, rooms, providers, settings; tests/test_panel_now.py, test_panel_projects.py, tests/tier3/test_projects_page.py.
