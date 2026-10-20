---
title: Panel redesign, stage 0 - the second visual review, with variant D and the phone first
reviews: docs/research/panel-redesign-2026-10-04 at bad0fb5 (archive «docs - panel redesign v2 - review fixes in A/B/C, variant D (B plus…») (design.md rev. 2, variant-a/b/c/d, shared/)
reviewed_on: 2026-10-04
reviewer: claude-opus-5.5, acting as the rig's owner and daily operator, with no stake in the mocks
status: review only - no mock file is changed
---

# Panel redesign: the second visual review

This is the second independent review. The first one is `visual-review.md`. Since then the designer fixed its top
list and added variant D «Гібрид», which is B plus what B lacked. D is the recommended variant, so this review is
mostly about D. The owner said the main thing is that everything looks right and works on a phone, so I judged the
phone first.

**Verdict.** D is the right frame. On a desk it is the best variant so far. **On the phone it is not ready.** The
task page runs past the right edge. The Review section cannot be used on a phone: the diff is unreadable and the
note box is 22 px wide. The one-line merge-conditions summary breaks into three narrow columns. And 13 tasks plus 4
inbox items sit behind "ще N" folds that do nothing when tapped. All of these are layout faults, cheap to fix. They
must be fixed in the mock and re-shot before slice 2 starts, because the phone is where the owner works.

## How the screenshots were taken

- The folder was taken from `git archive origin/main` (bad0fb5 (archive: «docs: panel redesign v2 - review fixes in A/B/C, variant D (B plus…»)) into `/tmp/mock2` on LXC 109. The pages were
  opened through `file://` in headless Chromium (Playwright). No browser ran on the local machine.
- Sizes: 1440×900 (desktop), and 390×844 and 360×780 (deviceScaleFactor 2, `is_mobile`, touch). Every size was
  shot in light and dark `prefers-color-scheme`. That is 96 measured renders: 4 variants × 4 pages × 3 sizes ×
  2 themes. D was also shot screen by screen (`*_sN.png`, one phone screen each), which is how a thumb meets it.
- Fonts: the same Liberation mapping as both earlier runs (`shots-v2/harness/fonts.conf`). A phone has none of the
  Windows faces either.
- **Interactions**, done as real touch taps (`locator.tap`), not by scripting the DOM:
  - task page: open Review, tap both finding links, tap the disabled «злити»;
  - inbox: tap an answer option, «дозволити», the «ще 4» fold and «У роботі rig»;
  - projects: click «компактна таблиця», expand «Злито за 7 днів»;
  - Now: «чому саме так», «показати всі службові», the theme button;
  - the phone nav: measure it, try to scroll it, scroll the page under it.
- **Measured:** horizontal overflow, the size of every visible control (tap targets), the WCAG contrast of every
  visible text node against its real background, the smallest font, and row heights.
- **A note on the v2 harness.** It measured overflow as `scrollWidth − innerWidth`. With `is_mobile` on,
  Chromium widens the layout viewport to fit content that is too wide, so `innerWidth` grows with the page and that
  difference stays 0. I measured `scrollWidth` against the set width (390 or 360) instead. That is how the
  sideways scroll on the task page (defect D-T1) was found, after v2 reported "no sideways scroll".
- The shots are in `shots-v3/` as 256-colour PNGs (32 files, 2.2 MB). The scripts and row measurements are in
  `shots-v3/harness/`.

## What review 1 asked for, checked

| Fix from review 1 | Now |
|---|---|
| `.you` → `.tag-you` | Fixed. B's Тобі column is readable in dark (`b_projects_p390_dark.png`). A's ticker count is readable (`a_inbox_p390_dark.png`) |
| Dark primary buttons 1.96:1 | Fixed. Dark ink on green: «дозволити», «злити», «прийняти» (`d_inbox_p390_dark_s1.png`) |
| Grey meta ≥ 4.5:1, text ≥ 11 px | Fixed in A, B and D: **0** text nodes below AA in any of their 72 renders. C still has 10 px timeline labels at 2.55–3.48:1 on its desktop Now and Projects (the v2 harness skipped `.tip`) |
| No sideways scroll at 390/360 | **Not fixed.** D task and B task are 389 px wide at 360. A projects is 407 px wide at 390 and 401 px at 360 (D-T1, A-1) |
| Phone nav shows every page | Fixed. It wraps into three rows. But it now takes 22–24% of the first screen, and it scrolls away (D-G1) |
| C's timeline vertical on the phone | Fixed (`c_now_p390_dark.png`) |
| Every inbox item actionable | Claimed fixed in C (not walked here). **Not in B or D**: 4 of the 9 "rig здався" items sit in a «ще 4» line that does nothing when tapped (D-I1) |
| Ring means one thing | Fixed: steps of the run, out of 300 |
| Wording | Mostly done. B's Projects is still titled «Хто має м'яч» (`b_projects_p390_dark.png`) |

## Scorecard

1 = fails the job, 5 = I would use it as it is. D is scored at the desk and on the phone separately, because they
differ. A, B and C are scored briefly, from one phone and one desk shot per page plus the measurements.

| Scenario | D desk | **D phone** | A | B | C |
|---|:-:|:-:|:-:|:-:|:-:|
| S1. What needs me, and act on it | 5 | **4** | 3 | 4 | 4 |
| S2. What is happening now and how | 5 | **4** | 5 desk · 3 phone | 4 | 4 |
| S3. Why X did not merge | 5 | **3** | 5 desk · 3 phone | 3 | 3 |
| S4. A project's tasks and stages | 3 | **3** | 4 desk · 2 phone | 2 | 2 |
| S5. S1+S2 one-handed, phone, dark | - | **3** | 2 | 3 | 3 |
| S6. Review a task: findings → line → decide | 4 | **2** | 4 desk · 2 phone | 4 desk · 2 phone | 4 desk · 2 phone |

### Why D scores what it does

**S1 (desk 5, phone 4).**
- The inbox is B's, and it is still the best part of the design.
- The question card puts the three answers as full-width buttons with the default and its deadline. The
  permission and merge cards have 44 px buttons on the phone. Dark mode is calm and legible
  (`d_inbox_p390_dark.png`, `d_inbox_p390_dark_s1.png`).
- It loses a point on the phone, for three reasons:
  - «ще 4: foundation-test-14 · … ▾» is not a control. Four given-up tasks cannot be acted on, and the heading
    promises 19 (`d_inbox_p390_dark_s5.png`).
  - The compact cards' buttons are 36 px tall.
  - Tapping an answer gives no "answered" state, and the tapped option stays solid amber from touch `:hover`
    (`d_inbox_p390_dark_tap_answer.png`). On a phone that reads as "selected, not sent".

**S2 (desk 5, phone 4).**
- On the desk everything is on one screen: the plain-language summary, the why card, the health pills and the
  rooms with one ring meaning (`d_now_desk_light.png`). Plan and past are separate («Далі, за планом» / «Щойно»).
- On the phone the summary and the why card fill screen 1, and the rooms start on screen 2
  (`d_now_p390_dark.png`, `d_now_p390_dark_s1.png`). That order is right.
- Lost points:
  - The «Черга» first column mixes queue positions (1, 2) with task counts (25, 3, 3, 7) (`d_now_p390_dark_s3.png`).
  - Quotas do not say whether a number is used or left: «263 / 1000», «10 000 / 10 000». The reset «00:00 UTC» is
    already 25 minutes past (`d_now_p390_dark_s4.png`).
  - The pf-03 room that waits on me has no button. The vicus room next to it has «відповісти».

**S3 (desk 5, phone 3).**
- On the desk the one-line «умови злиття: прогін червоний 3 failed | 446 passed» under each row answers it at a
  glance (`d_projects_desk_light.png`).
- The task page opens with «Чому s1 ще не злито», one condition per line, and the previous attempt's ending in red
  (`d_task_p390_dark_s1.png`). That is the best S3 answer in any variant.
- On the phone the one-liner breaks into three narrow columns, «умови злиття: | прогін / червоний | 3 failed | 446 /
  passed», on every row and inbox card (`d_projects_p390_dark_s1.png`, `d_inbox_p390_dark_s3.png`). It has to be
  read twice.

**S4 (desk 3, phone 3).**
- The good part: stages sit under their umbrella, in order, with the stage bar and a dotted spine
  (`d_projects_p390_dark_s1.png`). That was B's 2/5, now fixed.
- But:
  - **13 tasks have no way in.** «ще 9: pie-js-14 … показати всі ▸», «ще 3», «ще 1» and «s2 · s3 · s4 · s5
    чекають по ланцюгу ▸» are plain text, with no link or button inside.
  - «Злито за 7 днів (3)» opens to **one** row (`d_projects_p390_dark_merged7_open.png`).
  - **The «компактна таблиця» toggle does nothing.** No table exists in the mock
    (`d_projects_desk_light_after_compact_click.png`). So the trade-off design.md asks the owner to judge cannot be
    seen.
- Density, measured:
  - D's desk rows have a median height of 66 px: 8 rows on the first desk screen. A's rows are 44 px: 12 rows,
    with the live strip above them (`a_projects_desk_light.png`).
  - On the phone D's rows have a median of 126 px, so 2 rows fit on the first screen. The «тобі» tag and the age
    are stacked under the text, so a row takes four lines (`d_projects_p390_dark_s0.png`).

**S5 (phone 3).**
- The good part: the inbox and Now work one-handed in the dark, there is no contrast failure, and the main buttons
  are 44 px.
- What costs points:
  - The wrapped nav is 186 px, 22% of the first screen at 390 and 24% at 360. It is at the top, out of thumb
    reach, and not sticky. After the first scroll the only way to another page is back to the top
    (`d_now_p390_dark.png`).
  - 56 of the 62 controls on the inbox are under 44 px. Among them: the task ids (14 px tall), the nav links (36),
    the filter chips (33), the theme button (34) and the language button (31).
  - The task page scrolls sideways at 360 (D-T1).

**S6 (desk 4, phone 2).** This is the shared Review component, so A, B and C score the same.
- **Desk, good:**
  - The rounds table shows author and reviewer models with «та сама модель».
  - Tapping «TariffOrdersController.php:188» scrolls to line 188 and outlines it, with the blocker drawn under it
    (`d_task_desk_light_jump_to_finding.png`).
  - The four decision buttons, with the reason «Злити» is shut, sit under the diff.
- **Phone, broken:**
  - The diff code runs in about half the width. Line numbers split over two lines («18 / 8», «19 / 0»), and code
    wraps every two or three tokens (`d_task_p390_dark_jump_to_finding.png`, `d_task_p390_dark_s5.png`).
  - The note to the room is a 22 px-wide textarea showing «п р» (`d_task_p390_dark_tap_disabled_merge.png`).
  - The finding links are 14 px tall.
  - «TariffOrdersController.php:101» points to an anchor that does not exist, so the tap does nothing.
  - The disabled «злити» still fires its action: the mock shows «POST /api/decide action=merge».

## Defects per page (D)

Severity: **H** breaks the job, **M** slows or misleads, **L** polish. Shots are in `shots-v3/`.

### Shared across D's pages

| Sev | Defect | Shot |
|---|---|---|
| H | **D-G1** The phone nav is 186 px tall (3 wrapped rows, 22–24% of the first screen), sits at the top, and scrolls away. The owner's main pages are out of thumb reach, and once you scroll they are gone | `d_now_p390_dark.png`, `d_inbox_p390_dark.png` |
| H | **D-G2** The tap targets on the phone are under 44 px. The task-id links, which are the way into every task, are 14–15 px tall. Nav links 36, chips 33, theme 34, language 31, compact-card buttons 36. In-row «злити» is 61×26, «зупинити» 77×23, «стоп» 45×23 | measured; `d_projects_p390_dark_merged7_open.png` |
| H | **D-G3** «умови злиття: …» (`.gate-line`) is a flex row. The text after `<b>` becomes a third flex item, so on the phone the label, the verdict and the detail are three narrow columns that wrap separately | `d_projects_p390_dark_s1.png`, `d_inbox_p390_dark_s3.png` |
| M | Model-route pills wrap to two lines inside a 999 px-radius pill, which looks like a broken capsule | `d_now_p390_dark_s1.png` |
| L | The theme button cycles system → light → dark. In a dark room the first tap turns the screen light | `d_now_p390_dark.png` |

### Inbox

| Sev | Defect | Shot |
|---|---|---|
| H | **D-I1** «ще 4: foundation-test-14 · foundation-test-15 · vicus-settings-59 · kontrl-e2e-61 ▾» does not respond to a tap. 4 of the 19 promised items cannot be acted on. This is the defect review 1 found in C. It is still present in B and D | `d_inbox_p390_dark_s5.png` |
| M | After a tap on an answer nothing marks it sent. The mock toast covers the next option, and touch `:hover` leaves the tapped option solid amber. The spec should define what follows: the card collapses to «відповів: 2 · скасувати (10 с)», the badge drops to 18, and the Telegram message is edited | `d_inbox_p390_dark_tap_answer.png` |
| M | The compact card for pie-js-07 offers only «прийняти». The question is «прийняти чи повернути?» and there is no «повернути». Task ids are cut mid-word («…-hypervis…») with no way to see the rest except opening the task | `d_inbox_p390_dark_s3.png` |
| L | The first answer button starts at 740 of 844 px. The nav, the intro sentence and two rows of chips come first | `d_inbox_p390_dark.png` |

### Now

| Sev | Defect | Shot |
|---|---|---|
| M | «Черга»: the first column is a position for two rows (1, 2) and a count for four (25, 3, 3, 7). Give counts their unit («25 задач»), or split the list into «готові» and «тримаються» | `d_now_p390_dark_s3.png` |
| M | Quotas: «263 / 1000» and «10 000 / 10 000» do not say used or left, and an amber bar at 26% reads as "26% left". «скидання 00:00 UTC» is in the past at 00:25. Write «використано 263 з 1000 · скидання через 23 год 35 хв» | `d_now_p390_dark_s4.png` |
| M | The pf-03 room card ("чекає тебе 2 хв · дозвіл") has no button, while the vicus card has «відповісти». Every room that waits on me needs its action on the card | `d_now_p390_dark_s1.png` |
| L | The ring's number is 10.5 px. Queue task ids are not links. «показати всі службові» does nothing in the mock | `d_now_p390_dark_s1.png` |

### Projects

| Sev | Defect | Shot |
|---|---|---|
| H | **D-P1** «ще 9 … показати всі ▸», «ще 3 … показати ▸», «ще 1 … показати ▸» and «s2 · s3 · s4 · s5 … чекають по ланцюгу ▸» contain no link or button. 13 tasks plus 4 stages have no way in | `d_projects_p390_dark_merged7_open.png` |
| H | **D-P2** «компактна таблиця» changes nothing: it only has `aria-pressed`, there is no script and no table. The density question design.md leaves to the owner cannot be judged | `d_projects_desk_light_after_compact_click.png` |
| M | «Злито за 7 днів (3)» opens to 1 row. «▸» is text, so it does not turn when the row opens | `d_projects_p390_dark_merged7_open.png` |
| M | Phone rows have a median of 126 px. The «тобі» tag and the age stand on their own lines under the text, so only 2 rows fit on the first screen. Put them on the id line | `d_projects_p390_dark_s0.png` |
| L | Desk rows have a median of 66 px, with the age 1 300 px away from the id. See the row-height decision | `d_projects_desk_light.png` |

### Task page and Review

| Sev | Defect | Shot |
|---|---|---|
| H | **D-T1** The page is **389 px wide at 360**: it scrolls sideways, and the cards are cut on the right («кімната сказала», «$0», «найновіша зго…»). At 390 the cards run 11 px past the page margin to the screen edge. Cause: on the phone `.twocol` is one `1fr` column, and `1fr` cannot shrink below its widest child (377 px). Use `minmax(0,1fr)`. B's task page has the same fault | `d_task_p360_dark_s1.png`, `d_task_p360_dark_s2.png`, `d_task_p390_dark_s1.png` |
| H | **D-T2** The phone diff is unreadable. The code takes about half the width, the line numbers break («18/8»), and every line wraps two or three times. Likely cause: hiding the old-line cell with `display:none` inside a `table-layout:fixed` table shifts the cells one column left and leaves the last column empty. Use `<colgroup>` or a grid. At 360 a line should hold ≥ 36 monospace characters | `d_task_p390_dark_jump_to_finding.png`, `d_task_p390_dark_s5.png` |
| H | **D-T3** The note to the room is 22 px wide on the phone. `.rv-decide .why{grid-column:1/3}` creates a second, implicit column, so the buttons take it and the textarea is squeezed into what is left | `d_task_p390_dark_tap_disabled_merge.png` |
| H | **D-T4** Finding «TariffOrdersController.php:101» links to `#L-toc-101`, which does not exist, so the tap does nothing. Every finding must land on a rendered line, or open its file first | measured |
| M | The disabled «злити» (`aria-disabled` only) still runs its action. The build must use `disabled` and never post | `d_task_p390_dark_tap_disabled_merge.png` |
| M | «Етапи» on the phone: the stage id wraps one segment per line («s1- / manual- / checkout- / carries- / hours»). It is squeezed between the chip and the right-aligned check. Stack the three parts | `d_task_p390_dark_s1.png` |
| M | Phone tap sizes in Review: finding links 14 px, «переглянуто» checkbox 13×13, «видалити» 17 px. «Натисни на номер рядка» offers a line number 34 px wide as the way to comment | `d_task_p390_dark_s5.png` |
| L | The rounds table shows 5 of 12 rounds, with no «ще 7». In the header, «vicus» and the meta line are two flex columns, so «vicus» floats beside a wrapped line. «відповісти» in the «Далі: ти» block leaves for the inbox. Answer in place | `d_task_p390_dark_review_open.png`, `d_task_p390_dark_s0.png` |

## A, B and C, briefly

- **A «Пульт».**
  - Still the best desk tool for S2 to S4 (`a_projects_desk_light.png`).
  - On the phone, Projects is still 407 px wide at 390 and 401 px at 360. In the live-room strip the step counts
    overprint the lane chips («432reasoning», «1116code», «572strong»)
    (`a_projects_p390_dark.png`).
  - The 4-row ticker sits before any content (`a_inbox_p390_dark.png`).
  - The desk ticker is cut at the right edge («12 ви…»).
- **B «Дошка».**
  - The inbox and Now are D's, unchanged.
  - Projects still splits stages across columns.
  - The title is still «Хто має м'яч».
  - Its task page has D's 360 px overflow.
- **C «Хроніка».**
  - The inbox leads with the two rooms that stand now, with large answer buttons above the fold
    (`c_inbox_p390_dark.png`). I did not walk the rest of its list.
  - The vertical phone timeline works, and the weather paragraph is still the best single line (`c_now_p390_dark.png`).
  - The desk timeline's 10 px labels fail contrast (2.55–3.48:1).
  - Projects still has no stages under the umbrella.

## Row height: the decision

The owner left "30 px vs ~44 px" to the designer and this review. Measured:

| | Median row | Rows on the first screen | The actual tap target in the row |
|---|---|---|---|
| A, desk table | 44 px (minimum 30) | 12, with the live strip above | the id link, 17 px |
| D, desk list | 66 px | 8 | the id link, 15 px |
| D, phone list | 126 px | 2 | the id link, 15 px |
| D inbox compact card, desk / phone | 56 / 116 px | - | button 36 px |

A's "30 px" rows are really 44 px. Every row holds two lines, the id and its reason, and a 30 px row cannot hold
them. A one-line 30 px row would have to cut the reason, and the reason is what the row is for (S3, S4).

**Decision: 44 px, on both the desk and the phone.**

- **Desk.** A row is exactly two lines, the id over the reason, in 44 px, as A's table actually renders. The gate
  reason, the next step and the age go in columns. That is 12–17 rows per screen, against D's 8.
  - This is the «компактна таблиця», and it should be the **desk default for Projects**. That answers design.md's
    first open question. At a desk I scan 45 tasks (S4); I do not read cards.
  - 30 px is not worth the cut reason. 45 tasks at 44 px with the folds is about 2 screens, and at 30 px about 1.5.
- **Phone.** 44 px is the minimum, and **the whole row is one tap target**, linked to the task page, not the 15 px
  id.
  - Rows grow with wrapped text but should not pass about 70 px: put «тобі» and the age on the id line instead of
    two extra lines under it.
  - Buttons inside rows («злити», «зупинити», «стоп») become 44 px, or move to the task page and the inbox card.
- **Switch by input, not only by width.** Use `@media (pointer:coarse)` for the 44 px tap rules, so a tablet or a
  touch laptop gets them too.
- **One row height means one row component.** The desk table and the phone list share it. That also halves design.md's
  worry about "two renderings of one list".

**The second open question** (Review collapsed on a desk when only «злити» is left): keep it open on a desk. But
when the gate is open, put the decision buttons into the Review summary line, so «злити» is one click without
scrolling past the rounds and the diff. On the phone keep it collapsed, with the same buttons in the summary.

## Must-fix before implementation

These are fixed in the mock and re-shot with the corrected overflow measurement, before slice 2 starts.

1. **No sideways scroll, measured honestly.** Fix `.twocol` (`minmax(0,1fr)`) on D's and B's task pages and A's
   Projects. Change the harness to compare `scrollWidth` with the set width, not with `innerWidth` (D-T1, A).
2. **The phone diff.** Use full-width code, line numbers that never wrap, and ≥ 36 characters per line at 360 (D-T2).
3. **The phone decision box.** A full-width note, then the buttons (D-T3). Disabled «злити» really is disabled.
4. **Every finding lands on a line** (D-T4). A finding in a file that is not open opens that file first.
5. **The one-line merge conditions stay one line** that wraps as text, on every row and card (D-G3).
6. **Everything counted is reachable.**
   - «ще N» in the inbox and in Projects become real controls that expand in place, or the items are shown.
   - «Злито за 7 днів (N)» shows N rows (D-I1, D-P1).
7. **Build the compact table** and make it the desk default for Projects, with 44 px two-line rows. Otherwise the
   density trade-off cannot be judged (D-P2, row height).
8. **44 px tap targets on touch:**
   - the whole task row and card header link to the task;
   - compact-card buttons, nav, chips, theme and language;
   - the in-row actions, finding links, the «переглянуто» checkbox and the comment affordance (D-G2).
9. **The phone nav.** Use a sticky bottom bar with Зараз, Потребує мене (badge), Проєкти and «ще». Put Задача,
   Стенд, Провайдери and Налаштування under «ще» (D-G1). This gives back about 150 px of the first screen and puts
   the pages under the thumb.
10. **The after-answer state.** Specify and draw what follows an answer:
    - sent;
    - a short undo;
    - the card leaves;
    - the badge drops;
    - the Telegram message is edited.

    Replace touch `:hover` with `:active` and `aria-pressed` on the options.

Should-fix in the same pass:
- **Now:**
  - the queue column mixes positions and counts;
  - quota units, used or left, and a reset time in the future;
  - an action on every room that waits on me.
- **Task page:**
  - stack the stage-list parts;
  - add «ще 7» to the rounds;
  - answer the question in place.
- **Other:**
  - route pills that wrap;
  - a theme toggle that does not flash light in the dark;
  - B's «Хто має м'яч»;
  - C's 10 px timeline labels.
