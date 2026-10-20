---
title: Panel redesign, stage 0 - one place to see projects, tasks and what needs me
task: rig-panel-2026-09-30-one-place-to-see-projects-tasks-and-what-needs-me
generated_by: claude-opus-5.5
proposed_on: 2026-10-04
status: design for the owner to choose from - no production file is changed
---

# Panel redesign, stage 0

Open `index.html` in this folder to see the four variants next to each other. Each variant has four pages: Now,
Inbox, Projects and Task page with its Review section. Each page works in light and dark, at desktop width and at
390 and 360 px. The Now page was added on the owner's request of 2026-10-04: "what is happening right now and how
it works".

**Revision 2 (2026-10-04), after the operator's visual review (`visual-review.md`) and the owner's answers:**

- A new variant, **D «Гібрид»**. It is **B «Дошка» plus what B was missing** (§2.4), and it is the proposal (§3).
- A full **Review section** on every task page (§1.5).
- The owner's answers are folded in (§5).
- Every defect from the review's top list is fixed in A, B and C (§2.5). Re-rendered shots are in `shots-v2/`.

**Revision 3 (2026-10-04), after the second visual review (`visual-review-2.md`).** Every item on its must-fix
list is done. All 96 renders pass when re-measured by its harness, with the overflow taken against the set width.
See §2.6 for the list and the pass table. The shots are in `shots-v4/`.

This document has six parts:

1. Shared foundations (the same in every variant): navigation, state vocabulary, inbox cards, the Now view, the
   Review section, APIs.
2. The variants: A "Пульт", B "Дошка", C "Хроніка" and D "Гібрид", plus what changed after the review.
3. The recommendation: my view and the reviewer's, weighed.
4. The migration plan, as finished slices.
5. The owner's answers, and what is still open.
6. Where the sample data comes from.

The spec is acceptance (a)-(e) of `docs/TASKS/proposed/rig-panel-2026-09-30-...-what-needs-me.md`. This design
builds on `docs/research/2026-09-29-panel-information-architecture.md` (division of the pages) and
`2026-09-29-panel-ux-audit.md` (defects). It does not repeat them.

---

## 1. Shared foundations

### 1.1 Navigation model (acceptance a)

```
Зараз (Now) - the first page      what is happening right now and how it works: live rooms, what the rig itself is
                                 doing and will do next, the dispatch queue with reasons, rig health and quotas,
                                 and one line on why nothing is moving (section 1.4). Badge: live rooms, "6"
Потребує мене (inbox)            one list across every project, only items whose next actor is the owner
                                 badge in the top bar on every page: "19"
Проєкти                          project -> tasks; stages under their umbrella in depends_on order
  └─ Задача  /task/<project>/<id>
        header      state, next actor + reason, branch, base (+ base_note), latest attempt, check
        stages      for an umbrella: each stage with its state; "1 of 5 merged"
        merge gate  automerge checklist, each line pass/fail with its detail; auto-merge on/off; countdown
        rooms       attempts -> rooms: lane, model, calls, refusals, tokens, spend (last-chance, lead)
        rounds      review rounds (verdict, findings, model, same_model flag), fix rounds (lane/model),
                    model_switches, clean_rounds, round_regressions
        review      the full Review section (1.5): rounds with author and reviewer model, findings anchored
                    to file:line, the diff with its file list, inline comments, viewed marks, the decision
        actions     the same buttons as the inbox card, in one place
        merged      per project, "Злито за 7 днів (N)" is one collapsed row; older work only via search/filter
Кімнати (strip)                  the live rooms (6 at a time), on Projects (variant A), each linking to its task;
                                 the full view is Зараз
Стан rig (strip)                 breaker, lane pause, dispatch pool - one line; links to Зараз
/dash, /providers, /settings     stay as they are (ops, keys, settings). /dash loses its Кімнати block in slice 7
```

Rules:

- Every task id anywhere in the panel links to its task page. A room id links to the task page with that room
  open.
- **The inbox holds only items whose next actor is the owner.** Rig work sits in a collapsed group,
  "У роботі rig", which says what the rig does next and when.
- Counts always carry their unit: "19 тобі", "45 відкритих", "6 кімнат". This fixes audit finding 3.
- Telegram stays a channel. Every card it sends also exists in the panel, and the panel is where the card lives. An
  answer given in the panel **edits** the Telegram message: its buttons are removed and it says "відповіли в
  панелі: <answer>". The message is not deleted (owner's answer 8). An answer in Telegram closes the card in the
  panel.

### 1.2 State vocabulary (acceptance b)

A task has exactly one state. Each state has one icon and one colour. The icon shapes differ, so the states can
be told apart without colour. The tokens are in `shared/states.css`, and all three variants use that file.

| State | UA label | Icon | Colour (light / dark) | Next actor |
|---|---|---|---|---|
| queued | в черзі | hollow circle | grey `#6f7787` / `#9aa2b1` | rig (dispatcher) |
| waiting | чекає | clock | slate `#53698f` / `#8fa6d0` | another task |
| working | працює | play triangle (pulses) | blue `#1f5fd6` / `#6ea0ff` | rig (room) |
| reviewing | на рев'ю | eye | violet `#6d35d4` / `#b393ff` | rig (reviewer / gate) |
| mergeable | можна зливати | merge fork | green `#137a3a` / `#4cd17e` | rig if auto-merge is on, else **owner** |
| merged | злито | filled check | muted green `#4a7565` / `#86b3a1` | nobody |
| needs me | потребує мене | diamond with "!" | amber `#b45f00` / `#ffb23e` | **owner** |
| given up | rig здався | octagon with "x" | red `#c42121` / `#ff6b6b` | **owner** |
| paused | пауза: <reason> | two bars | teal `#0b6f84` / `#4cc3d6` | whoever lifts the pause |

An umbrella (a task with `blocked_on: split into ...`) does not have a state of its own. It shows the
**stage bar** instead: one segment per stage, coloured by that stage's state, plus "N з M злито". An umbrella
closes itself when its last stage merges, or says why it has not.

The following are **sub-indicators**, not states. They explain a state, and they never compete with it:

- **check** (`check_state`): green / red / unmeasured / not run, shown with `check_line` beside it.
- **review**: verdict per round. The `same_model` flag ("ТА САМА МОДЕЛЬ") marks a round in which the reviewer
  was the author's model.
- **spend**: last-chance $ (orange, the pay-as-you-go rung) and lead $ (slate, split/scout/review on the lead
  lane).
- **lane and model** per room, with model switches drawn as `reasoning → plan-paid`.

#### The mapping rule

The function is `task_state(task_file, latest_room, goal_record, policy) -> (state, next_actor, reason)`. It
lives in one place, server-side (rigcore.panel), and every page reads its answer. The first rule that matches
wins:

| # | State | Matches when (rig records) | Reason line shown |
|---|---|---|---|
| 1 | merged | the task file is in `done/` with `merged_sha`, or the goal record has `merged`/`merged_commit` and the room's tags have `merged` | "злито в `future` як ca4197a, 2 жовт" |
| 2 | needs me | any of these: (a) the latest room is `waiting_for_confirmation` (`pending_action`); (b) the room has an open `ask_user_v2` question (`ask_open`); (c) `blocked_on` starts with `wants a split by a person`; (d) the scout plan says `needs clarification` (*after rig-bridge-2026-10-04-a-scout-...*); (e) the task is a decision or verdict task: every box is ticked (`bkt_wantsVerdict`), front matter `kind: decision`, or `blocked_on` names the owner | the question itself / "chose B over C - decide whether C is wanted" / "4 of 4 boxes ticked - accept or reopen" |
| 3 | given up | any of these: (a) `audit_hold` is set ("другий порожній прогін - потрібна людина"); (b) the latest room's verdict is `stranded` / `held_gave_up` (room-outcome-audit passed 20 attempts or 6 h); (c) the review loop is exhausted (`review_stop`, or `review_rounds` over the limit) and no rung is left on `model_ladder`; (d) the latest room ended `partial`/`blocked`/no-commits, no room is live, and nothing is scheduled | room-failures `ending` + the room's own words, e.g. "partial · прогін червоний: 3 failed / 446 passed" |
| 4 | paused | the latest room is `paused` by a person, or dispatch is held for this task: lane pause (`lane_pause()`), breaker, project automation off, a daily cap (`model-daily-cap`), or the owner's hold | "квота lane review вичерпана - відновиться о 02:00 UTC" |
| 5 | working | a room is `running`/`idle`, or the rig has scheduled its next step: an auto-fix round sent (`auto_fix_rounds`), an escalation (`escalated_lane`), or a room-outcome-audit retry (verdict `retrying`) | "кімната працює · reasoning · 40 с тому" / "авто-фікс, раунд 2, lane strong" |
| 6 | reviewing | the room finished with commits, and a review is requested or running, or the gate or check is measuring the current head (`check_state` unmeasured + scheduled, `validate`/`test` pending) | "рев'ю, раунд 2 · strong · kimi-k3" |
| 7 | mergeable | `merge_ok` is true and the check is green on the current head (or no `check:` is declared) | auto-merge on: "зіллється само через 12 хв" (rig); off: "авто-злиття вимкнене для libs/@foundation" (owner) |
| 8 | waiting | `depends_on` names an unmerged task, or `blocked_on` is a non-owner reason | "чекає pie-js-12-s2 (rig здався)" - the blocker's own state is shown, so a chain that waits on a dead stage is visible |
| 9 | queued | none of the above: an open file with no room | "в черзі #3 · або: чому не взято - пул: 2 кімнати на проєкт" |

Why needs-me comes before given-up: if a room that is failing asks a question, the question is what unblocks it.
Why paused comes before working: a running room whose lane is out of quota is not making progress, and saying
"працює" would be the false confidence the 2026-09-29 rooms showed.

**next_actor** is computed alongside the state. It is `owner` for needs-me, given-up and mergeable-with-auto-merge-off,
and in those cases only. The inbox is exactly `next_actor == owner`. That is the count on the badge. It replaces
today's count by state (rig-panel-2026-09-29-the-inbox-counts-the-rigs-own-work-as-mine).

### 1.3 Inbox card types and their actions (acceptance c)

Every card has the same parts: a type icon, the task id with its project, the state chip, **one reason line**,
the actions, and how long it has waited for the owner. Primary actions are buttons. Destructive actions sit
behind a second step. No action button sits inside a clickable header. That nesting is audit finding 2,
the misclick that marked 212 notices as read.

| Card | When | Actions | API |
|---|---|---|---|
| **Питання кімнати** (ask) | the room called `ask_user_v2` (question, ≤6 options, `multiple`, `default`, `wait_minutes`) | one button per option (checkboxes + "готово" when `multiple`); "відповісти текстом"; the default and its deadline are shown ("без відповіді за 24 хв візьму: ...") | **new API** `POST /api/ask {cid, choice:[i], text?}` → the bridge answers exactly as the Telegram `r:<i>` callback does and edits the Telegram message to "відповіли в панелі". This also needs the bridge to keep `ask_open` per cid, not only per Telegram topic binding. Free text works today via `POST /api/send` |
| **Дозвіл** (sandbox confirmation) | the room is `waiting_for_confirmation` | дозволити / відмовити (+ reason) | `POST /api/confirm {cid, accept, reason}` - **exists** |
| **Рішення** (decision task) | `kind: decision`, or `blocked_on` names the owner (pie-js-21, pie-js-22, kontrl-prod-28, rig-host-32) | "записати рішення" (text, appended to the task file and committed), then "запустити"; "закрити як зроблене" | write the decision: **new API** `POST /api/dash/task-note {project, task, text}`. Dispatch: `POST /api/dash/task action=dispatch` - **exists**. Close: `POST /api/dash/task-hold action=close` - **exists** |
| **Вердикт** (every box ticked) | `bkt_wantsVerdict` (pie-js-07) | "прийняти й закрити"; "не зроблено - повернути з приміткою" | close: `task-hold action=close` - **exists**. Reopen with a note: **new** `task-note` + `task-hold action=clear` (exists) |
| **Розбити** (wants a split by a person) | `blocked_on: wants a split by a person: ...` | "хай lead розіб'є ще раз"; "розбити вручну" (opens the file); "запустити цілою" | **new API** `POST /api/dash/task {action:"split"}` → `rigcore.split.plan(force=True)`; editing the file is **new** (today `/api/dash/task` returns `raw` read-only); dispatching it whole needs `blocked_on` cleared - **new** |
| **Уточнити** (scout: needs clarification) | the scout plan has open questions or no check (*depends on rig-bridge-2026-10-04-a-scout-plans-...*) | one text field per open question; "відповісти й запустити" | **new API** `POST /api/dash/task-clarify {project, task, answers}` |
| **Rig здався** (given up) | state given up | "з чистої бази" (re-run from scratch); "продовжити кімнату" (when the room still exists); "скинути позначку й спробувати ще раз"; "розбити"; "закрити"; the ending, the room's own words and base_note shown above the buttons | from scratch: `POST /api/dash/task {action:dispatch, from_scratch:true}` - **exists** (no button today). Continue: `POST /api/dash/room action=continue` - **exists**. Clear mark: `task-hold action=clear` - **exists**. Close: `task-hold action=close` - **exists**. Split: **new**, as above |
| **Злиття** (merge decision) | mergeable and auto-merge is off or was refused, or the review refused and the rig has no rung left | злити; залишити гілку; незалежний рев'юер; повернути дефекти; дозволити попри рев'ю (recorded as overruled, visibly); зауваження в окрему задачу; зупинити авто-злиття | `POST /api/decide action=merge/park/reviewer/fix/overrule/task/minors/automerge_stop` - **exists**; the result comes from `GET /api/decide/result`. Apply/reject a conflict proposal (`cfapply`/`cfreject`): **new** |

### 1.4 The Now view: what is happening right now and how it works

The owner asked for this on 2026-10-04. The inbox answers "what needs me". Now answers "is the rig working, on
what, how, and if not, why not". It is a first-class page in every variant (`now.html`). It has five parts.

1. **Why nothing is moving: one line, always at the top.** It is the dispatcher's last decision in words, e.g.
   "Нові кімнати не відкриваються: усі lane, які можна автозапуску, зайняті (3 з 2)". The line is amber when the
   rig is held, and it is hidden when rooms are being opened.
2. **Live rooms.** For each room: the task or stage, the lane and model (with the switches it went through), what
   it is doing now (the last action: the command, the file being edited, the question it asked), calls / refusals /
   tokens / time so far, steps used of this run's budget, and the age of the last event. Rig-owned rooms
   (reviewers, scouts) are listed too, marked "службова", because a stuck reviewer blocks a task as surely as a
   stuck worker does. Real example: f2f056fd, stuck for 38 min.
3. **What the rig itself does.** The past hour and the next few hours, from rig-autodispatch, the gate, the
   bridge and the timers: dispatch decisions, splits (lead), reviews started, check runs, auto-merge countdowns,
   retries scheduled by room-outcome-audit, quota resets and backups. Future events are drawn as planned.
4. **The dispatch queue.** What dispatches next and why, then the held tasks grouped by reason with counts. The
   reasons are rig-autodispatch's own sentences: "2 кімнати вже працюють (ліміт 2)", "кімната cef83df6 у помилці",
   "репозиторій самого rig - запускає людина", "cool-off 24 h". Tasks excluded by an audit mark link to the inbox.
5. **Rig health.**
   - Gateway, canvas and bridge liveness.
   - Quota left per provider, with the reset time ("OpenRouter free 263/1000, скидання 00:00 UTC"; "кредит
     −$0.20 нижче порогу $1 → last-chance через OpenRouter закритий").
   - Lanes short of fallbacks ("code: 3 з 5 ланок через OpenRouter free"; "lead: lane ще немає в шлюзі").
   - Failed systemd units on each host.
   - NFS errors and disk use.

**Room liveness vocabulary.** These use the same icons and colours as the task states, so nothing new has to be
learned. The thresholds come from policy, and the values shown are proposals.

| Room state | Icon / colour | Rule (canvas + records) |
|---|---|---|
| живе | working / blue | `execution_status` running/idle and the last event is under 2 min old |
| тиша N хв | waiting / slate | running, the last event is 2-15 min old. It shows "застрягне через M хв" |
| застрягла | given up / red | running with no event for over 15 min, or canvas `stuck` (with or without an error event) |
| чекає тебе | needs me / amber | `waiting_for_confirmation`, or an open `ask_user_v2` question |
| повтор N о HH:MM | working / blue + time | `error`, and room-outcome-audit is holding it (verdict `retrying`) with a scheduled retry |
| пауза | paused / teal | canvas `paused`, or its lane is out of quota (with the reset time) |
| перевіряється | reviewing / violet | the room finished and the reviewer, gate or check is running on its head |

**Health vocabulary** (`.hl` in `shared/states.css`): ok (green dot), warn (amber triangle), down (red square),
unknown (grey hollow dot). The shapes differ as well as the colours.

**Sources, all of them existing.**

| Part | Source |
|---|---|
| live rooms | `/api/dash/rooms`: status, model, calls, refusals, tokens, spend, verdict, `pending_action`, base_note. The last action comes from the canvas events the bridge already reads for `pending_action()` |
| what the rig does | rig-autodispatch decisions (today only in its journal), goal records (`model_switches`, `clean_rounds`, gate times), the automerge schedule, `room-audit.json` |
| queue | rig-autodispatch's pool summary and its per-task "not eligible" lines |
| quotas | `/etc/litellm/openrouter-credits.json` (`free_left`, `free_limit`, `free_reset`, `left`, `floor`) and `cloudflare-credits.json` (`left`, `limit`, `reset`) on the gateway, plus `guard.json` (`served`, `degraded`) |
| fallbacks | the gateway's lane chains (`config.yaml` model_list, as `gateway_lanes` reads them) |
| failures | `systemctl --failed` on the gateway, devtools and the app host; the NFS counter from the hypervisor (rig_status already gathers these) |

New APIs needed:

- **new** `GET /api/now`: one call that assembles the five parts, cached for 15 s.
- rig-autodispatch writes its last decision as JSON beside its journal line, e.g. `/var/lib/rig-autodispatch/last.json`.
  This is **new**, and small. Without it the "why nothing moves" line would have to parse the journal.
- a small mirror of the credits files and `systemctl --failed` from the gateway host to the panel host, in the
  way usage.json and guard.json are already mirrored. This is **new**.

**Read APIs.** Pages today read `/api/dash/tasks`, `/api/dash/rooms` and `/api/card`. The redesign needs:

- **new** `GET /api/inbox`: the server runs `task_state()` over every open task and returns the cards. One call, not
  one per room. This also fixes audit finding 6.
- **new** `GET /api/dash/task-page?project&task`: the existing `task_detail()` plus the goal records of every attempt:
  `review_rounds_history`, `fix_rounds_history`, `model_switches`, `clean_rounds`, `round_regressions`,
  `check_*`, `model_ladder`, last-chance and lead spend per room, and the automerge checklist. The checklist needs
  the bridge to write `automerge_conditions()` to the goal record each tick, and that is filed as
  rig-panel-2026-09-29-why-not-merged-is-only-visible-from-a-python-shell.
- `/api/dash/tasks` and `/api/dash/rooms` gain `state`, `next_actor` and `reason`. Their other fields stay as
  they are.

### 1.5 The Review section of the task page

The owner asked "where did the review go? it should be on the task page probably". Today the review is a whole
page (`/`: list → files → diff → card). In the redesign it becomes a section of the task page. It is the same
shared component in every variant: `shared/review.css`, styled by each variant's own tokens. It has four parts.

1. **Review rounds.** For each round: the author's lane and model, the reviewer's lane and model, the verdict and
   the findings. A round in which the reviewer was the author's model carries the **"та сама модель"** flag
   (`same_model`). The sample shows it on rounds 2 and 3 of vicus-prod-47: the reasoning and review lanes both
   resolve to nvidia_nim/nvidia/nemotron-3-super-120b-a12b.
2. **Findings anchored to file:line.** A finding links into the diff: `#L-<file>-<line>` scrolls to that line and
   outlines it. The finding is drawn under the line it is about.
3. **The diff viewer.** A file list with +/− counts, "переглянуто" marks and per-file finding counts. Beside it, the
   diff with old and new line numbers, the reviewer's findings and the owner's draft comments inline, and an "add a
   comment on this line" affordance.
4. **The decision.** A note to the room, and four buttons:
   - злити (disabled, with the gate's reason, while the gate is shut);
   - повернути на виправлення (sends the comments and findings back);
   - злити попри рев'ю (recorded as overruled, and visible as such afterwards);
   - відкласти.

**On a phone** the section starts collapsed. The rounds become stacked rows labelled "автор / рев'юер". The file
list shows the current file plus two others, with "ще N файлів". The diff drops the old-line column and wraps long
lines, so nothing scrolls sideways at 360 px.

| Part | API (all exist today unless marked) |
|---|---|
| rounds, findings, models | goal record: `review_rounds_history` (round, model, verdict, findings), `review_models`, `same_model` per round. Read through **new** `GET /api/dash/task-page` (§1.3) |
| file list | `GET /api/files?cid=` |
| diff of one file | `GET /api/diff?cid=&project=&file=` |
| viewed marks | `POST /api/viewed {cid, file, viewed}`; read back with `GET /api/comments` |
| inline comments | `POST /api/comment {cid, project, file, side, line, text}`, `POST /api/comment/drop {cid, index}`, `GET /api/comments` |
| send comments and note to the room | `POST /api/send {cid, note}` |
| злити / повернути / злити попри рев'ю / відкласти | `POST /api/decide action=merge / fix / overrule / park`; the outcome comes from `GET /api/decide/result` |
| independent reviewer, findings to a task, minor items, preview | `POST /api/decide action=reviewer / task / minors / preview` (in the "⋯" menu) |

---

## 2. The variants

All four variants use the same data, states, cards, Review section and APIs. They differ in which question the first screen
answers, and in the look.

### Variant A - «Пульт» (control room, table-first)

**Idea.** Every task is one row. The columns are the questions an operator asks: state, next step, room
(lane · model), check, review, gate, spend, age. Projects are collapsible groups, and stages are indented under
their umbrella with a stage bar. The Inbox is a split view: a queue on the left and the selected card with its
evidence on the right. On a phone it becomes a list and then the card. The task page is a dense header with
four panes (gate, rounds, rooms, attempts). The look is industrial: a condensed DIN face (Bahnschrift) for
labels and a monospaced face for data, on dark graphite or light warm grey. The first screen answers "what is the state of everything".

- **Suits:** an owner who scans a lot at once from a desk and wants every number on one screen. It is the shape
  of CI consoles (Buildkite, GitHub Actions run lists) and incident tools.
- **Strengths:**
  - 45 tasks fit on about 1.5 screens at 1440×900, since a row is 30 px.
  - Sorting and filtering are natural.
  - Keyboard: `j/k`, `enter`, `g i` for inbox.
  - The closest to today's `/tasks` and review list code (grouped tables in panel.js), so it is the cheapest to build and to test.
- **Risks:**
  - It can feel cold.
  - On a phone a row has to collapse to two lines, and columns are lost. The phone shows state, id, reason and
    one sub-line.
  - Density can hide the one row that needs the owner. The mitigation is the amber/red left rule and the "тобі"
    tag on rows whose next actor is the owner.
- **40+ tasks / 6 rooms:**
  - Groups default to collapsed for projects with nothing for the owner. Merged work is hidden behind
    "злито за 7 днів".
  - The 6 live rooms are a fixed strip of 6 compact cells above the table: lane, model, calls, last event age,
    and a flag when waiting on the owner.
- **Now:**
  - an amber "чому не рухається" bar and a 7-cell health strip;
  - a room table whose columns are "що робить зараз", progress (steps of 300 as a meter, commits) and the last
    event age, coloured fresh / quiet / dead;
  - four panes: what the rig does (a log with planned events hatched), the queue with reasons, quotas as meters,
    and fallbacks and failed timers.

### Variant B - «Дошка» (board / cards)

**Idea.** Columns by **who acts next**: Тобі · Rig працює · Чекає · Злито. Each task is a card with its icon,
state colour band, reason line and actions. Projects are filter chips, or optionally swimlanes. An umbrella is
one card with a stage bar, and it opens to show its stage cards. The Inbox is the "Тобі" column grown to full
width: big cards with buttons, the same on desktop and phone. The task page is a stack of cards. The look is
humanist and warm: a rounded humanist face (Candara/Seravek), soft paper in light, deep plum-grey in dark,
and a coloured top band on each card. The first screen answers "what is on whose plate".

- **Suits:** an owner who decides more than he scans, often from the phone, and who asked for "cards, icons,
  colour highlights". Trello and Linear's board are the comparables.
- **Strengths:**
  - The owner's own words map directly onto it.
  - Answering from the phone is easy: one card, full-width buttons.
  - Columns make "who has the ball" impossible to miss.
- **Risks:**
  - 45 cards do not fit, so the board needs per-column caps ("ще 8") and project chips.
  - Cards repeat labels, so you see less per screen.
  - Dragging cards would suggest the owner can move state by hand, which he cannot: the state is measured.
    So there is no drag-and-drop, and the design must not look draggable.
  - It is further from today's code.
- **40+ tasks / 6 rooms:**
  - "Чекає" (11 tasks) and "Злито" are capped and collapsed by default.
  - The "Rig працює" column *is* the room view: each working card shows its room's lane and model, so the 6
    rooms need no separate strip on desktop. On a phone the columns become tabs with counts.
- **Now:**
  - a big "why" card and health pills;
  - one card per room with a progress ring (steps used, or minutes waiting) and its current action in a code
    chip;
  - three cards: what the rig does, the queue, and quotas and reserve as gauges.

### Variant C - «Хроніка» (timeline: what happened and what's next)

**Idea.** Time is the main axis. On Projects, each live task is a horizontal track over the last 48 h. Rooms
are bars, coloured by lane. Review rounds, merges, model switches and give-ups are glyphs on the track. A
**"зараз"** line splits it, and to the right of "now" the rig's scheduled next events are drawn faintly:
auto-merge in 12 min, a retry at 02:00, the next dispatch. The Inbox is a feed ordered by **how long the owner has kept the rig waiting**. The task page is
a vertical story: attempts → rooms → rounds → gate, written as sentences with the evidence folded in. The look is
editorial: a serif for headings and narrative (Sitka/Iowan/Charter), monospaced times, cream paper in light,
ink-blue in dark. The first screen answers "what happened, and what happens next".

- **Suits:** an owner who comes back after hours away and asks "what did the rig do overnight, and what is stuck".
  It is the shape of incident timelines and deploy histories.
- **Strengths:**
  - It is the only variant that shows *pace*. A room that has done nothing for 3 h, a review loop on round 12,
    and an escalation ladder are all visible at a glance.
  - Scheduled future events answer "when will it act by itself" without a click.
  - The task page reads like the post-mortems the owner already values in closed tasks.
- **Risks:**
  - It needs per-event timestamps from several records (actions.log, goal records, room-failures). This is the
    most server work.
  - Tasks with no events (queued, waiting) have nothing to draw, so they fall back to a plain list under the tracks.
  - On a phone the horizontal axis must turn vertical.
  - It is the hardest variant to test.
- **40+ tasks / 6 rooms:**
  - Only tasks with an event in the window get a track, about 15 of 45. The rest are a compact list grouped by
    state.
  - The 6 rooms are the 6 tracks with a live bar touching "зараз". They need no separate view.
- **Now:**
  - a short "weather report" paragraph: liveness, quotas and failures in one sentence each;
  - room tracks over 2 h back and 3 h ahead, plus a "сам rig" track for dispatch, gate, quota-reset and backup
    events;
  - three columns: why it is not moving, what the rig will do by itself, and quotas.
  - This is the variant where Now fits most naturally, because its projects page already is a "now" line.

### 2.4 Variant D - «Гібрид» = B «Дошка» plus what was missing

**Idea.** The owner found B the lightest and clearest, "but something is missing there". D keeps B's look and feel
exactly: it loads `variant-b/b.css` and keeps the paper, the cards, the whitespace, the humanist face and the
calm hierarchy. `variant-d/d.css` adds only what B lacked, in B's own visual language and not with A's density.

| Added to B | Where | Taken from | Why (scores are the visual review's) |
|---|---|---|---|
| **Projects with their tasks and stages.** Each project is a card holding a light list. Umbrellas show their stage bar, and their stages are indented under them in depends_on order. Each project has a "Злито за 7 днів (N)" row. A desktop toggle switches to a compact table | `projects.html` | A's grouped table, rewritten as B's cards | B scored 2/5 on S4: its stages were scattered across columns |
| **"Why not merged" on every task**, in one line: "умови злиття: прогін червоний 3 failed / 446 passed" | Projects rows, Inbox cards | A's ВОРОТА column | S3 must take one glance, not a click |
| **Now:** the plain-language summary ("weather") above the why card; live rooms with a step ring that always means the same thing (steps of this run's 300); "Далі, за планом" separate from "Щойно"; quotas with reset times | `now.html` | C's weather paragraph; the ring fixed per the review | B scored 4/5 on S2: its ring meant three things, and plan and past were mixed |
| **Task page: "Чому s1 ще не злито"** as the first card, with every gate condition on its own line and the previous attempt's ending | `task.html` | A's gate pane under C's heading | S3 in about 3 s |
| **The full Review section** (§1.5) | `task.html` | new, shared | owner's request |
| Зараз first in the nav; every page listed and wrapping on a phone; the uk · en switch | all | owner answers 2 and 9 | - |

- **Suits:** the owner as he described himself: mostly answering from the phone, sometimes scanning at a desk.
- **Strengths:**
  - B's S1 and S5 (inbox and phone, 5/5 and 4/5) are untouched.
  - Its weak S4 and S3 are filled with A's proven answers.
  - It is the only variant that both reviewers' preferences converge on.
- **Trade-offs to think about** (the owner: "but still to think about"):
  - **Less on one screen than A.** On a desk, pie-js's 25 tasks take about 2.5 screens in D against about 1 in A.
    The "компактна таблиця" toggle is the escape hatch, and it means building and testing two renderings of one
    list.
  - **Two style sheets.** D depends on B's CSS. A change to B is a change to D. In production that is one
    stylesheet, so this is a mock-only concern.
  - **Cards cost height.** The "ще N" folds (e.g. "ще 3: i18n-15 · test-14 · test-15") keep a project short, but
    they hide rows until a tap. A shows everything.
  - **Build cost sits between A and B.** The list is a grouped tree like today's `/tasks`, so it is reusable. The
    cards and the phone layout are new.

### 2.5 What changed in A, B and C after the visual review

The review's top fixes (`visual-review.md`, "Top fixes") are all done, in all three variants.

1. **Shared `.you` renamed to `.tag-you`.** This fixes A's unreadable "ТОБІ 19" ticker, A's solid-amber room cells
   and B's near-black Тобі column in dark mode.
2. **Buttons on a state colour** take their text colour from `--on-go`, `--on-needs`, `--on-working` and
   `--on-gaveup`. That is white in light and dark ink in dark. "Злити", "дозволити" and "прийняти" are ≥ 4.5:1 in
   both themes.
3. **No sideways scroll at 390 and 360 px.** It was measured on every page, in both themes, with the Review section
   open and closed.
   - A's task rows and tables collapse to stacked cards, and the stray "—" lines are gone.
   - C's timeline turns into a vertical list of events under 720 px, as this document promised.
4. **C's overprinting is gone.**
   - "зараз" sits on its own row under the hour ticks.
   - Captions are clipped to their bar, on a background of their own.
   - Earlier rooms are paler through their fill, not through opacity.
   - The right-edge glyph is no longer cut.
5. **Every inbox item can be acted on.**
   - C shows all 19 items in the promised "longest-waiting first" order.
   - A's queue is no longer a fixed-height box cut mid-row, and on a phone the open card comes before the queue.
6. **The phone nav wraps** into rows in A, B and C (and D), so no page hides off-screen.
7. **Small grey text is ≥ 4.5:1**, and the smallest text is ≥ 11 px (chips, tags, codes and severity marks have a
   floor). The harness found no contrast failure on any of 102 page renders.
8. **Mock scaffolding removed:** A's "інші типи карток · зразки" is gone. C's "що rig зробить сам" no longer lists
   the past 22:02 split.
9. **Wording.**
   - "зайнято 3 при ліміті 2", not "3 з 2".
   - автозлиття and автофікс as one word.
   - "перевірка" for check, "за замовчуванням" in full.
   - A dash (—), not a spaced hyphen.
   - "Хто діє далі" replaces "Хто має м'яч".
   - "19 справ чекають на тебе".
   - "Rig працює, але нові кімнати не відкриваються".
   - "Умови злиття" replaces the calque "ворота".
10. **Fonts and the ring.**
    - Every stack now runs from the designed Windows face to the phone's own:
      - sans: system-ui, -apple-system, Roboto, Noto Sans;
      - serif: Iowan, Charter, Noto Serif;
      - mono: ui-monospace, SF Mono, Roboto Mono, Noto Sans Mono.
    - The shots in `shots-v2/` are rendered on the fallback, Liberation, which is what a phone-like environment
      shows. The look is judged there.
    - B's and D's progress ring now means one thing: steps of the run. Minutes waiting are written as text.

Also fixed from the per-page lists:
- A's "check" column now truncates and no longer runs into the review column, and the gate reason wraps to two
  lines.
- A's event-age colours no longer share amber between "waiting for you" and "quiet".
- C's "Чому s1 ще не злито" comes first on a phone.
- C's legend says "наведи або торкнись".

### 2.6 Revision 3: the second review's must-fix list

**The measurement.** The v2 harness compared `scrollWidth` with `innerWidth`. Phone emulation stretches
`innerWidth` to fit the content, so that check always read 0. `shots-v4/harness/check3.py` runs the reviewer's own
`MEASURE` (`shots-v3/harness/shot.py`), with these changes:

- it compares `scrollWidth` with the **set** width (390 or 360), as the reviewer's `ovf.py` does;
- it measures each page twice: as loaded, and again with every fold and the Review section open;
- it takes screenshots only after both measurements, because a full-page capture resizes the emulated viewport.

| # | Must-fix | Done |
|---|---|---|
| 1 | No sideways scroll (D and B task, A projects) | `.twocol`, `.hero` and A's room strip use `minmax(0,1fr)`. Page width equals the set width on every page, at 390 and 360, with everything open |
| 2 | A readable phone diff | Rows are a CSS grid, not a fixed table. Line numbers never wrap. Code takes the full width: 43 characters per line at 360 (measured). Long lines scroll sideways **inside the code box only**, with a "перенос рядків" toggle |
| 3 | The phone decision box, and a disabled «злити» | The note is full width and the buttons go under it (314 px at 360). «злити» is a real `disabled` button, and the mock posts nothing for it (measured) |
| 4 | Findings land on lines | Both findings, :101 and :188, are rendered diff lines. Tapping one opens Review, selects its file, scrolls to the line and outlines it (measured at 360) |
| 5 | The one-line merge conditions | `.gate-line` is a block of inline text, so it wraps as a sentence. In the compact table it is its own column |
| 6 | Everything counted is reachable | Every «ще N» in D (projects, inbox) and B (projects, inbox, task) is a `<details>` holding its N items as links or rows. «Злито за 7 днів (N)» holds N rows |
| 7 | The compact table | A real 44 px two-line table, the **desk default** for Projects. It is built from the same row component as the phone list, and "список" switches to the cards |
| 8 | 44 px tap targets | Under `@media (pointer:coarse), (max-width:720px)` every control is ≥ 46 px. The phone check reports 0 controls under 44 on all 32 phone renders. The whole task row is one link (an overlay `rowlink`). In-row buttons move off the row on a phone |
| 9 | Phone navigation | A sticky bottom bar on every page: Зараз · Потребує мене (badge) · Проєкти · ще. «ще» holds Задача, Стенд, Провайдери, Налаштування, the theme and the language. The top nav is hidden on a phone |
| 10 | After an answer | The tapped option is marked (`aria-pressed`, a green ring; no touch `:hover`). «Надіслано: … · скасувати (10 с)» appears, with a line saying the Telegram message was edited. The inbox badge drops 19 → 18. When the undo window ends, the card leaves. Undo restores everything |

Also in this pass:
- **Row height: 44 px.** The desk table rows measure 45 px with the border. Phone rows put «тобі» and the age on
  the id line, with the reason and the gate reason on one line each: median 57 px, at most 74 px.
- **Review on a desk** is open by default, with the decision buttons in its head row.
  - The reviewer asked for them "in the summary line". They sit **beside** a toggle button instead, not inside a
    `<summary>`, because a button inside a clickable header is the nested hit-area pattern behind the 212-notices
    incident (2026-09-29 UX audit, finding 2).
  - On a phone the section starts closed, and the same buttons stay visible in its head.
- **Smaller fixes.**
  - Now's queue is split into «Готові» (№ 1, № 2) and «Тримаються» (with "25 задач").
  - Quotas say «лишилось 263 з 1000 · скидання через 23 год 35 хв».
  - The pf-03 room card has «дозволити / відмовити».
  - The stage list stacks on a phone.
  - The rounds have «ще 7 кіл».
  - The task page answers the room's question in place.
  - Route pills no longer look broken when they wrap.
  - The theme button's first tap pins the theme already shown, so it never flashes light in the dark.
  - B's title is «Хто діє далі».
  - C's desk timeline labels pass contrast.

| Variant · page | 1440 light | 1440 dark | 390 light | 390 dark | 360 light | 360 dark |
|---|---|---|---|---|---|---|
| A · now / inbox / projects / task | pass | pass | pass | pass | pass | pass |
| B · now / inbox / projects / task | pass | pass | pass | pass | pass | pass |
| C · now / inbox / projects / task | pass | pass | pass | pass | pass | pass |
| D · now / inbox / projects / task | pass | pass | pass | pass | pass | pass |

"Pass" means four things, all measured on every render:
- the page is no wider than the set width, as loaded and with everything open;
- no text node is below WCAG AA contrast;
- no text is under 11 px;
- on a phone, no control is under 44 px.

The full per-render results are in `shots-v4/check3.json`.

---

## 3. Recommendation: my view and the reviewer's, weighed

**D «Гібрид»: B as the frame, with A's Projects list and gate pane, C's weather summary and "Чому … ще не злито",
and the shared Review section.**

The first round of this document recommended A as the frame, with B's cards on the phone. The operator's review
recommended the reverse: B as the frame, with A's Projects and gate. The owner then said B is the lightest and
clearest, but incomplete. Weighed:

- **Where the reviewer is right.**
  - Most days the owner opens the panel for S1 and S5: what needs me, from the phone, in the dark. A's phone
    pages were the weakest of the three (S5 2/5), and fixing them meant building a second phone UI. B already is
    that UI.
  - The measured scorecard (A 30, B 34, C 25 of 45) agrees with the owner's own reaction.
- **Where my first argument still holds, and how D keeps it.**
  - A table scales to 45 tasks, and it is the cheapest build. D keeps both:
    - its Projects page is A's grouped tree rendered as B's light list, with a compact-table toggle on a desk;
    - its gate pane is A's, one line per condition.
  - A stays the reference for the desk table's columns.
- **What neither argument decides**, and the owner should: how much a desk screen may hold. D shows about 40% of
  what A shows per screen. If the owner finds himself at the desk more than expected, the compact table becomes the
  default there.

The scale argument from round 1 is unchanged, for the record: 45 open tasks in 7 projects, 6 live rooms and 19
inbox items, measured 2026-10-04 00:25 UTC.

---

## 4. Migration plan (acceptance e)

Each slice is a finished working panel. Each is tested tier 3 on LXC 109 and checked live in a browser
(the rule in ui-analysis-needs-a-live-run). Each leaves nothing half-wired. The old pages keep working until
the slice that retires them.

| Slice | What ships | Folds in / retires | Depends on |
|---|---|---|---|
| 1. One state function | `task_state()` in rigcore.panel, with fixture tests for each of the 9 rules and the precedence. `/api/dash/tasks` and `/api/dash/rooms` carry `state`, `next_actor` and `reason`. `/tasks` and the review list show the new chip and the reason line | the `bkt_*` buckets in panel.js | - |
| 2. Inbox | `GET /api/inbox`; `/inbox` is Потребує мене (and `/` until slice 2b makes Зараз the first page), with cards for merge, given up, decision, verdict and sandbox confirmation (existing APIs only), plus a collapsed "У роботі rig"; the badge on every page | the review page's "потребує тебе" filter; the old list moves to `/review` | 1 |
| 2b. Now | `/` becomes Зараз, the first page (owner answer 2); `GET /api/now`; rig-autodispatch writes `last.json`; the credits files and failed units are mirrored to the panel host; `now.html` with the why line, rooms (liveness rule and thresholds in policy), the rig's own events, the queue and health | /dash Головне's health line and Кімнати block move here (/dash keeps routing and history) | 1 |
| 3. Questions in the panel | the bridge keeps `ask_open` per cid; `POST /api/ask`; Telegram edited when answered in the panel and vice versa | answering only by a free-form `/api/send` note | 2 |
| 4. Task page with Review | `/task/<project>/<id>` with header, "Чому … ще не злито", stages, rooms, switches and spend, and the **Review section** (§1.5): rounds with author/reviewer model and `same_model`, findings linked to file:line, the diff with file list, inline comments and viewed marks (review.js reused), and the decision buttons; every task link points here; `/?cid=` redirects to it | the whole review page (`/`'s list → files → diff → card), the task modal (`/api/dash/task` modal) | 1; the automerge checklist needs rig-panel-2026-09-29-why-not-merged |
| 5. Projects | `/projects` (`/tasks` redirects): projects → tasks, stages under the umbrella with the stage bar, why-not-dispatched line, live rooms strip, ⚙ automation on its own row | `/tasks`; /dash Кімнати moves to the strip | 1, 4 |
| 6. Split / clarify / decision note | `task-note`, `task action=split`, `task-clarify`, plus their card buttons | the Telegram-only split and clarify flow | 2; the scout task for "clarify" |
| 7. Tidy | /dash keeps Стан rig, Маршрутизація and Історія; the `/review` list is removed; the moved pages are served as static files, not Python strings (rig-panel-2026-09-29-the-panel-server-carries-its-whole-front-end-as-python-strings) | duplicate counts (audit finding 3) | 2-5 |

Slices 1-2 alone answer the owner's main complaint ("not clear where to look and what to do"). Slice 2b answers
"what is happening right now", and slice 3 answers "questions only in Telegram".

---

## 5. The owner's answers (2026-10-04), and what is still open

| # | Question | Answer | Where it shows in the mocks |
|---|---|---|---|
| 1 | Which frame? | "A hybrid along your and the reviewer's lines is fine, but still to think about." D is the proposal, and its trade-offs are listed in §2.4 | `variant-d/` |
| 2 | First page | **Зараз** (Now) | Зараз is first in every nav; slice 2b makes `/` = Зараз |
| 3 | Given up: red or amber | **Red** | unchanged: the red octagon |
| 4 | Default theme | **Follow the system**; the toggle overrides it per browser | `shared/theme.js` (system → light → dark) |
| 5 | Row height | Designer's call; the second visual review decided: **44 px** on the desk and the phone | D's compact table (desk default) and A: 44 px two-line rows; phone rows: tag and age on the id line, median 57 px |
| 6 | Model names | **Full route** (`nvidia_nim/nvidia/nemotron-3-super-120b-a12b`) | everywhere; long routes wrap or truncate, never widen the page |
| 7 | Merged work on Projects | Operator proposal, accepted: per project, a collapsed row **"Злито за 7 днів (N)"** that expands on click; older work only through search or a filter | A and D Projects |
| 8 | Question answered in the panel | **Edit** the Telegram message (buttons removed, "відповіли в панелі: …") | §1.1 rule; slice 3 |
| 9 | Language (operator default) | Ukrainian, with the existing **uk/en switch** kept | D shows the "uk · en" control |
| 10 | Spend (operator default) | **$ only when non-zero or paid** (last-chance, lead) | A Projects lost its column of "0.00"; the ticker shows only the non-zero total |
| 11 | Now thresholds (operator default) | "тиша" after **2 min**, "застрягла" after **15 min**, **overridable per lane** (lead is slow by design) | the note under the rooms on every Now page |
| 12 | Rig-owned rooms on Now (operator default) | Shown **only when stuck or errored**, with a "показати всі службові" toggle | every Now page: the stuck reviewer f2f056fd is shown, the toggle is under the rooms |

**Decided by the second visual review** (revision 3):
- **Row height** is 44 px on both the desk and the phone.
- The **compact table is the desk default** for Projects.
- **Review** stays open on a desk, with the decision buttons in its head row. On a phone it starts closed, with the
  same buttons.

Nothing on this list is open now. Whether D or another frame goes ahead remains the owner's call (§3).

---

## 6. Sample data and its sources

The data was taken read-only on 2026-10-04 at about 00:25 UTC, from these sources:

- `/api/dash/tasks`, `/api/dash/rooms` and `/api/dash/usage` on the panel;
- `run-snapshots/*.goal.json` on LXC 109;
- `/var/lib/review-server/room-failures.jsonl`;
- for Now: the rig-autodispatch journal, the gateway's `openrouter-credits.json` and `cloudflare-credits.json`
  (numbers only), `systemctl --failed` on LXC 104 and 109, the `rig_status` and `gateway_lanes` probes. The mocks contain no keys, tokens, chat ids or topic links.

**Real:**

- the 45 open tasks and their projects, ids, `blocked_on`, `depends_on`, `audit_hold` and "about" lines;
- the room lanes, models, calls, refusals and tokens;
- the merge_why texts and base_note texts;
- vicus-prod-47's 12 review rounds, its model switch reasoning → plan-paid "4 failed rounds", and its
  round_regression "більше червоних тестів: 32 проти 12";
- poster-gen-01's outage switch reasoning → code and its clean round;
- pie-js-25's review blocker (the dummy `pie-element.js`);
- on Now:
  - the dispatcher's "every lane this may use is taken (3 of 2)";
  - the pool "2 eligible, 31 held, 7 audit marks, 5 other" and the held reasons;
  - OpenRouter free 263/1000 with a reset at 00:00 UTC, and the credit −$0.20 below the $1 floor;
  - Cloudflare 10 000/10 000;
  - the four failed units;
  - 57 NFS "not responding" in 24 h, and disks at 83% and 77%;
  - the stuck reviewer f2f056fd;
  - the lane chains.

**Illustrative.** These are plausible, but were not read as such:

- the two room questions (vicus-prod-47-s1 asking about the manual driver; pf-03's sandbox request);
- vicus-arch-46 as "wants a split by a person" and rig-model-63 as "needs clarification" (the scout is not built yet);
- foundation-test-13 as mergeable, and its gate checklist;
- pie-js-15-s3's auto-merge countdown;
- the last-chance spend of $0.41 on vicus-prod-47 (the live `last_chance` week list was empty at read time);
- the pause reasons for pie-js-12-s5 and pie-js-24-s18;
- on Now:
  - each room's "doing now" text and its step counts;
  - the Gemini and NVIDIA quota lines;
  - the queue's top two items;
  - the room liveness thresholds;
  - the event times in the timelines, which are derived from the record timestamps but rounded;
- the Review section's diff lines, file list counts, the owner's draft comment, and the author model gemini/gemini-3.6-flash for rounds after the switch to plan-paid (that lane's first link in the gateway); the finding texts and round verdicts are real;
- the merged-in-7-days rows other than pie-js-12-s1, kontrl-tariff-34, vicus-web-50 and foundation-test-11;
- the clean round shown on attempt 69f6fdf6 (its numbers are pie-js-25's real clean round);
- the `same_model` flag on vicus-prod-47 round 3 (a reasoning-lane reviewer reviewing a reasoning-lane author:
  the model-outcomes rule would flag it, but the record predates the flag).
