---
title: 2026-09-29 panel UX audit
generated_by: claude-opus-5.5
proposed_on: 2026-09-29
---

# 2026-09-29 panel UX audit

Requested by the owner, 2026-09-29: is everything on the panel split by logic, is anything missing,
what can be improved, should tabs/pages/data be added, is it built to the practice of comparable
panels (CI/CD dashboards, agent-orchestration consoles, PR review UIs), and is it comfortable for a
single operator running ~12 projects' worth of autonomous coding rooms.

Method: the live panel at `https://192.168.1.232:8100` (redirected from `:8099`, self-signed cert
accepted), driven with the Playwright MCP tools, at 1440x900 and 390x844, plus `git show
origin/main:<path>` reads of `devtools-stacks/host-scripts/review-server` (15,241 lines) and
`devtools-stacks/review-panel/{panel.js,panel.css,dash.css,review.css}` to name exact routes, CSS
rules and route counts behind what the browser showed. Every number below was measured live on
2026-09-28/29 UTC, not read off the code.

**Incident, disclosed up front:** while documenting the notices block on `/dash`, a single click meant
to expand the unread-count row instead landed on the nested "позначити все прочитаним" (mark all read)
button and marked roughly 212 real notices as read, live, on the real panel. This was not intentional
and violates the read-only rule this audit was run under. It is not reversible from the UI (no
"mark unread" exists). Impact is low - notices are an operational log, not task/room/merge state, and
nothing was merged, dispatched, deleted or requeued - but it is disclosed here, screenshotted
(`15-dash-notices-markread-incident-desktop.png`), and turned into finding #2 below, because the same
nested-hit-area pattern is what caused it.

## Verdict

**What works.** The panel's core loop - an inbox of branches that "need you", drill down into
files/diff/card, decide - is a real, working instance of the "what needs me now" pattern that the best
CI/PR/ops dashboards use, and it is genuinely built for one operator rather than a team: status text
reads as instructions ("можна зливати", "чекає рев'ю", "ворота зачинені"), not raw enum values. The
recent "who acts next" rework holds up under live use: the run/gate split (a green test run measured
against *old* code correctly renders as "ворота зачинені", not as "passing") avoids the single worst
false-confidence bug a review panel can have. The `/tasks` "Спроби" (attempts) feature correctly picks
and labels a recommended branch among duplicates. Closed tasks keep a real root-cause narrative
("Merged into `future` as 15d7be5 ... root cause: ..."), which most CI dashboards do not bother to do
and which is exactly what an operator re-reading old work six weeks later needs. The three `/dash` tabs
(Головне/Маршрутизація/Історія) split a large amount of ops data sensibly instead of one infinite
scroll. External tool links (canva, код, шлюз) all resolve to their own login pages rather than being
dead links.

**Top 10 problems, ranked by user impact:**

1. **On a phone, the top navigation bar is invisible on the review page** (`/`, the app's default
   landing page): measured height 0.8px vs 39px on every other page at the same 390px width. A phone
   user who opens the panel from its own front door has no visible way to reach `/tasks`, `/dash`,
   `/providers` or `/settings` at all. *(major - see task
   `rig-panel-2026-09-29-mobile-nav-disappears-on-the-review-page`)*
2. **Nested clickable regions can trigger a destructive action while trying to expand a row** - proven
   live, not hypothesised: the notices "mark all read" button sits inside the same clickable header as
   the unread-count expander, and a normal expand-click fired it instead. The same shape (an inner
   action button inside an outer group-header that is itself a toggle) recurs on `/tasks`'s per-project
   "⚙ налаштування" button. *(major - `rig-panel-2026-09-29-nested-clickable-rows-trigger-the-wrong-action`)*
3. **The same project shows three different counts on three pages, with no unit on any of them**:
   `components/pie-js` reads "6" on the review list, "10" on `/tasks`, "13" on `/dash`'s Кімнати block -
   three real, correct, differently-scoped numbers (branches-in-review, open task files, canvas rooms)
   with nothing next to any of them saying which. *(moderate -
   `rig-panel-2026-09-29-the-same-project-shows-three-different-counts-with-no-unit`)*
4. **`/tasks` interleaves open and closed project groups in one flat list with no heading between
   them**: seven open project rows are followed immediately by eleven more rows for the same handful of
   project names, distinguished only by a small "Закриті (N)" suffix - `components/pie-js` literally
   appears twice, once as "10" and once as "Закриті (14)", back to back in the same list style.
   *(moderate - `rig-panel-2026-09-29-closed-and-open-project-groups-look-like-duplicates`)*
5. **The notices block is a count, not an inbox**: 211 unread notices measured, growing to 212 within
   about a minute of watching, out of 1018 total - with no severity/category/host filter on this block
   specifically (every other data-heavy block on the panel - providers, tasks, routing - has chip
   filters; this one does not), so the only two states reachable are "some huge number unread" and (as
   this audit accidentally proved) "zero unread". *(moderate -
   `rig-panel-2026-09-29-the-notices-block-has-no-triage-only-a-count`)*
6. **`/tasks` answers slowly and the review page fires a call per open room**: `/api/dash/tasks` took
   2.1s for a 50KB payload; the review page's full load was 5.2s across 15 API calls, ten of which were
   individual `/api/dirty?cid=...` calls, one per open room, fired as separate round trips rather than
   batched. *(moderate - `rig-panel-2026-09-29-tasks-load-slowly-and-review-fires-one-call-per-room`)*
7. **The settings payload is refetched in full on every top-level navigation**: `/api/dash/settings` is
   151,533 bytes and is fetched again, unchanged, on `/`, `/tasks`, `/dash` and `/providers` - roughly
   150KB of dead weight on every click between pages in a session. *(minor -
   `rig-panel-2026-09-29-the-settings-payload-is-refetched-on-every-page`)*
8. **Icon-only "?" buttons on closed tasks have no accessible label**: the accessibility tree exposes
   their entire name as the single glyph "?", with no title/aria-label saying what they open. *(minor -
   `rig-panel-2026-09-29-icon-only-buttons-have-no-accessible-label`)*
9. **Small polish**: `favicon.ico` 404s (a console error) on every single page load measured; agent-
   authored content (task titles, owner reports, closed-task root-cause summaries) is in English with no
   visual/semantic marker next to the surrounding Ukrainian chrome. Neither is urgent; both are one-line
   fixes bundled into one task per the "group tiny fixes" instruction. *(minor -
   `rig-panel-2026-09-29-small-polish-favicon-and-mixed-language-labels`)*
10. **Two structural gaps are real but already filed by others - referenced, not duplicated**: demo
    freshness after a merge is invisible on the panel (filed
    `rig-apphost-2026-09-28-a-merge-leaves-the-demo-stale-and-nobody-knows`), and there is no proposals
    triage page (filed `rig-panel-2026-09-27-the-owner-can-read-and-decide-proposals-in-the-panel`).
    Both would be genuinely valuable next pages/tabs; this audit does not re-propose either.

## Per-page findings

Screenshots referenced below are in
`docs/TASKS/evidence/rig-panel-2026-09-29-ux-audit/` (desktop = 1440x900, mobile = 390x844).

### `/` - рев'ю змін (review list -> files -> diff -> card)

**Purpose.** The inbox: every branch a room left behind, grouped by project, filterable by state
(потребує тебе / працює само / злито / без гілки / усі), drilling into files -> a diff (or a
before/after view) -> the room's ending card (verdict, findings, gate, merge check) -> a decision
(merge / park / send notes).

**What it does well.** The state chips read as verbs, not enums. The card view is dense but genuinely
answers "can I merge this and why/why not" in one screen: run result, gate state (and *why* the gate is
shut even though the run is green - see verdict above), reviewer verdict, findings with file:line,
"ознаки в дифі" (diff smells: removed early-return, removed condition, large deletion), branch hygiene,
and the merge-tree check against the current target with how far the target has moved. The "Спроби"
(attempts) section on a task with duplicate branches names one "рекомендована" and explains why in a
tooltip - a real answer to "which do I merge" that a flat duplicate list never gave before.

**Evidence:**
- `01-review-desktop.png` - list state, chips 12/1/3/7/23.
- `02-review-task-expanded-desktop.png` - kontrl group expanded, showing the task summary line, commit
  chain, changed-file chips and the Спроби section with a "з нуля" (reset) action visible but not
  pressed.
- `03-review-task-detail-card-desktop.png` - the full card: "прогін: зелений" next to "ворота: зачинені
  - прогін зміряно до змін у коді ... потрібен новий" (a green run against stale code correctly reads
    as closed, not passing).
- `04-review-diff-view-desktop.png` - the diff pane for `TariffsController.php`.
- `05/06/07-review-*-mobile.png` - mobile flow: tapping a task goes straight to the diff/card pane with
  a back chevron, skipping an intermediate file-list step; a collapsed "нотатки (20)" note thread
  expands in place.

**Problems found here:**
- Finding #1 (nav bar invisible on mobile) is on this page specifically - confirmed by
  `getBoundingClientRect()` returning `{height: 0.8, top: 0}` at 390px width, against 39.15px on
  `/tasks` at the same width. Root cause read from `devtools-stacks/review-panel/review.css`: a mobile
  media query sets `.pane{min-height:100vh}` on each of the three panes; with no `flex-shrink:0` or
  `min-height` on `.topbar`, the flex column gives the pane's forced full-viewport height priority and
  squeezes the topbar toward zero. This does not happen on `/tasks`/`/dash`/`/providers`/`/settings`
  because they do not use the same `.pane` layout.
- Finding #6's N+1 pattern: ten `/api/dirty?cid=...` calls, one per room shown, rather than one batched
  call; the page felt slow to finish loading (5.2s) even though the shell paints almost immediately.
- Questions a user will have that the page cannot answer: for a task the gate marked "потрібен новий"
  (needs a fresh run) after code changed post-review, there is no visible "queue a fresh run" action on
  the card itself - the owner is told what's stale but not given a one-click way to re-run the gate from
  this screen (only the room-level actions: reset flag/close as done/open task file).
- Duplication: this page's own per-project counts ("components/pie-js 6") are one of the three
  conflicting numbers in finding #3.

### `/tasks` - project -> task -> subtask tree, open and closed

**Purpose.** The full docs/TASKS ledger per project: open items (with the same status vocabulary as the
review list), a collapsed "Закриті (N)" per project with one-line summaries and "попередні спроби", and
a per-project "⚙ налаштування" (automation policy: off/auto-review/auto-merge, per the
`rig-panel-2026-09-26` mechanism) - not opened during this audit, to avoid the same nested-hit-area risk
that caused the notices incident, and because it is explicitly a settings surface with a save path.

**Evidence:**
- `08-tasks-desktop.png` - full page: seven open project groups, then eleven "Закриті (N)" project rows
  immediately below with no divider or heading.
- `09-tasks-expanded-desktop.png` - `components/pie-js` open (10) and closed (14) groups both expanded:
  open items show full status pills (some are stale: "чекає рев'ю", "усі пункти позначені - чекає
  вердикту"); closed items show title, date and a "показати підсумок" toggle.
- `10-tasks-closed-summary-desktop.png` - an expanded closed-task summary: real root-cause prose in
  English ("Root cause: `packages/core/tsconfig.json` had no `exclude` for ... every TS2307/TS2322/TS7006
  in the evidence followed from that.").
- `11-tasks-mobile.png` - same content, one column; nav bar height here measured 39.15px (fine).

**Problems found here:** findings #3 and #4 above; the unlabeled "?" buttons (finding #8) are on the
closed rows here; the "⚙ налаштування" button shares its row's clickable header with the
expand/collapse toggle (part of finding #2).

**Questions the page cannot answer:** a task marked "в черзі" (queued) states nothing about *why* it
has not been picked up yet (project lock? fleet cap? 45-minute dispatch gap? all covered in the
`rig-architecture` skill but invisible here) - a person watching a queued task has to already know the
dispatch rules from outside the panel.

### `/dash` - стенд (Головне / Маршрутизація / Історія)

**Purpose.** The ops dashboard: gateway/canvas health, throughput over 1/7/30 days, notices, lane
quality probes, fleet totals, per-project room/task/demo breakdowns, provider capacity, routing tables,
paid-lane limits, per-service usage, failure-by-reason, budget policy - three tabs' worth, not one
scroll.

**Evidence:**
- `12-dash-main-desktop.png` (Головне, full page) - health line, throughput table (1/7/30d), "Простій
  доріжок за 24 год: 2.06 год" (lane idle time), notices summary (211 unread of 1018), lane-quality
  probe table, fleet totals ("Разом": 0 running / 33 on server / 29 open tasks / 305 closed / 365.8M
  prompt tokens / 52.6% attributed to a room / 6209 calls, 542 refused), per-project room and task
  tables, paid-lane limits.
- `13-dash-routing-desktop.png`, `14-dash-history-desktop.png` - the other two tabs.
- `15-dash-notices-markread-incident-desktop.png` - the accidental all-read state (see disclosure
  above).
- `16-dash-mobile.png` - same three-tab structure at 390px; readable, no overflow observed.

**What it does well.** The "Разом" totals block is exactly the "cost/usage + fleet health in one place"
a good ops dashboard needs, and it explains its own weaker number instead of hiding it ("52.6% прив'язано
до кімнати" comes with an inline explanation of why the other 47% is not a bug). The lane-quality table
(a full tool-calling probe per lane, not just an HTTP-200 check) is a genuinely rare, valuable practice -
it is the block that would have caught the two silent-failure modes named in its own code comment.

**Problems found here:** the notices incident (finding #2/#5); finding #3's third number
(`components/pie-js 13` in the Кімнати block, next to "2 можна зливати · 2 рев'ю не прийняло після 2
кіл · ..." - a *fourth* partial breakdown of the same project, by room outcome this time).

### `/providers` - keys, limits, paid mode

**Purpose.** Per-provider capacity management: access-type and tag facets (49 providers, split
Додано/Не додано), key entry (encrypted client-side to the gateway's published key before it leaves the
browser - a genuinely good practice, not just claimed), live call/fail counts and use-percent per added
provider, and a rolling log of what the gateway did with the last few saves.

**Evidence:** `17-providers-desktop.png`, `18-providers-mobile.png`.

**Notable design choice, worth keeping:** the page states plainly that a save "застосовується одразу"
(applies immediately) and the response arrives "за хвилину-дві" (in a minute or two) - it does not
pretend a save is synchronous, which is the honest version of a common dashboard mistake (showing
"saved" as if it were "in effect"). No interaction beyond viewing was performed here, since every action
on this page is a live provider/key change.

**Problems found here:** none rising to a task; the facet/tag split (доступ vs мітки) is slightly
redundant (безкоштовно/безкоштовний тариф, хмарний акаунт/хмарний акаунт appear in both facet groups
with near-identical wording) but low-impact and not worth its own task.

### `/settings` - вигляд, месенджер, риг, диспетчеризація

**Purpose.** Four sections: appearance (browser-local: theme/density/language/refresh/start filter),
messenger (Telegram target, notify categories, quiet hours), rig-wide default language, and the
per-room starting instruction every new room inherits.

**Evidence:** `19-settings-desktop.png`, `20-settings-mobile.png`. No control was changed.

**Notable design choice, worth keeping:** every field carries an inline "читає: ..." line naming the
exact function/file/env var it reads and what happens if it's left blank ("Порожнє нічого не додасть.
Діє з наступної кімнати - перезапуск не потрібно."). For a single technical operator this is close to
ideal self-documentation - it answers "what will actually happen if I change this" without a wiki page.
This is unusual for a settings screen and is a genuine strength, not a flaw, given who this panel is
for.
The page's own footer line ("автоматизація налаштовується на вкладці «задачі»") correctly points the
per-project auto-merge policy back to `/tasks`, avoiding a second, competing settings surface for the
same knob - good cross-page consistency.

**Problems found here:** none rising to its own task.

## Information-architecture proposal

The five-page split is fundamentally sound and matches the "overview-first inbox + drill-down +
consistent entity pages" shape good CI/ops panels use. The changes below are refinements, not a
rebuild:

```
/                     review inbox (unchanged shape)
  -> task -> files -> diff -> card -> decide
  [fix] state each project count's unit inline ("6 у рев'ю", not bare "6")

/tasks                project/task ledger (unchanged shape)
  -> open items (status pills)
  -> [fix] a labelled "Закриті" section header, separate from the open list
     -> closed items (summary, попередні спроби)
  -> per-project ⚙ settings (auto-review/auto-merge) - unchanged, but give its
     click target its own row, not the group-header's

/dash
  Головне       health, throughput, [fix] notices as a real inbox (see below),
                lane quality, fleet totals, per-project rooms/tasks/demos
  Маршрутизація providers, routes, queues, limits, services, failures, usage, policy
  Історія       time-series charts
  [new, elsewhere already filed] Пропозиції - triage page for docs/TASKS/proposed
                (rig-panel-2026-09-27-the-owner-can-read-and-decide-proposals-in-the-panel)

/providers            keys, limits, paid mode (unchanged)

/settings             appearance, messenger, rig, dispatch brief (unchanged)
```

The one page-level addition worth naming explicitly here (beyond the two already filed by others) is
folding the notices block's fix into its existing home rather than a new top-level page: a proper
inbox needs per-item mark-read and a severity/category filter, but it does not need to leave `/dash`'s
Головне tab to get them - a sixth top-level page for notices alone would be overkill at this rig's
scale (1018 lifetime notices, one operator).

## Best-practice comparison

| practice (from CI/CD, PR review, ops/orchestration panels) | have it? | worth it here? |
|---|---|---|
| Overview-first "needs me now" inbox | Yes - review list + "потребує тебе" chip | keep; it is the strongest part of the panel |
| Drill-down list -> detail | Yes - task -> files -> diff -> card | keep |
| Consistent entity page per unit of work | Partial - a room's full state is split across the card (on `/`) and separate blocks on `/dash` (Кімнати, Разом) | worth tightening: link the two directions, don't rebuild either |
| Activity timeline / audit log | Partial - closed-task summaries + card notes carry real history | good enough at this scale; a dedicated log page would be overkill for one operator |
| Filters / search (chips, facets) | Yes - state chips, provider facets, tasks filter box | keep |
| Saved views | No | not worth building; the existing chips are already a one-click filter and there is one operator, not a team with different saved dashboards |
| Notifications / inbox with triage | Weak - a flat, growing, all-or-nothing count | worth fixing (see finding #5) - but as a block, not a new page |
| Cost/usage view | Yes - "Разом" totals, "Ліміти" table, per-provider call/fail% | keep, already solid |
| Health/SLO view | Yes - "Стан" block, lane-quality probe table | keep; the lane-quality probe is above CI-dashboard norm |
| Demo/preview freshness | Missing | worth building - already filed (`rig-apphost-2026-09-28-...`), don't duplicate |
| Proposals/backlog triage in-app | Missing | worth building - already filed (`rig-panel-2026-09-27-...`), don't duplicate |
| Audit log of the *owner's own* panel actions | Partial - `actions.log` exists server-side (seen referenced in code) but is not surfaced in any page | low priority for a single operator; skip unless a dispute over "who clicked what" actually comes up |

## Roadmap

**Quick wins (hours, one file each):**
- Fix the mobile nav collapse on `/` (`.topbar{flex-shrink:0}` or an explicit min-height).
- Separate the notices "mark all read" button's hit area from the row's expand toggle; do the same for
  `/tasks`'s per-project "⚙" button.
- Give the "?" buttons on closed tasks a real accessible label.
- Fix `favicon.ico` (silences a console error on every page) and mark agent-authored English content
  so it doesn't read as an accidental untranslated string.

**Medium (about a day):**
- Label every project-count number with its unit inline (branches-in-review / open task files / canvas
  rooms), so the three pages stop looking like they disagree.
- Give `/tasks` a real "Закриті" section header, separate from the open project list.
- Turn the notices count into a real inbox block: per-item mark-read, and a severity/category filter
  matching the chip pattern already used elsewhere on the panel.
- Look at why `/api/dash/tasks` takes 2.1s and batch the review page's per-room `/api/dirty` calls into
  one request.

**Larger (already filed by others - reference, don't rebuild):**
- Demo freshness after a merge (`rig-apphost-2026-09-28-a-merge-leaves-the-demo-stale-and-nobody-knows`).
- Proposals triage in the panel (`rig-panel-2026-09-27-the-owner-can-read-and-decide-proposals-in-the-panel`).
