---
id: rig-panel-2026-09-27-the-review-list-says-where-a-task-stands-and-how-tasks-relate
project: free-llm
source: owner
severity: important
evidence:
  - "Owner request, 2026-09-27: show the relations between tasks in the tasks list and the review list
    (subtasks of one project as a tree or a group), and review the review list as a whole: is there
    enough there to understand what the task is and what it is about, and do the card and its actions
    work as UI/UX?"
  - "Live walk-through on 2026-09-27 at 1440x900 (review-server d8bdf264). Screenshots are in
    docs/TASKS/evidence/<this id>/."
  - "01: the review page opens on the filter 'у роботі 0' - an empty list with 'ніхто не працює' - while
    'живе 9' holds nine tasks that are waiting for the owner."
  - "02: a list item shows the task slug, file chips, the branch name, ± lines and age. It never says why
    the task waits (ready to merge / the reviewer asked for changes / red run / no run) or what the task
    is about. pie-js-15's subtitle is the raw head of a commit message ('--- Рев'ю подивилось цю гілку й
    просить правок...'). pie-js-18 shows −17315 lines with nothing flagging it; its reviewer found out
    that the branch deletes unrelated asset packs. The list has a horizontal scrollbar."
  - "03: the room card sits inside the 340 px 'files' column and fills its whole height. The list of 108
    files and the bottom bar (надіслати в задачу / злити / лишити гілку) are pushed out of view. The
    card's own action buttons are grey on grey and look disabled, and they are cut off at the bottom
    edge. The wide diff pane beside it says only 'виберіть файл'. The card never shows the task's goal
    or acceptance."
  - "04: the rooms table on /dash is flat: 13 rows with id, state, lane, model, steps, tokens, spend,
    times. It has no grouping by project or task. Two rooms of pie-js-15 (902c23b8 and 0c6429f5) are
    unrelated rows. The rows already carry `parent` and `review_of`, but nothing draws them."
  - "05: the tasks table on /dash has one row per project, and each open task is a chip. pie-js holds
    12 chips in one run with no order and no relation. imgcrop-01 and jqmd-01 were merged on 2026-09-26
    and are still shown open with 'ворота закриті', because nothing moved their task file to done/.
    /dash is 17 sections and 4758 px tall, and the tasks table starts at 3470 px."
  - "What relations exist today in 27 task files of pie-js, kontrl, vicus and @foundation: `parent:` in
    2 (kontrl-ts-16e, -16f), `depends_on:` in 1, `blocked_on:` / `cleared_on:` in 2. Otherwise a
    relation lives only in the id (`kontrl-ts-16e` is a part of `kontrl-ts-16`)."
acceptance: "at 1440x900 and at 390x844, proven with screenshots of the live panel:
  (1) the review page opens on the tasks that need the owner, and every item says in one line why it
  waits, what the task is about (from its task file), and flags a diff that deletes more than it adds by
  a wide margin;
  (2) items are grouped by project, and within a project by task: a task's rooms (attempts, reviewer
  rooms, fix rounds) sit under the task, and a task with `parent:`, or an id with a letter suffix, sits
  under its parent;
  (3) opening an item shows the card in the wide pane - goal, acceptance, verdict, findings by severity,
  run, preview, merge check - with the actions always visible and a clear primary action, and the file
  list still usable;
  (4) the tasks list shows the same tree, with `depends_on`/`blocked_on` as 'чекає на X';
  (5) a merged task leaves the open list."
generated_by: owner
proposed_on: 2026-09-27
---

# The review list says where a task stands and how tasks relate

## Relations: one model, two views
The **fields** are the source of truth:
- `parent:` means a subtask;
- `depends_on:` means it waits for another task;
- `blocked_on:` stays as it is.

**Inference is only a fallback.** An id `<base>-<n><letter>` belongs under `<base>-<n>` when that task
exists, and it is drawn as inferred (lighter), so the owner can tell it from a stated relation. The rig's
task writers (room-outcome-audit, the overseer, and the "findings as a task" action) write `parent:`
whenever they split a task.

**Rooms join the tree through their task.** Every room of a task hangs under it:
- attempts;
- the reviewer room (`review_of`);
- fix rounds;
- the continuation after running out of steps.

## Review list
- **Default filter** is "needs a decision". An empty "у роботі" is never the landing view.
- **Each item** shows:
  - a human title;
  - the first sentence of the task's own text;
  - a state line with the reason: ready to merge / changes asked (N rounds) / run red / not measured / preview failed;
  - a "large deletion" flag.
- **Grouping:** project, then task, then rooms. Collapsible, and it remembers its state.
- **Opening an item** puts the card in the wide pane. A file opens the diff in that pane, and the card
  stays one click away.
  - The action bar is sticky and shows one primary action.
  - "Merge anyway" is styled as a risky action.
  - Findings get severity badges.

## Tasks list
The same tree lives on its own page or tab, the way providers moved to their own page, instead of
section 8 of 17 on /dash. The /dash section keeps only the counts and a link.

## A merged task leaves the open list
On a merge the bridge moves the task file to done/ in the same merge commit, or right after it, so the
list and the repository agree.

## Progress (2026-09-27)

Live: review-server 77cd9ab1 -> 88eca419, panel.js ea9e5cc0 -> dac7daee, review.css dd9adc53 -> 562b8045,
panel.css 749fcc60 -> ba813087, bridge.py fe40807a -> ccbb1f1a (the merge-close patch only; the
topic-alive patch on top of it is rig-bridge-2026-09-27's own, see that task file). All four static
files and bridge.py were parity-checked against origin/main before every write, and review-server was
restarted (`systemctl restart review-server`) after each change with a clean journal.

**Done, proven with `docs/TASKS/evidence/<this id>/after-*.png` (1440x900 and 390x844, see file names
below), no console errors on any page:**

- **Clause 01 (why it waits, what it's about, large-deletion flag).** `item_of()`'s cards now carry
  `task` (the docs/TASKS slug, only when this room's tag names a real file - `resolve_task_file()`),
  `about` (the task file's own first sentence, `task_file_facts()`, falling back to the room's own
  summary when there is no task file), `reason` (one line, cross-referenced from `dash_rooms()`'s own
  `merge_why`/`verdict_why` - the same taxonomy rig-room-analysis names, so the two views never
  disagree), and `large_deletion` (`removed > max(200, added*3)`). The default landing filter changed
  from the literal `"working"` to `"live"`, plus a `boot()`-time check that moves off *any* empty
  default onto the first chip that actually holds something - `after-01-landing-1440.png` /
  `after-05-landing-390.png` land on "живе 10", not the empty "у роботі 0" of evidence 01.
  `after-04-big-cut-flag-1440.png` shows pie-js-18's "−17315" now carrying "велике видалення" (evidence
  02's exact complaint).
- **Clause 02 (relations, project → task → rooms).** `task_file_facts()` reads a task file's own
  `parent:`/`depends_on:`/`blocked_on:` front matter; `infer_parent()` falls back to the `<base>-<n>`
  id-suffix rule only when no `parent:` is stated, and the card's `parent_inferred` flag lets the
  renderer draw it lighter (`relLine()`, `.rel.inferred`). A new shared function, `groupByProject()`
  (`/static/panel.js`, used nowhere else before), groups by project and nests a task under its stated
  or inferred parent; the review list, the tasks page and (see below) the dash rooms table and
  cost-per-task all call this one function, not four hand-rolled copies of it. Groups are
  `<details class=grp>`, remembering open/closed per project across reloads.
- **Clause 03 (card in the wide pane).** `#card`/`#comments`/the note/the action bar moved out of the
  340px files column into `#pane-diff`, in a `#diffwrap` shared with `#diff`; a new `картка`/`дифф`
  toggle button switches between them, defaulting to the card the moment a task is picked
  (`pickTask()` sets `cardMode=true`) and to the diff the moment a file is picked (`openFile()` sets it
  false) - `after-02-card-wide-pane-1440.png`, `after-03-diff-toggle-1440.png`. The action bar
  (send/merge/leave-branch) sits outside both and stays visible regardless of which is shown. The
  card's own risky action (`overrule`, "дозволити злиття все одно") is now styled `.danger`, distinct
  from the other three - `after-16-danger-overrule-1440.png`. Goal/acceptance text is what `about`
  above supplies; verdict/findings/run/preview/merge-check were already in the card (unchanged) - only
  the pane it renders into, and the goal/about line above it, are new. Findings are labelled by
  severity in the existing text (`minor …`); they are not yet separate colour-coded badges - left as a
  polish gap, not a functional one.
- **Clause 04 (tasks list on its own page).** New route `/tasks` (`PAGE_TASKS`), reusing
  `/api/dash/tasks` (now enriched with the same `about`/`parent_task`/`parent_inferred`/`depends_on`/
  `blocked_on` fields, read once per task file and cached 120 s same as before) and the shared
  `groupByProject()`. `depends_on`/`blocked_on` render as "чекає на …" via the shared `relLine()`.
  `/dash`'s own "Задачі" section now shows only the per-project open/done counts and a link to `/tasks`
  - `after-11-tasks-page-1440.png`, `after-14-tasks-page-390.png`.
- **Clause 05 (a merged task leaves the open list).** `git_finish_branch()` (bridge.py) now calls a new
  `_close_task_file_after_merge()` right after each project's own "злито" - it reads the room's
  `task`/`project` tags, and if they name a real `docs/TASKS/<task>.md` in that project, `git mv`s it
  into `done/` and commits that move in the same tree, immediately after the squash commit that landed
  the branch. The same call is wired into the conflict-patch-apply success path too, so manual merge
  (the panel's own `merge` button), auto-merge and the auto-fix retry loop - all three funnel through
  `git_finish_branch()` - and conflict resolution all close the file the same way. Patch script
  `rig/.rig-panel-2026-09-27-a-merged-task-leaves-the-open-list.py`, installed on bridge fe40807a
  (md5 -> ccbb1f1a), `docker restart oh-telegram`, clean log.
  **`imgcrop-01-crlf-drift` and `jqmd-01-crlf-drift`**, merged 2026-09-26 and still open per evidence 05,
  were moved to `done/` by hand in their own repos (components/vue-image-crop commit `62d35a9`,
  components/jQuery.myData commit `79174a5`) since the merge-time fix only applies going forward.
  Re-measured live on `/dash`: both now count toward the 295 closed rather than the 32 open.
- **Owner addition (brand + titles).** `drawTopbar()` (panel.js, shared) now prepends an `a.brand`
  "FreeLLM" link before the section tabs on every page (`.topbar a.brand`, quiet - no underline, own
  weight, a divider) and calls a new `applyTitle(count)` that sets `<title>` to
  `"(N) <section> · FreeLLM"` when a page has a count, else `"<section> · FreeLLM"`. The review page
  uses its own `live` count, `/dash` uses the open-task count, `/tasks` uses its own open-row count;
  `/providers` and `/settings` get the bare title. Active-tab underline (`.topbar a.on`) is untouched
  and still holds at 390px - `after-07-brand-topbar-1440.png`, `after-08-brand-topbar-390.png`. A
  genuine mobile regression this same change caused - three diff-pane buttons no longer fit one row at
  390px, so `.grow`'s title text (`flex:1;min-width:0`) collapsed to zero width and visually ran into
  the first button - was caught by this same screenshot pass and fixed (`.head{flex-wrap:wrap}` at
  mobile; see `after-09-card-mobile-fixed-390.png` for the corrected layout next to the broken one this
  replaced).

**Clause 06 (the scope addition: one shared helper, used everywhere a task or room is listed) - partial:**
`groupByProject()` is real and shared, and is now used in four places, not one: the review list, the
`/tasks` page, `/dash`'s rooms table (grouped by project within each of its work/machinery/debris folds -
`after-12-dash-rooms-grouped-1440.png`, `after-13-dash-work-expanded-1440.png` - evidence 04's
`pie-js-15` rooms now sit under one `components/pie-js` heading instead of scattered through a flat 13-
row table, though rooms sharing one task tag are not yet sub-nested *within* the project the way tasks
nest under a parent task), and `/dash`'s cost-per-task (same grouping, one cost table per project).
**Not done:** the task detail modal (`showTask()` in `/dash`) and the room card sidebar do not yet show
parent/sibling/subtask links, and the notices list does not yet link a room or task it names. `showTask()`
itself is now unreferenced (its only caller, the old per-task detail button, was removed when the
"Задачі" section was trimmed to counts+link) - left in place rather than deleted, since the tasks page's
own inline tree covers what it was for, but it is dead code a follow-up should either wire back in (from
`/tasks`) or remove. Filed as a follow-up rather than guessed at under time pressure:
`docs/TASKS/proposed/rig-panel-2026-09-27-the-task-modal-and-notices-still-read-from-their-own-list-not-the-shared-tree.md`.

**Screenshots** (`docs/TASKS/evidence/rig-panel-2026-09-27-the-review-list-says-where-a-task-stands-and-how-tasks-relate/`):
`after-01-landing-1440.png`, `after-02-card-wide-pane-1440.png`, `after-03-diff-toggle-1440.png`,
`after-04-big-cut-flag-1440.png`, `after-05-landing-390.png`, `after-06-card-390.png`,
`after-07-brand-topbar-1440.png`, `after-08-brand-topbar-390.png`, `after-09-card-mobile-fixed-390.png`,
`after-10-card-content-mobile-390.png`, `after-11-tasks-page-1440.png`, `after-12-dash-rooms-grouped-1440.png`,
`after-13-dash-work-expanded-1440.png`, `after-14-tasks-page-390.png`, `after-15-dash-390.png`,
`after-16-danger-overrule-1440.png`.

Left in `proposed/`, not `done/`: clause 06 is only partly satisfied (task modal and notices still
untouched), and the findings-severity-badge and rooms-within-a-task-within-a-project sub-nesting are
named polish gaps above, not silently dropped.

## Outcome (2026-09-27, session 2 - closes clause 06)

The follow-up this session filed closed every polish gap left above: the task detail modal (rebuilt on
`/tasks`, not `/dash` - see that file), notices linking to their room/task, findings as severity badges,
and rooms sharing one task nested under it (not only tasks nesting under a parent task). It also fixed
three layout defects the owner found live after this task's own session ended (sticky-header
overlap/clipping, the horizontal scrollbar, the empty band) and, from owner feedback mid-follow-up, made
every `groupByProject()` list collapse by default and remember its own state. Full detail, live md5s and
screenshots are in
`rig-panel-2026-09-27-the-task-modal-and-notices-still-read-from-their-own-list-not-the-shared-tree.md`
(`docs/TASKS/done/` alongside this file). Clause 06 is now fully met; this file moves to `done/`.
