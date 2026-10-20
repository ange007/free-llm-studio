---
title: Live review 3 - Зараз, Потребує мене, the task page and Проєкти, as the owner
reviewed_on: 2026-10-04 (renders 07:38-08:03 local, live data)
reviewer: claude-opus-5.5, independent, no prior context; played the owner
pages: / , /inbox , /task?cid=… (three rooms) and /task?project=…&task=… (two umbrellas), /projects - all with ?plain=1
shots: shots-live-3/
---

# Live review 3: the four pages, including the new Проєкти page

I used the panel as the owner would, from the phone first. I formed every finding below from the shots, the
page text and the live APIs. Only after that did I read `live-review-2.md`. Findings marked **NEW** were not in it.

## How this was measured

- **Where.** Headless Chromium (Playwright for Python, through `uv`) on LXC 109, against `http://127.0.0.1:8099`
  with live data. No browser, node or test ran on the workstation.
- **Sizes.** Desk 1440x900 (dpr 1). Phone 390x844 and 360x780, with touch, `is_mobile` and dpr 2.
  - Every page was rendered at every size in light and in dark (`color_scheme`, theme pinned to «як у системі»).
  - Every shot is full-page. Shots wider than 800 px are halved, and all shots are cut at 6000 px.
  - At desk and at 390 light, each page was shot a second time with every `<details>` open (`-open`).
- **Pages and rooms.** The rooms come from `GET /api/inbox`:
  - `task-changes`: 030c6e08, poster-gen-01-warnings-in-the-png. The review returned changes over 3 rounds, with
    7 findings and a 7-file diff (+720 −434).
  - `task-umbrella`: c262813d, vicus-prod-47-no-checkout. An umbrella with 3 stages.
  - `task-ask`: 94b176d9, pie-js-04-pie-path-event. Its room question is the only one the rig knows of. It is now
    closed as stale.
  - `task-umbrella-noroom` and `task-umbrella-s15`: pie-js-12 and pie-js-24-s15. These are umbrellas without a
    current room, opened by `project` and `task`.
  - The task page's Review fold on the phone was opened with its own toggle (`task-changes-p390-*-review-N.png`).
- **The project → task → back flow.** Desk, 390 and 360, light and dark:
  - open the first project;
  - tap its first task;
  - press browser Back.
  
  The task links on Проєкти drop `?plain=1`, so on 109 they redirect to `https://…:8100`. The harness accepts that
  certificate. This is an artifact of the test host, not a panel defect.
- **Checks in the page:**
  - `scrollWidth` against the set width;
  - elements whose right edge passes the viewport;
  - visible text under 11 px;
  - interactive elements under 44 px (this only matters on the phone);
  - WCAG contrast of each text leaf against its first opaque ancestor.
  
  A second script sanity-checked the thresholds by listing the smallest targets and fonts.
- **Safety.**
  - Every non-GET request was aborted by a route on `**/*`. `posted: []` in all runs.
  - No decide, merge, answer, split, send or clear-mark control was touched. The only taps were on folds, the
    bottom bar's «ще», a project row, a task link and the Review toggle.
  - The page HTML and the token were never printed or saved. The `panel-token` meta was removed before each shot.
    Text dumps were redacted and kept in an ignored `.scratch/`.
- **Live data moved during the review:**
  - Потребує мене went 5 → 6 → 5.
  - «rig здався» went 13 → 14 → 15 → 16.
  - The autodispatch switch read off, then «working but lanes full», then off.
  
  Every cross-page claim below comes from API reads made in the same second, or from renders in the same minute.

### Measured matrix (6 page renders × 3 sizes × 2 themes = 36, plus 4 umbrella renders)

| Page | 1440 | 390 | 360 | text < 11 px | phone taps < 44 | contrast fails |
|---|---|---|---|---|---|---|
| Зараз `/` | pass | pass | pass | 0 | 0 | 0 |
| Потребує мене `/inbox` | pass | pass | pass | 0 | 0 | 0 |
| Task (changes) | pass | pass | pass | 0 | 0 | 0 |
| Task (umbrella, with room / without) | pass | pass | pass | 0 | 0 | 0 |
| Task (ask) | pass | pass | pass | 0 | 0 | 0 |
| Проєкти `/projects` (closed and expanded) | pass | pass | pass | 0 | 0 | 0 |

- No page scrolls sideways at any size, closed, with all folds open, or with a project expanded.
- The smallest phone target is 44 px. The smallest text is 11 px: the route pills, the «тобі» and «парасолька» pills,
  and severity chips. Both are exactly at the floor.
- **Code is cut, but not by the page.** In the diff on the phone, long code lines are cut at the right edge of the
  card (`task-changes-p390-light-review-2.png`). Line wrap is off by default, and nothing shows that the line goes on.

## Scorecard

| Scenario | Score | In one line |
|---|---|---|
| **S1** Phone at breakfast: is anything stuck, is anything waiting for me? | **3 / 5** | The headline now names the stuck rooms with links, and the badge «6» counts only what is mine. But the headline changed meaning between renders. Once it said «Rig працює… усі lane зайнято: 2 при ліміті 2» beside «Живих кімнат: 0». The stuck rooms it names are reviewer rooms the owner can do nothing with, one of them titled «рев'ю: --- Рев'ю подивилось…». The fold line says «застрягли 4» where the headline says 2. Below the fold, «Черга» is a wall of raw English |
| **S2** A room asked me a question: find it, understand it, know what answering does | **3 / 5** (partly testable) | No live question exists. The one stale ask is now closed honestly: «питала без тексту питання і вже не працює: питання закрито як застаріле. Варіанти були: …». It sits in a fold marked «тут нічого не треба». But its task page says nothing about the question, and the fold offers no «продовжити кімнату». The answer path itself could not be exercised |
| **S3** Why is task X not merged, and what would merge it? | **3 / 5** | Every page now has a «Зіллється, коли: …» line, and the review row agrees with the verdict (old T1 and T2 are fixed). But three task types break it. **Verdict task:** «Зіллється, коли: ворота відкриються: . Після цього rig зіллє сам.» **Umbrella:** it lists the umbrella's own failed room instead of its stages. **Changes task:** «validate ✓» on «0 ok \| 5 не перевірено», while a finding on the same page says «The validate check is red» |
| **S4** Review a room's diff and findings on the phone, and decide (look only) | **4 / 5** | There is one decision row, at the head of Review, with the same words as the inbox. Findings have «повний текст». Severities are Ukrainian (серйозна / блокер / дрібна). The diff has inline findings and a «переглянуто» file list. What is left: the fold is about 2 500 px down a page that grows to 8 400 px; findings and room reports are English; code lines are cut without wrap; and the buttons are styled differently from the inbox |
| **S5** Does the panel tell one consistent story? | **3 / 5** | The counts now agree: `/api/now`, `/api/inbox` and `/api/projects` all gave 6 / 16 / 44 in the same second. But there are new contradictions. Зараз «Черга» lists poster-gen-01 (needs me) and foundation-test-13 (rig gave up) as «Готові №1, №2 — візьме, щойно звільниться місце». Umbrellas show «парасолька, етапів: 0» while their stages exist. «Кіл автофіксу: 1» sits beside «кіл: 3». Raw English remains on every page |
| **S6** How is project X doing? (new) | **3 / 5** | The desk table is the best screen in the panel: per project, the open-state chips, what is running, the last merge, the oldest wait on me, and a «Закриті: 20 за 7 днів» fold. On the phone it is a clean card stack. But Back from a task re-collapses the project and drops your place, and the task page's project link goes to the top of `/projects`. Expanding a project puts three live automation controls above its tasks. 5 of 12 projects are empty rows. Umbrella and stage links are broken for pie-js-12, pie-js-15 and pie-js-14 |

## Defects per page, ranked

### Зараз (`/`)

| # | Sev | Defect | Shot | New? |
|---|---|---|---|---|
| Z1 | **must** | **The queue says it will take tasks that are waiting on me or that it gave up on.** «Черга · Готові — візьме, щойно звільниться місце: № 1 components/poster-gen / poster-gen-01-warnings-in-the-png, № 2 libs/@foundation / foundation-test-13-app-kernel-startup-crash». On the inbox and the task page, poster-gen-01 is «правки після рев'ю · Далі: ти» and foundation-test-13 is «rig здався». Which is true decides whether the owner must act | `now-p390-light.png`, `now-desk-light.png` vs `inbox-p390-light.png` | NEW |
| Z2 | **must** | **«Тримаються — чому» is raw English, 11 rows:** «room(s) 4fa9bb5f, 9a484c74 working there (limit 2)», «a room has already worked it and left the file untouched (told as c0c54265) - room-outcome-audit's own rule is that a second empty run wants a person → твоя черга», «dispatched 8.7 h ago (cool-off 24 h) - a machine does not re-send…». On the phone it fills about 2 screens | `now-p390-light.png` (tiles 2-3 of the page) | NEW (it appeared when autodispatch came on) |
| Z3 | high | **The headline is not stable, and it contradicts itself.** At 07:40 and 07:51 it read «Автозапуск вимкнено…». At 07:48 it read «Rig працює, але нові кімнати не відкриваються. Живих кімнат: 0, 2 застрягли» with the card «Усі lane, які можна автозапуску, зайнято: 2 при ліміті 2». `/api/now` gave `why.code: lanes_full, active 2, max 2` at the same time. Two lanes "taken" with zero live rooms reads as broken. The sentence is also ungrammatical («які можна автозапуску») | `now-desk-light.png`, `now-p390-light.png`, `now-p390-dark-more-sheet.png` | NEW |
| Z4 | high | **The stuck rooms in the headline are rooms the owner cannot act on:** two reviewer rooms, stuck for 470 and 538 minutes. One is still titled «рев'ю: --- Рев'ю подивилось цю гілку й просить правок. Це не». The fold line says «застрягли 4» where the headline says 2 | `now-p390-light.png` | old N8/Z2 not fixed; the count mismatch is NEW |
| Z5 | med | **Jargon on the first screen:** «lane», «canvas», «знімок витрат», «дзеркало конфігу», «таймери: збоїв 1», «Перемикач у /etc/rig-autodispatch.conf». Quotas: «last-chance через OpenRouter закрито», «Lane без запасу · усі lane мають запас», «model-autoroute-apply.service». Room cards: «strong · nvidia_nim/moonshotai/kimi-k3» | `now-p390-light.png`, `now-desk-light.png` | old Z3, not fixed |
| Z6 | med | «OpenRouter кредит −$0.20»: a negative balance with no colour and no "what this means". «чекає квоту openrouter» sits under Cloudflare AI | `now-desk-light.png` | NEW |
| Z7 | low | «Що робить rig · Далі» still has three rows at «00:00», and two of them say the same thing | `now-p390-light.png` | old Z6, not fixed |
| Z8 | low | Grammar: «1 живих», «36 s тому» (English unit) | `now-p390-light.png` | old Z5, not fixed |

**What works:**

- The headline names stuck rooms as links.
- The «ще N: інші · застрягли · пауза · помилка» fold.
- Errors fold behind «текст помилки» with a Ukrainian cause. The key is masked.
- The «ще» sheet holds 8 items, each 206x46.

### Потребує мене (`/inbox`)

| # | Sev | Defect | Shot | New? |
|---|---|---|---|---|
| I1 | **must** | **The gave-up line is still one sentence for different endings.** About 12 of 16 cards read «Другий порожній прогін: кімната не змінила файл задачі. Потрібна людина.»: <br>• kontrl-ts-16e: its room ended in a gateway auth error («Ключ не прийнято», on Зараз). <br>• foundation-test-13: its room got «рев'ю просило правки». <br>• foundation-test-12: the room «сказала done, але прогін не виміряно». <br>The owner cannot choose between «з чистої бази», «продовжити», «скинути позначку» and «розбити» from a false cause | `inbox-p390-light.png`, `inbox-desk-light-open.png` | old I2, partly fixed (pie-js-04 and pie-js-24-s18 now get their own line) |
| I2 | high | **Raw English in owner text:** <br>• the decision card («two deliberate reboots of serv1 … `echo c > /proc/sysrq-trigger` w», cut mid-word); <br>• «кімната сама каже: partial - Fixed the document.title…»; <br>• «validate: 3 ok, 3 FAIL (packages/…)» | `inbox-p390-light.png` | old I4, not fixed |
| I3 | med | **The «правки після рев'ю» card counts two different things with one word.** «Кіл автофіксу: 1» is followed by «рев'ю просило правки (кіл: 3)» (poster-gen-01), and by «(кіл: 2)» (pie-js-13). The owner reads these as a contradiction | `inbox-p390-light.png` | old I5, worse |
| I4 | med | **The gave-up card has 5 buttons, and nothing says what each does:** «з чистої бази», «продовжити» (disabled, «кімнати немає»), «скинути позначку, спробувати ще раз», «розбити», «закрити». «позначка» and «чиста база» are rig words | `inbox-p390-light.png` | old I7, not fixed |
| I5 | med | **«Злиття 3» heads three cards none of which can merge without overruling review.** The first button on each is «повернути на виправлення». A heading «Правки після рев'ю» would match | `inbox-p390-light.png` | NEW |
| I6 | low | A verdict card says «Усі пункти (4) позначено: прийняти чи повернути?» but never shows the 4 items, and its task page does not either. It has waited 24 days | `inbox-p390-light.png`, `projects-p390-light-to-task.png` | NEW |
| I7 | low | «Припущення scout і закриті питання · 1, тут нічого не треба»: «scout» is jargon. A closed question («питання закрито як застаріле») is filed under "nothing to do" | `inbox-desk-light-open.png` | NEW |

**What works:**

- The badge is now 6, decisions only, and the page line separates them: «Рішень: 6 · rig здався: 16».
- The filter chips.
- No false «кімната зараз працює» reasons remain.
- The decision card has «записати рішення / запустити / закрити».

### Task page (`/task`)

| # | Sev | Defect | Shot | New? |
|---|---|---|---|---|
| T1 | **must** | **The umbrella's «why not merged» is about the wrong thing.** vicus-prod-47 is split into 3 stages. Its file says «do not dispatch this file itself». Yet the page says: <br>• «Зіллється, коли: рев'ю схвалить правки (блокерів 1, знахідок 1). Після цього rig зіллє сам», judged on the umbrella's own room c262813d; <br>• it offers «з чистої бази / продовжити / розбити»; <br>• its Review fold offers «злити попри рев'ю». <br>For an umbrella the answer should be «зіллється, коли злиті всі 3 етапи (0 з 3; s1 і s2 — rig здався)» | `task-umbrella-p390-light.png` | NEW |
| T2 | **must** | **The verdict task's merge line is an empty template:** «Зіллється, коли: ворота відкриються: . Після цього rig зіллє сам.» Its Review fold shows only disabled buttons. A verdict task has no branch; the line should say «закриється, коли ти приймеш 4 пункти» | `projects-p390-light-to-task.png` | NEW |
| T3 | high | **«validate ✓» on a check that checked nothing.** «validate: 0 ok \| 5 не перевірено (demo/ajax.php…)» gets a green tick. On the same page, round-3 finding 2 says «The validate check is red: 'REFUSED demo/ajax.php: no such file in the tree'» | `task-changes-p390-light.png`, `task-changes-p390-light-review-0.png` | NEW |
| T4 | high | **The attempts list contradicts itself.** «Спроби · найновіша згори» puts 51a2492b (3 жовт.) on top, but marks 030c6e08 (2 жовт.) «поточна». The why block calls 51a2492b «Попередня спроба», although it is the newer one. The owner cannot tell which branch the review and diff belong to | `task-changes-p390-light.png` | NEW |
| T5 | high | **Findings, room reports and the about line are English.** Examples: «require_safe() wraps every include…», «Task completed: Fixed warnings…», «All four fixes verified working…». pie-js-04's about line is still cut mid-word («the overlay reports what i»). Rounds 1-2 show «модель не збережена» as the author | `task-changes-p390-light-review-0.png`, `task-ask-p390-light.png` | old T4/T8, partly fixed (full text and Ukrainian severities now exist) |
| T6 | med | **The tautology on the umbrella card:** «Остання кімната завершилась помилкою: Кімната завершилась помилкою.» | `task-umbrella-p390-light.png` | NEW |
| T7 | med | **The ask task page still contradicts itself:** <br>• «рев'ю ✓ схвалено» beside «прогін · не виміряно: комітів ще немає»; <br>• «ворота ✕ … 12 вже червон(а/і) там, не нові» still blocks, without saying why; <br>• the typo «з канонічною теккою»; <br>• «База: база: future - рання кімната 819c0fc8 … кімната сама сказала: blocked … (контрольний коміт не кращий: не виміряно проти не виміряно)». <br>The closed question is not mentioned anywhere on the page | `task-ask-p390-light.png` | old T6/T8, not fixed |
| T8 | med | **Reading code on the phone.** The diff does not wrap by default, and long lines are cut at the card edge with no scroll cue. The highlight stops at the text width (a ragged band). Removed lines have no line numbers | `task-changes-p390-light-review-2.png` | NEW |
| T9 | med | **The decision buttons look different on each surface.** In the inbox, «повернути на виправлення» is a filled green primary and «злити попри рев'ю» is grey. In the task Review, the first is an orange outline and the second a red outline. Same words, different weight | `inbox-p390-light.png` vs `task-changes-p390-light-review-0.png` | NEW |
| T10 | low | Grammar: «2 знахідок відкрито», «ще 4 файлів», «кіл 3». «ворота», «гігієна», «validate» and «База: база:» are still unexplained | `task-changes-p390-light-review-0.png` | old T11, not fixed |
| T11 | low | Desk: «Спроби» still sits in the right third, with empty space to its left | `task-changes-desk-light-open.png` | old T9, not fixed |

**What works:**

- «Чому X ще не злито» with «Зіллється, коли: …» on ordinary tasks.
- The review row agrees with the verdict.
- One decision row at the head of Review, with the disabled «злити» explained in its `title` and by the checklist.
- «повний текст» on findings.
- The inline anchored findings in the diff.
- «Кола рев'ю: хто писав і хто перевіряв».
- «переглянуто 0 / 7».
- Hygiene paths are decoded (no more octal escapes).

### Проєкти (`/projects`) - new

| # | Sev | Defect | Shot | New? |
|---|---|---|---|---|
| P1 | **must** | **Back from a task loses your place.** After open project → tap task → browser Back, the project is collapsed again and the page is at the top (`back_open_details: 0` at all 5 size/theme combinations). The open set lives only in memory. The task page's own project link (`components/pie-js` in the hero) goes to `/projects` with nothing open. On a phone with a 24-task project, every round trip means re-opening and re-scrolling | `projects-p390-light-expanded.png` → `projects-p390-light-to-task.png` → `projects-p390-light-back.png` | NEW |
| P2 | **must** | **Umbrellas and their stages are not linked for 3 of 4 pie-js umbrellas.** pie-js-12 and pie-js-15 say «парасолька, етапів: 0» and «rig здався», but pie-js-12-s2..s5 and pie-js-15-s3 exist as separate rows. pie-js-12-s5 is even the project's «Останнє злиття». pie-js-14 also says «етапів: 0» while «split into stages pie-js-24-s05..s14». `/api/projects` gives `stages: 0, parent: ""` for them. Only pie-js-24-s15 nests its 5 stages correctly | `projects-desk-light-expanded.png` | NEW |
| P3 | high | **Live settings sit above the task list.** Opening a project shows «Автоматизація [авто-злиття ▾]», «Кімнат паралельно [2 кімнати ▾]» and a black «✓ безпечно паралельно» toggle before any task. These are writes. A thumb that opens the project to read can switch a project's merge policy. Put them behind a «налаштування проєкту» fold | `projects-p390-light-expanded.png` | NEW |
| P4 | high | **The «what is it about» lines are English and sometimes junk.** Examples: «Phase 3's sticker and font work needed…», «Salvage of the failed room: /opt/data/cloud/mega/Domains/.salvage/…tar.gz», and «1.» as the whole about line (pie-js-24-s15-s4 and s5). «Чекає: split into stages … - do not dispatch this file itself» shows the raw blocked_on | `projects-desk-light-expanded.png`, `projects-p390-light-expanded.png` | NEW |
| P5 | med | **5 of 12 projects are empty rows** («відкритих немає», 0 tasks, no merge), yet the page line counts «проєктів: 12». On the phone they take about 2 screens. Fold them into «ще 5 без задач» | `projects-p390-light.png`, `projects-desk-light.png` | NEW |
| P6 | med | **An umbrella waits forever on a gave-up stage, and nothing says so.** pie-js-24-s15 is «чекає». Its stage s1 is «rig здався · Кімната застрягла», and s2-s5 «Чекає на …s1». The project row shows no "blocked" signal | `projects-desk-light-expanded.png`, `task-umbrella-s15-desk-light.png` | NEW |
| P7 | low | Pills repeat themselves: «потребує мене» + «тобі» on the same row. On desk, the project name column breaks mid-word («components/JQueryFor mStyler-Modern»). «Закриті: 20 за 7 днів, усього 32» is good, but the per-row «що зроблено» folds are English summaries | `projects-desk-light.png` | NEW |

**What works:**

- The desk table (project · open-state chips · Зараз працює · Останнє злиття · Найдовше чекає на мене).
- Per-project state counts that sum to the total (pie-js 2+5+1+12+4 = 24).
- The closed-tasks fold.
- On the phone, the same row reflows into a clean card.
- The «Проєкти» name is the same on desk and phone (old T12 fixed).

### Navigation and bottom bar

- **Phone bar.** «Зараз · Потребує мене · Проєкти · ще», each 98x58 at 390 and 90x58 at 360. «ще» opens a sheet of 8
  items, all 206x46 and on screen. The badges work: the inbox shows 6; Зараз shows the live count, or nothing at 0.
- **The task page highlights «Проєкти»** even when you came from the inbox. That is acceptable, but the inbox → task →
  back path has no "back to inbox" cue other than the browser.
- **The theme and EN controls appear twice on the phone,** in the top bar and in the «ще» sheet (old nice-to-have,
  not fixed).

## Status of live-review-2's 12 must-fix items

| # | Item | Status | Evidence |
|---|---|---|---|
| 1 | Show the question, or close the stale ask | **Fixed** (by closing) | The ask moved to the info fold: «питала без тексту питання і вже не працює: питання закрито як застаріле. Варіанти були: …» (`inbox-desk-light-open.png`). Still missing: a «продовжити кімнату» action, and any mention on the task page (T7) |
| 2 | «Чому не злито» agrees with the review | **Fixed** | poster-gen-01: «✕ рев'ю · правки: блокерів 0, усіх знахідок 2, кіл 3». vicus-e2e-60 API: `review: no / changes, blockers 5`. A new disagreement exists on the validate row (T3) |
| 3 | Say what would merge the task | **Partly fixed** | «Зіллється, коли: рев'ю схвалить правки…; з'явиться прогін тестів; з гілки приберуть зайві файли. Після цього злиття вирішуєш ти» (`task-changes-p390-light.png`). But it is wrong for umbrellas (T1) and an empty template for verdict tasks (T2) |
| 4 | One decision block, one vocabulary | **Fixed** for review decisions | The top card on the task page no longer repeats the review buttons. One row at the head of Review uses the inbox words. Styles still differ (T9). Gave-up tasks show two blocks for two different decisions, which is defensible |
| 5 | The gave-up line reports the actual ending | **Partly fixed** | pie-js-04 and pie-js-24-s18 now have their own lines. About 12/16 cards still say «Другий порожній прогін», including an auth-error room (I1). The umbrella says «завершилась помилкою: Кімната завершилась помилкою» (T6) |
| 6 | Findings readable in full, in Ukrainian | **Partly fixed** | «повний текст» toggle, and severities «серйозна / блокер / дрібна». The finding text is still English (T5) |
| 7 | No false reasons on disabled buttons | **Fixed** | Disabled «продовжити» now says «кімнати немає» only on cards with no room. No «кімната зараз працює» remains in the inbox text |
| 8 | One count for "потребує мене" / "rig здався" across pages | **Fixed** | In the same second: `/api/now` inbox 6 / gaveup 16; `/api/inbox` 6 / 16; `/api/projects` 6 / 16, tasks 44. A different cross-page contradiction is new (Z1) |
| 9 | Stuck rooms reach the headline | **Fixed** | «Живих кімнат: 1, 2 застрягли» with two linked rooms (`now-p390-light.png`). See Z3 and Z4 for what is still wrong with them |
| 10 | Hygiene paths decoded and grouped | **Partly fixed** | Decoded: vicus-e2e-60's 13 `test-results/...` paths come through as plain text. Grouped in the UI: «невідомий файл у корені: 3 ▸ 3». But each item still carries the same sentence in the API |
| 11 | No raw markdown or English in owner text | **Not fixed** | Markdown is gone from the about lines (vicus-prod-47 renders clean). English grew: the Зараз queue (Z2), the decision card (I2), room reports, findings (T5) and project about lines (P4). The mid-word cut on pie-js-04 is still there |
| 12 | The inbox badge counts what is the owner's to answer | **Fixed** | Badge «6». Page line «Рішень: 6 · rig здався: 16». Chips «усі 22 · Злиття 3 · Рішення… 3 · Rig здався 16» |

Of the 12: **7 fixed, 4 partly fixed, 1 not fixed.** These old non-must items are still open:

- the junk reviewer-room title (Z4);
- the duplicate «00:00» plan rows (Z7);
- grammar (Z8, T10);
- the desk «Спроби» gap (T11);
- the duplicate theme/EN controls.

These are fixed: route pills are at 11 px (old T10), and one name is used for the tasks page (old T12).

**New in this review:** Z1, Z2, Z3, Z6, I5, I6, I7, T1, T2, T3, T4, T6, T8, T9, all of P1-P7, and the
count mismatch in Z4.

## New must-fix list (ranked)

1. **The Зараз queue must not list tasks that wait on the owner or that the rig gave up on as «Готові»** (Z1). Either
   the dispatcher really will re-run them, and the inbox must then not say «Далі: ти», or the queue must drop them.
   One of the two pages is wrong today.
2. **Translate or fold the queue's «Тримаються — чому» reasons** (Z2). Use one Ukrainian line per code, such as
   «зайнято 2 з 2 місць», «друга порожня спроба — чекає тебе», «запущено 8.7 год тому, повтор не раніше ніж через
   24 год». Put the raw text behind a fold.
3. **The gave-up line must report the actual ending** (I1, T6). This means auth or gateway errors, review changes,
   "done but not measured" and so on. Use «другий порожній прогін» only for an empty run.
4. **Umbrella pages and rows are about their stages** (T1, P2, P6):
   - «зіллється, коли злиті всі N етапів (k з N; s1 — rig здався)»;
   - no «злити попри рев'ю» or «з чистої бази» on an umbrella;
   - stages linked to their parent for every umbrella (pie-js-12, -14 and -15 today);
   - an umbrella waiting on a gave-up stage shown as stuck.
5. **Keep the owner's place on Проєкти** (P1). Persist open projects in `sessionStorage` or the URL (for example
   `/projects#components/pie-js`). Make the task page's project link open and scroll to that project.
6. **Fix the merge line for verdict tasks** (T2). Say «закриється, коли ти приймеш або повернеш 4 пункти», list the 4
   items, and hide the empty Review fold.
7. **The headline must be stable and self-consistent** (Z3). Do not report «усі lane зайнято 2/2» while the switch is
   off and no room is live. Pick one reason, in one grammatical Ukrainian sentence.
8. **validate ✓ only when something was validated** (T3). «0 ok | 5 не перевірено» is ○ or ✕, never ✓.
9. **Make the attempts list unambiguous** (T4). Newest on top must agree with «поточна» and with «Попередня спроба».
   Say which attempt the review and diff belong to.
10. **Move project automation controls behind a fold** (P3), so reading a project cannot change its merge policy.
11. **Owner text in Ukrainian, or clearly labelled as foreign** (I2, T5, P4). Label room reports, findings and task
    about lines «англ.», and fold them. Translate the decision card's line. Never cut mid-word. Drop junk about lines
    such as «1.» and raw salvage paths.
12. **Explain what the gave-up actions do** (I4). Give each a one-line hint, or one «що це?» popover, for «з чистої
    бази», «продовжити», «скинути позначку», «розбити». Rename «Злиття» to «Правки після рев'ю» in the inbox (I5).

## Nice-to-haves

- Phone diff: wrap long lines by default (or show a scroll cue), extend the highlight to the full row, and number
  removed lines (T8).
- Use one button style for the same decision on the inbox and on the task page (T9).
- Fold the 5 empty projects into «ще 5 без задач» (P5). Fix the mid-word break in desk project names (P7).
- Make the closed ask actionable («продовжити кімнату») and mention it on its task page (I7, T7).
- Show a negative OpenRouter balance in a warning colour, with one line on what it means (Z6).
- Rename or hide the junk reviewer-room title, and say what the owner can do about a stuck reviewer (Z4).
- Merge the duplicate «00:00» plan rows (Z7). Fix the grammar: «1 жива», «2 знахідки», «ще 4 файли», «36 с» (Z8,
  T10). Fix the typo «теккою» (T7).
- Remove the duplicate theme/EN controls on the phone. Add a «назад до Потребує мене» cue when a task page is opened
  from the inbox.
- Add a plain-words glossary for «ворота», «гігієна», «validate», «база», «lane», «scout», «canvas».

## Verdict

The panel is now close to being the owner's daily tool, but it is not there yet.

**Better since review 2.** The mechanics are right:

- the counts agree across all three APIs;
- the badge counts only real decisions;
- stuck rooms reach the headline;
- the review decision lives in one place with one vocabulary;
- findings can be read in full;
- every page passes width, tap-size, font-size and contrast checks at every size and theme;
- the new Проєкти desk table answers "how is project X doing" at a glance.

**What still stops the owner trusting it.** The panel still contradicts itself in places that drive action:

- Зараз's queue promises to run tasks that the inbox says wait on the owner;
- umbrellas are judged on their own failed room instead of their stages, and some lose their stages entirely;
- most gave-up cards give a stock cause instead of the real one;
- a verdict task's merge line is an empty template;
- large blocks of owner-facing text are still raw English.

**The shortest path.** Fix must-fix items 1-6 (queue truth, the queue in Ukrainian, real gave-up causes, umbrella
semantics, keeping the place on Проєкти, verdict tasks). They are data and wording changes on pages that already
have the right layout. Then do one more live pass on the phone.
