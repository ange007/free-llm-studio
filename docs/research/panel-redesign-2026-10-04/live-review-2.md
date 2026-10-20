---
title: Live review 2 - Зараз, Потребує мене and the task page, as the owner
reviewed_on: 2026-10-04 (renders 05:33-05:53 local, live data)
reviewer: claude-opus-5.5, independent, no prior context; played the owner
pages: / , /inbox , /task?cid=… (three rooms), all with ?plain=1
shots: shots-live-2/
---

# Live review 2: Зараз, Потребує мене and the task page

I read the three pages the way the owner uses them, from the phone first. I formed the findings below from the
shots and the live APIs. Only after that did I read `live-review-1.md`. Findings marked **NEW** were not in it.

## How this was measured

- **Where.** Headless Chromium (Playwright, Python) on LXC 109 against `http://127.0.0.1:8099`, with live data.
  No browser, node or test ran on the workstation.
- **Sizes.** Desk 1440x900. Phone 390x844 and 360x780, with touch, `is_mobile` and dpr 2. Each size was rendered in
  light and dark (`color_scheme`), with fresh contexts and full-page shots. At desk 1440 and phone 390 light, each page
  was shot a second time with every `<details>` opened (`-open`). On the phone, the task page's Review section is
  closed by default, so I opened it with its own toggle (`-review`, and viewport crops `-review1..4`, `-screen1..2`).
- **Rooms chosen** from `GET /api/inbox`:
  - `task-changes`: d26bb8f8, vicus-e2e-60. The review returned changes, with 5 blocker findings and a 30-file diff.
  - `task-umbrella`: c262813d, vicus-prod-47-no-checkout. An umbrella with 3 stages and 1 anchored finding.
  - `task-ask`: 94b176d9, pie-js-04. This is the inbox's only room question.
- **Checks in the page:**
  - `scrollWidth` against the set viewport width.
  - Visible text leaves under 11 px.
  - Interactive elements under 44 px. This only matters on the phone.
  - WCAG contrast of each text leaf against its first opaque ancestor background.
  - Elements whose right edge passes the viewport.
- **Safety.**
  - Read-only. The only clicks were the Review fold toggle and the bottom bar's «ще» sheet.
  - In the navigation run, every non-GET request was aborted by a route. `posted: []`.
  - The page HTML and token were never printed or saved. Page text dumps were redacted (long tokens → `<long>`),
    kept in an ignored scratch folder and not committed.
  - One Зараз room card holds a litellm authentication error behind «текст помилки». The panel itself masks the
    key there as `•••`.
- **Live data moved during the review.** Inbox 21 → 19 → 18 cards. Live rooms 1 → 3 → 4. Some errored rooms were
  restarted. Every cross-page comparison below was made from API reads or renders taken within the same minute.

### Measured matrix (all 15 page/size renders, light and dark)

| Page | 1440 | 390 | 360 | text < 11 px | phone taps < 44 | contrast fails |
|---|---|---|---|---|---|---|
| Зараз `/` | pass | pass (sw 390) | pass (sw 360) | 0 | 0 | 0 |
| Потребує мене `/inbox` | pass | pass | pass | 0 | 0 | 0 |
| Task (changes) | pass | pass | pass | **2** (route pills, 10.5 px) | 0 | 0 |
| Task (ask) | pass | pass | pass | **1** (route pill) | 0 | 0 |
| Task (umbrella) | pass | pass | pass | **1** (route pill) | 0 | 0 |

- No page scrolls sideways at any size, and the «ще» sheet opens by tap at 360 dark
  (`now-p360-dark-more-sheet.png`).
- Long diff lines and one 680 000 px `tsbuildinfo` line extend past the right edge, but only inside the diff's own
  scroll box. The page itself does not overflow.
- Measured contrast was clean. By eye, the dark shots also read well.

## Scorecard

| Scenario | Score | In one line |
|---|---|---|
| **S1** Phone at breakfast: is anything stuck, is anything waiting for me? | **3 / 5** | The headline is now one honest sentence, and «потребує мене» is one tap away with a badge. But the badge (21) mixes 6 real asks with 15 «rig здався». The two reviewer rooms stuck for hours appear only as «застрягли 2» in a grey summary line, while the headline's stuck count is 0 |
| **S2** A room asked me a question: find it, understand it, know what answering does | **2 / 5** | It is easy to find: the first card, its own chip, «Питання кімнат 1». It cannot be understood: «Текст питання не збережено» on a 2-day-old question. What answering does is now stated («відповідь знову відкриє її»). What each option does is not |
| **S3** Why is task X not merged, and what would merge it? | **3 / 5** | «Чому X ще не злито» is a strong checklist (review, run, hygiene, validate, gate, auto-merge). But its rows contradict the rest of the page («рев'ю йде» beside 5 blocker findings). The gave-up line names a cause the record does not support. The page never says in one line what would merge the task |
| **S4** Review a room's diff and findings on the phone, and decide (look only) | **3 / 5** | The diff is readable on the phone, with line wrap, a file list and inline anchored findings (umbrella). But findings are cut mid-word with no way to expand them, and they are in English. All 5 blockers on vicus-e2e-60 are «без рядка», so the diff opens on an unrelated file. The same decision is offered three times, with two different vocabularies |
| **S5** Does the panel tell one consistent story? | **3 / 5** | Task state now agrees: all 19 cards match across inbox, task page and Зараз at the same minute. But the counts split differently: Зараз says «потребує мене 5 · rig здався 14», the inbox says 6 · 13. «кімната зараз працює» is shown for finished rooms. There is raw English and markdown in owner text, and the same page is «задачі» on desk and «Проєкти» on phone |

## Defects per page, ranked

### Зараз (`/`)

| # | Sev | Defect | Shot | New? |
|---|---|---|---|---|
| Z1 | high | **"Is anything stuck?" is not answered at the top.** The weather line says «Живих кімнат: 1». `/api/now` has `weather.stuck: 0` but `other.stuck: 2`: the two reviewer rooms (f2f056fd, 771df0f5) are stuck. They only surface as «застрягли 2» inside the grey «ще 21: інші 13 · помилка 5 · застрягли 2 · пауза 1» line, which is not a link to them | `now-p390-light.png`, `now-desk-light.png` | NEW (old N8 was about their titles) |
| Z2 | med | One reviewer room still carries a junk title: «рев'ю: --- Рев'ю подивилось цю гілку й просить правок. Це не» (`/api/now` rooms) | `now-desk-light-open.png` | old N8, not fixed |
| Z3 | med | **Jargon in the first screen:** «Перемикач у /etc/rig-autodispatch.conf», pills «canvas», «дзеркало конфігу», «знімок витрат». In the quotas: «Lane без запасу · lane strong-fb3 · лише одна ланка», «last-chance через OpenRouter закрито». Under the quota rows, the unit names «model-autoroute-apply.service · model-repair.service». On room cards, model ids «strong · nvidia_nim/moonshotai/kimi-k3» | `now-p390-light.png` | NEW (partly) |
| Z4 | med | **The «Черга» split disagrees with the inbox** (see S5-1) | `now-desk-light.png` vs `inbox-desk-light.png` | NEW |
| Z5 | low | Grammar and units: «1 живих», «Живих кімнат: 4, 1 застрягли», «6 s тому» (an English unit beside «18.4 год») | `now-p390-light.png`, `now-p360-dark-more-sheet.png` | NEW |
| Z6 | low | «Що робить rig · Далі» has three rows all at «00:00», two of which say the same thing («квота OpenRouter free повернеться» and «повернеться квота openrouter, rig перепланує маршрути») | `now-p390-light.png` | NEW |
| Z7 | low | A live room card shows «подій: 3 700 · викликів: 2 168 · відмов: 1 121 · 48.0 год» under a calm blue «живе» chip. 1 121 refusals in 48 h deserves a warning colour | `now-p360-dark.png` | NEW |

### Потребує мене (`/inbox`)

| # | Sev | Defect | Shot | New? |
|---|---|---|---|---|
| I1 | **must** | **The only room question still has no question.** «Текст питання не збережено. Відкрий кімнату…» It was asked 2 days ago. The two options («Так, почати тестування…», «Зробити додаткові зміни…») are offered with no question. The grey line under it is a `validate: 3 ok, 3 FAIL (packages/…)` dump, which is not the question either | `inbox-p390-light.png` | old I1, not fixed |
| I2 | **must** | **The gave-up line is the same sentence on 12 of 13 cards.** Every card with reason code `audit_hold` reads «Другий порожній прогін: кімната не змінила файл задачі. Потрібна людина.», whatever happened. On vicus-prod-47-no-checkout, the latest room ended with a gateway error («Invalid model name passed in model=reasoning»). Its round 1 *did* touch the task file («файли поза межами задачі (1): docs/TASKS/vicus-prod-47-no-checkout.md»), and the review returned 1 blocker. The card names none of this | `inbox-desk-light-open.png`, `task-umbrella-p390-light.png` | NEW (sharper than old I4) |
| I3 | high | **A false reason on a disabled button.** «продовжити» is disabled with «кімната зараз працює» on 5 cards (c3edc6c6, 3dc446e3, f63860d6, 79ddb4f4, 08fe20c5). `/api/inbox` gives `room_status: finished` for each, and none of them is live on Зараз | `inbox-desk-light-open.png` | NEW |
| I4 | high | **Raw English in owner text:** the decision card («two deliberate reboots of serv1 … one `echo c > /proc/sysrq-trigger` w», cut mid-word). Also the gave-up cards' room words («кімната сама каже: partial - Fixed the document.title…», «Completed all three required changes: 1. Added `manual_driver_info`…») | `inbox-desk-light.png`, `inbox-desk-light-open.png` | old I7, not fixed |
| I5 | med | **The «правки після рев'ю» card says the same thing twice:** «Рев'ю просило правки, а кімната вже не працює. Кіл автофіксу: 1.» then «рев'ю просило правки (кіл: 1) і схвалення не давало» | `inbox-p390-light.png` | old I6, partly (the count no longer contradicts) |
| I6 | med | **The badge means "everything not mine to ignore".** «Потребує мене 21» = 6 decisions + 15 gave-up tasks. On the phone at breakfast, «21» reads as 21 things to answer. The page line «21 карток. Тут лише те, де наступний крок твій» has the same weight. Show «6 + 15 здався» or badge only the 6 | `inbox-p390-light.png` | NEW |
| I7 | low | Jargon in actions: «з чистої бази», «скинути позначку, спробувати ще раз», «розбити», «повернути дефекти», «залишити гілку». Grammar: «21 карток» | `inbox-p390-light.png` | NEW (partly) |

### Task page (`/task`)

| # | Sev | Defect | Shot | New? |
|---|---|---|---|---|
| T1 | **must** | **«Чому не злито» contradicts the Review section.** On vicus-e2e-60 the first row reads «○ рев'ю · рев'ю йде» (in progress, neutral). The same page has «ворота ✕ рев'ю просило правки», «5 знахідок відкрито» and 5 blockers. The API row is `{"key":"review","status":"na","code":"running"}` while `review.verdict` is `changes` | `task-changes-p390-light.png`, `task-changes-desk-light.png` | NEW |
| T2 | **must** | **What would merge it is never said.** The page ends with «Далі: ти.» and a set of buttons. The checklist shows «автозлиття ✓ … зіллється само, коли умови виконані» in green beside two red rows, which reads as "it will merge itself". One line, such as «Зіллється, коли: рев'ю схвалить правки (5 блокерів) і гілку очистять від 13 сміттєвих файлів», is the answer S3 asks for | `task-changes-p390-light.png`, `task-umbrella-p390-light.png` | NEW |
| T3 | **must** | **The same decision is offered three times with two vocabularies.** The top card has «повернути дефекти · злити попри рев'ю · залишити гілку». The Review head and the Review foot each have «злити · повернути на виправлення (коментарів 0, знахідок 5) · злити попри рев'ю · відкласти». The owner cannot tell whether «залишити гілку» is «відкласти», or whether «повернути дефекти» sends the same thing as «повернути на виправлення» | `task-changes-p390-light-review.png`, `task-changes-p390-light-review1.png` | NEW |
| T4 | **must** | **Findings are cut mid-word with no way to read the rest:** «…undoing the fix that closed vicus-bil», «Unrelate», «e2e sce», «this is the exact bo». They are untranslated English, with an English severity «blocker». On vicus-e2e-60 all 5 are «знахідка без рядка», so «Зміни» opens on `app/Billing/TariffChangePlan.php`, which no finding mentions | `task-changes-p390-light-review2.png`, `task-changes-desk-light.png` | NEW |
| T5 | high | **The umbrella's headline contradicts its own attempts.** The top card says «rig здався · Другий порожній прогін: кімната не змінила файл задачі». Below it, the current attempt reads «помилка · Провайдер відхилив запит як некоректний» (a rig gateway fault, `model=reasoning` unknown), and round 1 changed the task file. The owner is sent to «з чистої бази» for what is a rig fault | `task-umbrella-p390-light.png`, `task-umbrella-p390-light-open.png` | NEW |
| T6 | high | **The ask task page contradicts itself.** The attempt says «Завдання виконано … тести обгорток пройшли (526/526)» but is printed in red. «прогін · не виміряно: комітів ще немає» sits beside «рев'ю ✓ схвалено». «ворота ✕ … 12 вже червон(a/і) там, не нові» says the failures are old, yet still blocks, without saying why old failures block | `task-ask-p390-light.png` | NEW |
| T7 | high | **Hygiene paths shown as octal escapes** («vicus/"test-results/visual-landing-\320\262\321\226…»). On desk they become 9-line entries in the diff's file list. Each of 12 paths repeats the same sentence «гілка додає файл, який rig-гігієна або .gitignore бази вже виключають» | `task-changes-desk-light.png`, `task-changes-p390-light-open.png` | NEW |
| T8 | med | **Raw markdown and English in the "about" line:** «У vicus **немає жодного виклику платіжного шлюзу**: у `app/`…». pie-js-04 is cut mid-word («the overlay reports what i»). Also «База: база: master … (контрольний коміт не кращий: не виміряно проти не виміряно)» | `task-umbrella-p390-light.png`, `task-ask-p390-light.png` | NEW |
| T9 | med | **Desk layout gap:** «Спроби» sits in the right third, with an empty left two-thirds beside it, above the Review section | `task-changes-desk-light.png` | NEW |
| T10 | med | **Route pills under 11 px** (10.5 px «reasoning · nvidia_nim/nvidia/nemotron-3-…») on every task page, at every size. In «Кола рев'ю» the author and reviewer are bare model ids | `task-changes-p390-light-review1.png` | NEW |
| T11 | low | Grammar: «131 кроків», «1 знахідок відкрито», «0 викликів» beside 131 steps. «повернути на виправлення (коментарів 0, знахідок 5)» wraps into two columns of a single button | `task-changes-p390-light-review1.png` | NEW |
| T12 | low | The phone tab bar highlights «Проєкти» on a task page, and desk highlights «задачі»: one place, two names | `task-changes-p390-light.png`, `task-changes-desk-light.png` | NEW |

**What works on the task page:**

- On the umbrella, the stages strip has «0 з 3 злито», per-stage chips and the check command with its result.
- The checklist idea itself.
- The diff on the phone: line-wrap toggle, «переглянуто», and a file list with +/− counts.
- The anchored finding drawn inline in the diff (`task-umbrella-p390-dark-review.png`).
- The disabled «злити» explains itself at the foot of Review, in visible text.
- Raw errors are folded behind «текст помилки» under a one-line Ukrainian cause.
- The collapsed Review on the phone keeps the first screen short.

### Cross-page consistency (S5)

| # | Sev | Defect | Evidence | New? |
|---|---|---|---|---|
| S5-1 | high | **The counts split differently.** At the same minute, `/api/now` `queue.open` gave `needs 5, gaveup 14`, while `/api/inbox` `groups` gave `ask 1 + merge 2 + decide 3 = 6, gaveup 13`. The totals agree (19), but one task is «потребує мене» on one page and «rig здався» on the other. It reproduced at 05:35 (5/16 vs 6/15) | `now-desk-light.png` «Черга», `inbox-desk-light.png` chips | NEW |
| S5-2 | ok | **Per-task state agrees.** For all 19 inbox cards, the inbox group, the task page's `state` and reason code, and Зараз's room `state` matched when read in the same minute | API cross-read | old I3 fixed |
| S5-3 | med | The same action has different names on different surfaces (T3). The same place has two names: «задачі» / «Проєкти» (T12) | - | NEW |

## Status of live-review-1's 12 must-fix items

| # | Item | Status | Evidence |
|---|---|---|---|
| 1 | Зараз must not scroll sideways on a phone; «ще» reachable | **Fixed** | `scrollWidth` = 390 / 360 on all 4 phone renders of `/`. The «ще» sheet opened by tap at 360 dark (`now-p360-dark-more-sheet.png`) |
| 2 | Lane-fallback rule | **Fixed** | One lane listed: «lane strong-fb3 · лише одна ланка» (`now-p390-light.png`). `/api/now` `fallbacks: []` |
| 3 | Ring «крок N/300» false | **Fixed** (dropped) | Room cards show «подій · викликів · tokens · age» and no ring or «/300» |
| 4 | "Живі" means alive | **Fixed** | «Живих кімнат: 1» with one card. The rest folded into «ще 21: інші 13 · помилка 5 · застрягли 2 · пауза 1». The Зараз badge = live count. The stuck reviewer rooms are now arguably *too* hidden (Z1) |
| 5 | One headline about dispatch; translate the detail | **Fixed** | Headline, why card and pill all say «Автозапуск вимкнено». The detail is no longer English. The `/etc/…` path remains (Z3) |
| 6 | Queue not empty / honest | **Fixed** | «Черга не рахується, поки автозапуск вимкнено. Ось відкриті задачі за станом: 20 · 16 · 5 · 1 · 1 · 1» |
| 7 | The question card shows the question; stale questions labelled | **Partly fixed** | The label and the consequence are there («Кімната вже не працює: відповідь знову відкриє її»). The question is still missing («Текст питання не збережено») (`inbox-p390-light.png`) |
| 8 | One state per task across pages | **Fixed** for state (S5-2). Counts still split differently (S5-1) | API cross-read of 19 cards |
| 9 | Readable gave-up reason, translated, not cut, folded | **Partly fixed** | It is now Ukrainian and uncut, with «ще 12» folding and the room's words as a second line. But it is one sentence on 12/13 cards and contradicts the record (I2/T5). The room's words are still English (I4) |
| 10 | No raw exceptions or key fragments in room cards | **Fixed** | «Ключ не прийнято (помилка автентифікації).» with the raw text folded under «текст помилки». The key is masked `•••` by the panel |
| 11 | Theme follows the system | **Fixed** | The header shows «як у системі». Fresh light and dark contexts render light and dark respectively |
| 12 | Disabled actions show their reason on a phone | **Fixed** (visible) / **new defect** in content | «кімнати немає» / «кімната зараз працює» are printed under the row. The second one is false for finished rooms (I3) |

Of the 12: **9 fixed, 3 partly fixed, 0 not fixed** (item 8 counted as fixed for state). These old non-must items are
still open: N8 (junk reviewer title, Z2), I6 (repeated line, I5) and I7 (raw English decision text, I4). I11 is fixed
(«Усі пункти (4) позначено»).

## New must-fix list (ranked)

1. **Show the question** (I1). If the bridge lost it, show the room's last message and what each option will do.
   Otherwise close the stale ask and offer «продовжити кімнату» instead.
2. **«Чому не злито» must agree with the review** (T1). When the verdict is `changes`, the review row is ✕ «правки:
   5 блокерів», not «рев'ю йде».
3. **Say what would merge the task** (T2). Add one line built from the failing rows. Do not show «автозлиття ✓» in
   green while the gate is shut; say «зіллється само після…».
4. **One decision block, one vocabulary** (T3). Keep the Review's buttons and drop the duplicate top card on the task
   page, or make the top card use the same labels and say what each sends.
5. **The gave-up line reports the actual ending** (I2, T5). Use the room error («шлюз не знає моделі reasoning — це
   збій rig, не задачі») or the review result. Use «другий порожній прогін» only when that is what happened.
6. **Findings readable in full, in Ukrainian** (T4). Add a «більше» toggle instead of cutting mid-word, and translate
   «blocker». When no finding has a line, open «Зміни» on a file the findings name, or on the largest deletion.
7. **No false reasons on disabled buttons** (I3). «кімната зараз працює» only when `room_status` is running.
8. **One count for "потребує мене" and "rig здався" across pages** (S5-1).
9. **Stuck rooms reach the headline** (Z1). «Живих кімнат: 1 · застрягли: 2 (рев'юери)» with a link. The badge
   question «is anything stuck» must be answerable without reading the grey fold line.
10. **Hygiene paths decoded and grouped** (T7). Show «test-results/ — 12 файлів, вже в .gitignore» as one row, not 12
    octal-escaped paths.
11. **No raw markdown or English in owner text** (I4, T8, T6). Render or strip `**` and backticks, and cut at a word
    boundary. Translate the room self-reports, or label them «кімната каже (англ.)» behind a fold.
12. **Inbox badge counts what is the owner's to answer** (I6). Show «6» (with «+15 здався» on the page), or say
    «21, з них 15 — rig здався» in the page line.

## Nice-to-haves

- Fix the desk task-page gap beside «Спроби» (T9).
- Make route pills at least 11 px, and show model ids only behind a fold (T10).
- Fix the grammar: «21 картка», «1 жива», «1 застрягла», «131 крок», «1 знахідка», «6 с тому» (Z5, T11, I7).
- Use one name for the tasks page on desk and phone (T12).
- Merge the duplicate «повернеться квота» plan rows, and give plan times a day (Z6).
- Warn on rooms with many refusals (Z7).
- Use a non-alarming colour for a «закінчила» attempt that says «Завдання виконано» (T6).
- Rename the reviewer room with the junk title (Z2).
- Remove the duplicate theme / EN controls: they appear in the phone top bar and again in the «ще» sheet.
- Add a plain-words glossary popover for «гігієна», «ворота», «validate», «з чистої бази», «скинути позначку».
