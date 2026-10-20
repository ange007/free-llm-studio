---
title: Live review 1 - Зараз (/) and Потребує мене (/inbox), as built, against design variant D
reviewed_on: 2026-10-04 (renders 04:14-04:17 UTC)
reviewer: claude-opus-5.5, as the owner and daily operator
built: 7bf9e2a (archive «panel - the Now page, the shared state vocabulary and /api/now (slices…»), b44944d (archive «panel - Now page evidence, install scripts, queue grouping fix, tests…») (Зараз), 42eb31b (archive «panel - Potrebuie mene, the inbox (slice 2) - /inbox, /api/inbox…») (inbox)
design: design.md, variant D, revision 3
shots: shots-live-1/ (harness: shots-live-1/harness/shot.py, raw results: shots-live-1/live1.json)
---

# Live review 1: Зараз and Потребує мене

I did not build these pages. I opened them the way I use the panel: mostly from the phone, often in the dark,
asking "what needs me" and "is anything moving".

## How this was measured

- **Where.** Headless Chromium on LXC 109, against the live panel at `http://localhost:8099/?plain=1` and
  `/inbox?plain=1`, with real data. The fonts were Liberation, the phone stand-in from the earlier reviews.
- **Sizes.** 1440x900, 390x844 and 360x780 (deviceScaleFactor 2, touch), each in light and dark. The theme was
  pinned to "system" so that the colour scheme decides (see D-N9 for why).
- **Checks.** The second review's `MEASURE` (`shots-v3/harness/shot.py`): AA contrast, text of at least 11 px, and
  controls of at least 44 px on a phone. Overflow is taken against the **set** width, as in `check3.py`. Each page
  is measured as loaded and again with every `<details>` open.
- **Interaction, by real taps on the phone.**
  - Tap a room question's option, then undo inside the 10 s window, then wait past the window.
  - Tap a filter chip.
  - Open the bottom bar's «ще».
  - Open a destructive confirm («закрити») and cancel it.
  - On Зараз: «показати всі службові» and «чому саме так».
- **Safety.** Every non-GET `/api/*` request was aborted by a Playwright route, so nothing could reach the rig even
  by accident. **Requests posted: 0** (`live1.json` → `posted: []`). No answer, decision or close was sent.
- **Masking.** Before every shot, text that looks like a key (`sk-…`), a long mixed-case token or a Telegram chat
  id is replaced with «•••». One false positive: the task id `vicus-arch-46-…` shows as `vicus-arch-46-ta•••`.

## Scorecard

| Scenario | Score | In one line |
|---|---|---|
| **S1** what needs me, and acting on it (with undo) | **3 / 5** | The mechanics are right: cards, groups, filters, held answer, undo, badge 20 → 19 → 20, a confirm before «закрити». But the one question card has **no question**, and its room is already `finished`. 14 of the 20 cards are the same boilerplate "rig здався" text. Disabled buttons give their reason only on hover |
| **S2** what is happening now and how | **2 / 5** | The page exists and reads well at first glance, but the live data says wrong things. "14 живих" includes 4 errored and 3 paused rooms. Rings read «крок 4121/300». The weather says "працює", the why card says "вимкнено" and the pill says "відмовляє". The queue is empty with 45 open tasks. 18 lanes are "без запасу" while each has 2 independent providers. Raw litellm errors are dumped into room cards |
| **S5** S1 and S2 one-handed on a phone, in the dark | **2 / 5** | The inbox on a phone is good (5/5 on its own: 0 overflow, 0 small text, 0 controls under 44 px, a working bar). **Зараз overflows by 36 px at 390 and 66 px at 360**, so the page scrolls sideways. In Chrome on a phone the fixed bottom bar then lies wider than the screen, and **«ще» is off-screen and cannot be tapped** (the tap timed out at both widths). Зараз is 5.6k px tall, mostly 14 room cards and 18 lane lines |

On a desk at 1440 both pages pass every check, in light and dark.

### Measured matrix

| Page | 1440 light | 1440 dark | 390 light | 390 dark | 360 light | 360 dark |
|---|---|---|---|---|---|---|
| Зараз `/` | pass | pass | **overflow +36** | **overflow +36** | **overflow +66** | **overflow +66** |
| Потребує мене `/inbox` | pass | pass | pass | pass | pass | pass |

Contrast failures: 0 on every render. Text under 11 px: 0. Phone controls under 44 px: 0. The overflow source is
always the "Lane без запасу" rows: `span.hl.warn` «1 з 2 ланок через nvidia_nim, незалежних провайдерів: 2» does
not wrap, and reaches x=419 px.

## Зараз (`/`): defects

| # | Sev | Defect | Shot |
|---|---|---|---|
| N1 | **must** | **Sideways scroll on a phone, which hides the bottom bar's «ще».** The lane-fallback lines (`.gauge .v .hl`) do not wrap, so the page is 426 px wide on a 390 or 360 screen. Chrome lays the fixed tab bar out at 426 px. The 4th item «ще» sits past the right edge, and the tap fails at both widths (`more_tap_error`). So from Зараз on a phone there is no way to reach Рев'ю, Стенд, Провайдери, Налаштування, the theme or EN | `now_p360_dark_bar_over_content.png`, `now_p390_dark_full.png` |
| N2 | **must** | **The ring and «крок N/300» are false.** 10 of 14 rings are full, with «крок 615/300», «1188/300», «4121/300» and «3419/300». The design's one rule for the ring is "steps of **this run's** 300". The page shows the room's lifetime step count against a per-run budget. That reads "every room is 4-14x over budget", which is not what the rig does | `now_p390_dark.png`, `now_desk_light.png` |
| N3 | **must** | **"14 живих" counts dead rooms.** The heading, the weather («Живих кімнат: 14») and the «Зараз 14» badge include 4 rooms in «помилка» (pf-03 0cd140f3, vicus-prod-47 c262813d, kontrl-ts-16e, pie-js-12-s5) and 3 in «пауза». Only 4 are «живе». The same tasks are on the inbox as «rig здався». The badge is meant to be live rooms (design §1.1: "Badge: live rooms") | `now_desk_light.png`, `now_p390_dark_full.png` |
| N4 | **must** | **The three status sources contradict each other.** The weather says «Rig працює, але нові кімнати не відкриваються». The why card says «Автозапуск вимкнено». The health pill says «автозапуск · відмовляє». If the switch is off, the headline should say so: "Автозапуск вимкнено — нові кімнати не відкриваються" | `now_p390_dark.png` |
| N5 | **must** | **The queue is empty while 45 tasks are open**: «0 готові · 0 тримаються · 0 виключено … порожньо». With the switch off, the dispatcher reads nothing ("Nothing else was read"), so the panel has no queue to show. The design's queue (§1.4.4) is "what dispatches next and why". Either compute it from the panel's own task list, or say «черга не рахується, поки автозапуск вимкнено» instead of «порожньо» | `now_p390_dark_why_jump.png` |
| N6 | **must** | **"Lane без запасу" flags 18 lanes that have a fallback.** Every row reads «1 з 2 ланок через X, незалежних провайдерів: 2». Two links through two independent providers is the healthy case. A warning on every lane is noise that hides a real one, and it is also the overflow in N1. Flag only lanes with fewer than 2 independent providers, or where one provider carries most of 3+ links | `now_p360_dark_bar_over_content.png` |
| N7 | high | **Raw exceptions in room cards.** For example `litellm.AuthenticationError: … Invalid proxy server token passed. Received API Key = sk-…` (masked here; the live page shows a key suffix), and a 429 JSON blob cut mid-word. A room card should say «помилка шлюзу: невірний ключ проксі» or «ліміт OpenRouter (429)», with the raw text behind a fold. The key fragment should not be on screen at all | `now_desk_light.png` (kontrl-ts-16e, pie-js-12-s5) |
| N8 | high | **Reviewer rooms carry junk titles.** «рев'ю: --- Рев'ю подивилось цю гілку й просить правок. Це не» is the reviewer's first message used as the room's name. It should be «рев'ю: <task id>», as the other reviewer room has. Both are «застрягла 266/334 хв», yet they show with no action | `now_desk_light.png` |
| N9 | high | **The theme does not follow the system by default.** A fresh phone browser in light mode gets dark (`dark pref=dark`), because `panel-defaults` carries `"theme": "dark"`. Owner answer 4 was "follow the system". Either the setting or the default has to change. Check whether `/settings` stored it on purpose | `now_p390_fresh-browser_system-light.png` |
| N10 | med | **Room links go to the old review page** (`/?cid=…`), and the queue links go to `/tasks`, not to the task. This is expected until slice 4, but a stuck reviewer room gives no way to act on it from here | - |
| N11 | med | **The plan shows bare times** «00:00» with no day, beside «через 19.7 год». Decimal hours are not natural; write «через 19 год 40 хв» (the design: «через 23 год 35 хв»). «Щойно» holds events 2 h old (02:27, 02:35) | `now_p390_dark_why_jump.png` |
| N12 | med | **English inside Ukrainian.** «Перемикач у /etc/rig-autodispatch.conf. the switch is off. Nothing else was read.» The dispatcher's raw detail is appended untranslated | `now_p390_dark.png` |
| N13 | med | **Grammar.** «2 збоїв таймери» → «2 збої таймерів». «0 готові · 0 тримаються» → «готових: 0 · тримаються: 0». «0 викл.» on an errored room means "no calls", but reads as "0 off" (викл. = вимкнено); write «0 викликів» | `now_p390_dark.png` |
| N14 | low | Зараз on a phone is 5.6k px: 14 full room cards, then 18 lane rows. The design asked for rig-owned rooms to show only when stuck (they do). Errored and paused rooms could fold into one «ще 7: помилка 4 · пауза 3» line, so the 4 live rooms are on the first screen | `now_p390_dark_full.png` |

**What works:** the why card with its «чому саме так» jump (it lands on the queue at 78 px / 143 px from the top).
The pills have shape as well as colour. The quotas show reset times and a meter, and say plainly that the
OpenRouter credit (−$0.20) is below the floor. The 15 s refresh. Desk layout at 1440 is clean in both themes.

## Потребує мене (`/inbox`): defects

| # | Sev | Defect | Shot |
|---|---|---|---|
| I1 | **must** | **The room question has no question.** The card shows `pie-js-04-pie-path-event` and two options («Так, почати тестування…», «Зробити додаткові зміни…»), but `ask.question` is `""`. I cannot answer "yes" without knowing to what. The card's own `why` (validate: 3 ok, 3 FAIL) is also not shown | `inbox_p390_dark.png` |
| I2 | **must** | **The question belongs to a finished room.** `room_status: finished`, asked 47 h ago, and no default or deadline is shown. Answering it would go to a room that no longer runs. Either the bridge's `ask_open` is stale, or the card should say «кімната вже завершилась — відповідь продовжить її» and offer «продовжити з відповіддю» | `inbox_p390_dark.png`, `live1.json` |
| I3 | **must** | **Inbox and Зараз disagree about the same room.** vicus-prod-47-s1 is «rig здався · 2 хв тому» on the inbox while Зараз shows its room «живе · 60 s тому». The same holds for kontrl-ts-16e (gave up / error) and pf-03 (gave up / paused with 1808 steps). One `task_state()` should give one answer (design §1.2: "every page reads its answer") | `inbox_p390_dark_full.png` vs `now_p390_dark_full.png` |
| I4 | high | **14 «Rig здався» cards with one boilerplate reason.** Each reads «кімната вже працювала над цією задачею і лишила файл незмінним (told as 9a721b11) - room-outcome-audit: другий порожній прогін означає, що потрібна людина». It is English («told as», «retried as») inside Ukrainian, and sometimes cut mid-sentence («означає, що»). The design's reason line is "the ending + the room's own words" (§1.2 rule 3). Put «другий порожній прогін» as the line, and the room's words under it | `inbox_p390_dark_full.png` |
| I5 | high | **The reason for a disabled button is invisible on a phone.** «повернути», «записати рішення», «розбити» and «продовжити» are disabled with the reason only in `title` («з'явиться в наступному етапі», «кімнати немає»). There is no hover on touch. Either hide buttons that are not built yet, or print the reason under the row | `inbox_p390_dark_more_open.png` |
| I6 | med | **The «правки після рев'ю» cards contradict themselves.** They say «Рев'ю просило правки… Кіл автофіксу: 0.» and then «рев'ю просило правки (кіл: 1) і схвалення не давало». The second line is a cut sentence that repeats the first | `inbox_desk_dark.png` |
| I7 | med | **The decision card's text is raw English from the task file** («two deliberate reboots of serv1 that only the owner can schedule…»), cut at 160 characters mid-word («w»). Show the full first sentence, or link to the file | `inbox_p390_dark_full.png` |
| I8 | med | **The confirm repeats the target.** «закрити · rig-host-32-… Закрити rig-host-32-…? Файл піде в done/…». Drop one of the two ids | `inbox_p360_dark_close_confirm.png` |
| I9 | low | During the held window the badge drops 20 → 19, but the page's own line still says «20 карток» | `inbox_p390_dark_answer_held.png` |
| I10 | low | «Надіслано: …» shows while nothing has been sent yet (it is sent when the window ends). «Буде надіслано через 9 с: …» would be honest. The design text was «Надіслано», so this is the design's wording | `inbox_p390_dark_answer_held.png` |
| I11 | low | The «вердикт» card says «Усі 4 пунктів позначено». It should be «Усі 4 пункти позначено» | `inbox_p390_dark_more_open.png` |

**What works:**

- The held answer behaves exactly as designed. The option is marked (`aria-pressed`), the other controls go dashed
  and disabled, and «скасувати (9 с)» is 115x46. The badge drops 20 → 19. Undo puts everything back (`pressed`
  false, badge 20, line empty). After the window, **nothing was posted**.
- The filter chips (усі 20 · Питання 1 · Злиття 2 · Рішення 3 · Rig здався 14) work.
- The «закрити» confirm focuses «скасувати».
- The bottom bar is fixed, with 98x58 / 90x58 items, the badges and a working «ще» sheet of 46 px items.
- The last card clears the bar.
- Zero defects in the measured matrix.

## Built against designed

| Designed (variant D, §1.3-1.4, §2.6) | Built | Note |
|---|---|---|
| Зараз first, `/` = Зараз | yes | - |
| Weather line + why card + «чому саме так» | yes | contradicts itself (N4) |
| Health pills with shapes | yes | - |
| Live rooms, ring = steps of this run of 300 | ring built, **meaning wrong** | N2 |
| Room's "what it does now" (last action) | **no**, only the error text where there is one | omission |
| Rig-owned rooms only when stuck + toggle | yes | - |
| «Далі, за планом» / «Щойно» | yes | N11 |
| Queue «Готові / Тримаються» with reasons | built, **empty live** | N5 |
| Quotas with reset times, credit floor | yes | - |
| Lanes short of fallbacks | yes, **rule too loose** | N6 |
| Failed units, NFS errors, disk use | units yes; **NFS and disk: no** | omission |
| Inbox only `next_actor == owner`, badge = that count | yes (20) | - |
| Card: type icon, id + project, state chip, one reason line, actions, waited-for | yes | reason line is often 3-4 lines (I4) |
| Ask card: question, options, default + deadline, free text | options + text; **question missing live** | I1 |
| Held answer, undo 10 s, badge drops, Telegram line | yes | - |
| Collapsed «У роботі rig» group | **no** | omission; the scout «Припущення» fold exists instead |
| Card «ще N» folds (capfold) | **no**: all 14 gave-up cards are listed in full | the 7k px phone page |
| Split / clarify / decision-note actions | shown **disabled** «з'явиться в наступному етапі» | slice 6, I5 |
| Phone: sticky bottom bar Зараз · Потребує мене · Проєкти · ще, top nav hidden | bar yes; top bar keeps brand + theme + EN | duplication of theme/EN with «ще» |
| Theme follows the system | **no** by default | N9 |
| *Added:* filter chips by group on the inbox | not in D | good addition |
| *Added:* confirm dialog for close / scratch / merge / overrule | §1.3 asked for "a second step" | matches |

## Ukrainian

Mostly natural and short («Що відбувається і як воно працює», «Тут лише те, де наступний крок твій»).
The problems:

- Raw English passes through from the records (N12, I4, I7).
- Number agreement: «2 збоїв таймери», «Усі 4 пунктів», «0 готові».
- «викл.» is ambiguous.
- «19.7 год».
- «lane» stays English, which is in line with the earlier pages.

## Must-fix list

1. **Зараз must not scroll sideways on a phone** (N1). Wrap `.gauge .v` and `.hl` text (`flex-wrap`,
   `overflow-wrap:anywhere`), re-measure at the set width, and confirm that «ще» can be tapped at 390 and 360.
2. **Fix the lane-fallback rule** (N6). Two independent providers is not a warning. This also removes most of N1's
   rows.
3. **Steps and the ring: this run's steps against this run's budget** (N2), or drop «/300».
4. **"Живі" means alive** (N3). Count and badge only rooms that are alive, quiet or asking. Fold errored and
   paused rooms into their own line.
5. **One headline about dispatch** (N4). When the switch is off, the weather, the why card and the pill say the
   same thing. Translate the detail (N12).
6. **A queue that is not empty when the dispatcher is off** (N5), or an honest «не рахується» line.
7. **The question card must show the question** (I1). Stale questions from finished rooms are either closed or
   labelled for what an answer will do (I2).
8. **One state per task across pages** (I3). The inbox's «rig здався» must not show for a task whose room is alive
   on Зараз.
9. **A readable reason for gave-up cards** (I4). Translate it, do not cut it mid-sentence, and show the room's own
   words. Fold the 14 into «ще N» as the design does.
10. **No raw exceptions or key fragments in room cards** (N7). Write a short sentence, and fold the raw text.
11. **The theme follows the system for a fresh browser** (N9), unless the owner set dark on purpose.
12. **Disabled actions show their reason on a phone, or are hidden** (I5).

## Notes for the operator

- **The panel token is served in the page HTML** (`<meta name=panel-token>`) to anyone who can GET `/?plain=1` on
  :8099, with no auth on that request. If the port is reachable beyond the LAN, the token is effectively public.
  The value is not recorded here. While reading the page source for this review, its value appeared once in this
  agent's own tool output. It was not written to any file, shot or commit.
- 0 requests were posted during the review (`shots-live-1/live1.json`). The live panel was not changed.
