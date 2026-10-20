---
id: rig-panel-2026-09-27-the-task-modal-and-notices-still-read-from-their-own-list-not-the-shared-tree
project: free-llm
source: measurement
severity: minor
evidence:
  - "Follow-up to rig-panel-2026-09-27-the-review-list-says-where-a-task-stands-and-how-tasks-relate,
    clause 06 (owner scope addition, 2026-09-27): 'the task modal and the room card... and the notices
    list' were named alongside the review list, the tasks page and the dash rooms table as places that
    must draw the same project/task relation through one shared helper."
  - "That task's session added `groupByProject()`/`relLine()` to /static/panel.js and wired them into
    the review list, /tasks, /dash's rooms table (per-lane, per-project) and /dash's cost-per-task -
    four real call sites, not one. It ran out of time before reaching two more: `showTask()` (the /dash
    task detail modal - review-server ~9708, now unreferenced since the 'Задачі' section it was called
    from was trimmed to counts+link) and `drawNotices()` (~8770), whose rows do not link the room or
    task a notice text names, even when review-server can now resolve one (`task_by_cid`,
    `resolve_task_file`)."
acceptance: "the task detail (wherever it lives - a modal, or the /tasks page's own row expanded)
  shows its parent task, its sibling rooms (attempts/reviewer/fix rounds) and its subtasks, each a
  link, through groupByProject()/relLine() - not a second hand-rolled relation reader; a notice whose
  text names a room cid or a task slug that review-server can resolve links to it (the review list for
  a room, /tasks for a task)."
generated_by: measurement
proposed_on: 2026-09-27
---

# The task modal and notices still read from their own list, not the shared tree

`showTask()` in `PAGE_DASH` is dead code as of the parent task's session (its only caller was removed);
either wire it back in from `/tasks` - clicking a task row opens it, showing `groupByProject()`'s
relation for that task (parent, siblings via shared `task`, subtasks) - or delete it outright rather
than leave an unreferenced function for the next person to wonder about.

`drawNotices()` reads `dash_notices()`'s rows as plain text. A notice that already names a room (`cid`)
or a task slug is a cheap regex away from a link into the review list or `/tasks` - out of scope for
the parent task under time pressure, in scope for whoever picks this up.

## Seen by the operator after 5d9d01e (archive: «feat: the review list groups by project/task, says why a card waits…») (live, 1440x900, 2026-09-27)
- The sticky project header in the review list overlaps the first item of its group: "kontrl 1" covers
  the title of kontrl-tariff-34.
- The review list still has a horizontal scrollbar.
- An empty band of about 20 px sits between a collapsed group and the next expanded one.
- The card in the wide pane shows the verdict and findings but still not the task's goal and acceptance
  (clause 3). The list item has `about`; the card needs it at the top, plus the acceptance line.
- The card's actions render as bare text links with no button affordance. "віддати дефекти задачі" (in
  the card) and "надіслати в задачу" (in the bottom bar) read as the same action. Name the difference,
  or merge them.

## Outcome (2026-09-27, session 2)

Live: review-server 88eca419 -> 5b6130a8, panel.js dac7daee -> 9494d49e, review.css 562b8045 -> 25dc4650,
dash.css e35a8439 -> 9f616776. All parity-checked against origin/main (via the parent task's own commit,
8e08026 (archive: «file: the panel's leftover layout defects, and a gate that cannot…»)) before every write; `review-server` restarted after each change with a clean journal
(`journalctl -u review-server`, no errors). panel.css untouched (still `ba813087`, matches).

**Root cause of the three layout defects, found live rather than guessed at:** `.grp>summary` (review.css)
stuck at `position:sticky;top:96px` - a value left over from when `.head`/`.chips` lived inside the same
scrolling element `.grp` now sits in alone. Since `#tasks` (the actual `overflow:auto` element) has
`.head`/`.chips` *outside* it, `96px` was not the height of anything above it in `#tasks`'s own coordinate
frame - it was a 96px gap the header stuck below the real top of the list, which is what painted it over
its own first row (the overlap) and left a blank 96px band above it once scrolled (the empty band). Set to
`top:0` - `.grp` is the only sticky layer inside `#tasks`, so sticking at the scroller's own top is where it
belongs. Verified live at 1440x900 scrolled to the midpoint of an expanded list
(`after2-02-scrolled-halfway-no-overlap-1440.png`): "components/pie-js", "kontrl" and "libs/@foundation"
headers all sit cleanly above their own rows, no interleaving, no clipping - the owner's specific
"libs/@foundation renders in the middle of foundation-dx-12" and "kontrl clipped at top" reports do not
reproduce after this fix.

The horizontal scrollbar's actual cause: `.tag{white-space:nowrap}` (deliberate, for short pills) applied
to the branch-name tag too, and a long branch (`task/<project>-<task>-<hash>`) has no spaces to wrap at.
New class `.tag.branch{white-space:normal;overflow-wrap:anywhere}` - the one tag allowed to wrap. Verified:
`#tasks.scrollWidth === #tasks.clientWidth` (339 === 339) after the fix, was 375 vs 324 before.

**Card goal/acceptance (clause 3 gap).** `task_file_facts()` (review-server) rewritten to parse frontmatter
with `yaml.safe_load()` (matching `task_detail()`'s own parser) instead of three single-line regexes -
`acceptance:` is written as a folded multi-line quoted string in every task file measured, which a
single-line regex silently returned "" for. `attach_task_relations()` now also sets `card["acceptance"]`.
`loadCard()` reads `taskByCid(cur)` (already loaded, no extra fetch) and prepends a goal/acceptance block
before the outcome card - shown even when the room has no card yet. Findings now carry a severity pill
(`.pill.err`/`.pill.wait`, the same classes `verdictPill()` already uses) instead of a plain word in the
bullet text. Screenshot: `after2-03-card-goal-acceptance-findings-buttons-1440.png` (also 390:
`after2-09-card-goal-buttons-390.png`).

**Real button styling + the two actions named apart.** The actual cause of "grey on grey, no button
affordance": `.cmt button{background:none;border:0;float:right}` (meant only for a review-comment's own
small "×") ties `.bar button`'s specificity and wins on source order, since the card wraps its whole body
in `.cmt`. A scoped override (`#pane-diff #card .cmt .bar button`) restores the border/background/radius
`.bar button` already gives every other button on this page. "віддати дефекти задачі" (forwards the
review's own findings as a fix request) and "надіслати нотатки" (renamed from "надіслати в задачу" -
sends the operator's own line comments/note) now read differently and each carry a `title` tooltip
spelling out the difference. Same screenshots as above.

**Task modal and room-card relation links.** `showTask()` was dead in `PAGE_DASH` (caller removed) and is
not restored there - rebuilt instead on `/tasks` (`PAGE_TASKS`), where a task row can still be clicked
(`.trow` now `cursor:pointer`, wired to `showTask(project, task)`). Uses the shared `relLine()` directly
(not forked) for the parent/depends_on/blocked_on line; `task_detail()` (review-server) extended to also
compute `parent_task`/`parent_inferred`/`depends_on`/`blocked_on` (via the same `task_file_facts()`/
`infer_parent()` the review list uses) plus two new fields no prior endpoint carried: `rooms` (every room
across every branch that ever resolved to this task file - the "sibling rooms" clause, read from `tasks()`)
and `subtasks` (every other task file in the project whose own parent is this one). Each renders as a link:
a sibling room to `/?cid=<cid>` (the review list's own existing deep-link), a subtask re-opens the modal.
Found and fixed along the way: `task_detail()`'s `os.path.basename(project)` broke on every project one
level deep (`components/<x>`, `libs/<x>`) - the exact shape most projects in this rig actually have -
stripping the prefix and 404ing (measured live: `components/JQueryFormStyler-Modern` 404'd until fixed).
Now accepts up to one `/`, still refusing anything that could read outside `PROJECTS_ROOT`. Screenshots:
`after2-04-tasks-page-collapsed-1440.png`, `after2-05-task-modal-relations-1440.png`,
`after2-11-task-modal-390.png`.

**Notices linking to their room or task.** `notice_groups()` now resolves each group's own text once, at
build time: an 8-hex-char token confirmed against a real room id (`raw_rows()`) becomes a link into the
review list (`/?cid=`); failing that, a slug-shaped token confirmed against `known_task_ids()` (every open
task, all projects, cached 120s) links to `/tasks`. Room wins when a notice names both. Verified live:
notices naming `b077f19b`/`61d5eee1`/`3fb8ede1` all show "відкрити кімнату". Screenshot:
`after2-07-notices-links-1440.png`.

**Owner feedback mid-task (2026-09-27, binding, addressed before closing this file):** every list built on
`groupByProject()` opened every project's fold at once. Fixed once, in the shared helper: `groupOpen(page,
g)`/`groupToggled(page, project, open)` (panel.js) - closed by default, remembered per project per page in
localStorage, a group opens itself when it is the only one or when it holds the page's current item
(`groupByProject()`'s new `opts.isCurrent`). `bucketCounts()`/`summaryText()` give every collapsed header a
one-line state summary in each page's own words (the review list's chip vocabulary, `/tasks`'s
gate-open/shut/not-started, `/dash`'s verdict words) - not a second vocabulary invented for this. Wired
into all four `groupByProject()` call sites: the review list, `/tasks`, `/dash`'s rooms-by-project (which
did not fold by project at all before this) and its cost-per-task. `/dash` needed new `.grp` CSS
(`dash.css`) - it had none, having never used `<details>` for this before. Screenshots:
`after2-01-landing-collapsed-1440.png`, `after2-04-tasks-page-collapsed-1440.png`,
`after2-06-dash-rooms-collapsed-1440.png`, `after2-08-landing-collapsed-390.png`.

**Room-level nesting under a task.** `groupByProject()` (shared) now folds a second room that names the
*same* task (a retry after an abandon, a re-drive) under the first as a `siblings` entry, the same way a
stated `parent_task` already folds a subtask - fixing the exact gap the parent task's own progress notes
named (pie-js-15's two rooms as flat, unrelated rows). Rendered everywhere subtasks already were: the
review list (`entry.siblings.map(cardHtml, ...)`), the `/dash` rooms table (`entry.siblings.map(roomCells)`).
**Not exercised live**: no project currently holds two rooms sharing one task tag (the pie-js-15 case that
motivated this has since resolved itself - verified via `/api/dash/rooms`, zero duplicate `(project, task)`
pairs right now), so the fold path is proven by code review and by the singular-task case rendering
unchanged (4 pie-js rows, correct counts, nothing dropped) rather than by clicking a live duplicate.

**Console:** zero errors on `/`, `/tasks`, `/dash` at both 1440x900 and 390x844, before and after every
interaction tested (group toggle, card open, task modal open/close, notice-link render). One unrelated,
pre-existing 404 noted (`/favicon.ico`, no route ever existed for it) - out of this task's scope.

**Screenshots** (`docs/TASKS/evidence/rig-panel-2026-09-27-the-review-list-says-where-a-task-stands-and-how-tasks-relate/`):
`after2-01-landing-collapsed-1440.png`, `after2-02-scrolled-halfway-no-overlap-1440.png`,
`after2-03-card-goal-acceptance-findings-buttons-1440.png`, `after2-04-tasks-page-collapsed-1440.png`,
`after2-05-task-modal-relations-1440.png`, `after2-06-dash-rooms-collapsed-1440.png`,
`after2-07-notices-links-1440.png`, `after2-08-landing-collapsed-390.png`,
`after2-09-card-goal-buttons-390.png`, `after2-10-card-action-buttons-390.png`,
`after2-11-task-modal-390.png`.

Every clause of this file and of clause 06 of the parent task is now met; both move to `done/` together.
