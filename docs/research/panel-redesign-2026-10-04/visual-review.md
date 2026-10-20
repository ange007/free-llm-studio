---
title: Panel redesign, stage 0 - the operator's visual review of variants A, B and C
reviews: docs/research/panel-redesign-2026-10-04 at 91ce663 (archive «docs - panel redesign stage 0 - three variants to choose from, with…») (design.md, index.html, variant-a/b/c)
reviewed_on: 2026-10-04
reviewer: claude-opus-5.5, acting as the rig's owner and daily operator, with no stake in the mocks
status: review only - no mock file is changed
---

# Panel redesign: the operator's visual review

I judged the mocks as the person who opens the panel every day, often on a phone and often half-awake. I want to
know what needs me and what is happening. I read `design.md` first, then looked at real screenshots of every page.

## How the screenshots were taken

- The mocks are from `git archive 91ce663` (archive: «docs: panel redesign stage 0 - three variants to choose from, with…»), opened through `file://` in headless Chromium (Playwright) on LXC 109.
  No browser ran on the local machine.
- Each of the 13 pages (the index plus 4 pages × 3 variants) was shot at desktop 1440×900 and at phone 390×844
  (deviceScaleFactor 2, touch), in light and in dark `prefers-color-scheme`. Every page was shot full-page as
  well. The theme button was clicked on every page (system → light → dark). It sets `data-theme=dark` on all 13
  pages and renders the same as the system dark scheme (`shots/variant-b_projects_desk_toggledark.png`).
- **Fonts.** LXC 109 has none of the faces the variants ask for: Bahnschrift, Candara, Sitka and Cascadia are
  Windows fonts. Its default `sans-serif` is a CJK face (WenQuanYi), which would have distorted every width. So
  the run mapped the generic families to Liberation Sans, Serif and Mono through a private `FONTCONFIG_FILE`.
  The mocks were not touched. Liberation is close to what a phone shows, because **an Android or iOS phone has
  none of these faces either**. A's "DIN look", B's "humanist Candara" and C's "Sitka" exist only on a Windows
  desktop. Bitstream Charter was installed, so C's serif is close to its intent.
- I measured as well as looked: page width against the viewport (horizontal overflow), tap targets under 32 px,
  the font sizes in use, clipped text, and the WCAG contrast of every text node against its effective background.
- The screenshots are in `shots/` as 256-colour PNGs. There is one viewport shot per page, size and scheme, three
  full-page shots (`*_full.png`), and `*_scrollN.png`, which is the Nth screen of a long page, kept as evidence.

## Scorecard

1 = fails the job, 5 = I would use it as it is.

| Scenario | A «Пульт» | B «Дошка» | C «Хроніка» |
|---|:-:|:-:|:-:|
| S1. What needs me right now (find it, act on one) | 3 | **5** | 3 |
| S2. What is happening now and how it works | **5** | 4 | 3 |
| S3. Why did task X not merge (under 10 s) | **5** | 4 | 3 |
| S4. A project's tasks, and the stages under an umbrella | **4** | 2 | 2 |
| S5. S1 + S2 on a phone, in the dark, one-handed | 2 | **4** | 2 |
| Legibility (contrast, size, density) | 2 | 4 | 4 |
| State colours and icons: clear and consistent | 4 | 4 | 3 |
| Nothing broken (overflow, overlap, dark mode, tap size) | 2 | 3 | 2 |
| Ukrainian reads naturally | 3 | 4 | 3 |
| **Total (of 45)** | **30** | **34** | **25** |

### Why each score

**S1. What needs me.**
- **A (3).**
  - On the desktop the split view works: a queue grouped by card type, with ages, beside the open card.
  - The top-bar counter "ТОБІ 19" cannot be read (contrast 1.0-1.2:1). It is the one number this page exists
    for.
  - The queue is a fixed-height box with its own scroll, cut mid-row at the fold (vicus-e2e-60).
  - The right pane mixes the selected card with "ІНШІ ТИПИ КАРТОК · ЗРАЗКИ", which is mock scaffolding.
  - On the phone you scroll past all 19 rows (about 1.5 screens) before the first card you can act on
    (`variant-a_inbox_phone_dark.png`, `..._scroll2.png`).
- **B (5).**
  - Each card can be acted on where it sits. The options are full-width buttons. The default and its deadline
    are shown: "без відповіді за 18 хв кімната візьме варіант 3".
  - The filter chips carry counts. Less urgent decisions are one-line rows, each with one primary button.
  - "У роботі rig · 7, тут нічого не треба" is collapsed at the end and names the next rig event.
  - I found all 19 items and answered the question without a click.
- **C (3).**
  - Ordering by "how long I kept the rig waiting" is a good idea, and "СТОЯТЬ ЗАРАЗ" puts the two live rooms
    first.
  - But **11 of the 19 items are folded into one monospaced line of ids** ("ще 11: pie-js-21 (5 д) · …") with
    no action on them.
  - The fold contradicts the promised order: pie-js-21 (5 д) is hidden, while pie-js-12-s2 (4 д) and
    foundation-test-13 (3 год) are shown.

**S2. What is happening.**
- **A (5).**
  - "ЧОМУ НЕ РУХАЄТЬСЯ" is the first line. A 7-cell health strip follows.
  - The room table has a column for what each room is doing now, a step meter, and the age of the last event,
    coloured by freshness. The stuck service reviewer has a restart button in its row.
  - Below that: a log of the rig's own events with the planned ones hatched, the queue with the dispatcher's
    reasons, quota meters, and lane fallbacks and failed timers.
  - Everything I asked for is on 1.5 desktop screens.
- **B (4).**
  - It has the same content as A, as cards. The "why" card and the health pills are clear.
  - The progress ring means a different thing on each card: minutes waiting (6 хв), steps (212, 61), a clock
    time (00:40). You cannot read it without reading its label.
  - "Що робить rig" lists the planned events above the past ones, with only "далі → згори" to explain the order.
- **C (3).**
  - The "weather report" paragraph is the best single answer to "is it working, and why not" in any variant.
  - The room tracks have label collisions at both widths. "ЧОМУ НЕ РУХАЄТЬСЯ" sits at the bottom edge of the first screen.
  - "ЩО RIG ЗРОБИТЬ САМ" contains a past event: "22:02 lead розбив vicus-prod-47".

**S3. Why task X did not merge.**
- **A (5).**
  - On Projects, the ВОРОТА column gives the answer per row without opening anything: "validate 3 FAIL",
    "прогін червоний", "немає зеленого про…".
  - On the task page the merge-gate pane is on the first screen, one line per condition, with the previous
    attempt's ending in red. That is about 3 s.
  - The gate text is 10.5-11 px and grey on grey.
- **B (4).** "Ворота злиття для s1" is the second card on the task page, in plain words. The board itself does
  not show a reason for the gate.
- **C (3).**
  - The sidebar heading "Чому s1 ще не злито" is the best wording of the three.
  - On a phone it lands about 4 screens down, after the whole story (`variant-c_task_phone_light_scroll3.png`
    is still the story).
  - The Projects page has no gate reason.

**S4. A project's tasks and its stages.**
- **A (4).**
  - Projects are collapsible groups with counts, and the stages are indented under the umbrella with a stage
    bar: "1 з 5 злито · ланцюг стоїть на s2". State filters and search are there.
  - The phone page is 496 px wide in a 390 px viewport, so it scrolls sideways.
- **B (2).**
  - Projects are only filter chips. An umbrella's stages are split across columns: s2 in Тобі, s5 in Чекає, the
    rest behind "ще 10 чекають по ланцюгах етапів".
  - The Тобі column breaks in dark mode (defect 1).
- **C (2).**
  - Only the 14 tasks with an event in 12 h get a track. The other 31 are lists of ids by state
    (`variant-c_projects_desk_light_scroll2.png`).
  - Umbrellas appear only as "pie-js-12 (1/5)". No stage is visible under its umbrella.
  - The legend says "наведи на позначку", which needs a hover a phone does not have.

**S5. Phone, dark, one-handed.**
- **A (2).**
  - The nav and the ticker are cut off on the right with no hint that they scroll.
  - Projects and Task scroll sideways.
  - The "19" counter cannot be read.
  - The inbox is a long list before any card.
  - Now is fine.
- **B (4).**
  - The inbox and Now are the best phone pages of the three: big cards, full-width option buttons, legible
    dark mode.
  - It loses a point because Задача and Стенд sit off-screen in the nav pill, and the white-on-green primary
    buttons are 1.96:1 in the dark.
- **C (2).**
  - The inbox is readable. Its large serif and its buttons are good on a phone.
  - On Now and Projects the timeline is still horizontal at 390 px, which design.md promised to avoid ("on a
    phone the horizontal axis must turn vertical"). Labels overprint each other.

## Defects per page

Severity: **H** breaks the job, **M** slows or misleads, **L** polish.

### Shared (all three variants)

- **H** The primary buttons in dark mode (дозволити, злити, прийняти) are white text on light green, at
  1.96:1 contrast. These are the buttons I press most.
  - Shots: `variant-b_inbox_phone_dark.png`, `variant-a_inbox_phone_dark_scroll2.png`,
    `variant-c_inbox_desk_dark.png`.
  - Fix: use dark text on the light green, or a darker green in the dark theme.
- **H** The class name `.you` (the "тобі" tag in `shared/states.css`, with an amber background and text
  `#1b1100`) collides with the variants' own `.you` classes. This one leak causes defects 1-3 below.
- **M** "зайняті (3 з 2)" and "lane 3 з 2" read as "3 out of 2". I had to stop and work out that it means "3
  taken, limit 2". Write "зайнято 3 при ліміті 2".
- **M** The chosen faces (Bahnschrift, Candara, Sitka, Cascadia) exist only on Windows. On my phone every
  variant renders in the system sans and mono, so the "look" being compared is not what I will see.
- **L** "авто-злиття" and "авто-фікс" sit next to "автозапуск". In Ukrainian the prefix авто- is written
  together: автозлиття, автофікс or автовиправлення.

### Variant A «Пульт»

| Sev | Page | Defect | Screenshot |
|---|---|---|---|
| H | all pages | The ticker's "ТОБІ 19" is amber on amber (1.0-1.17:1): the count cannot be read. `.ticker .you` gets the shared `.you` background | `variant-a_inbox_desk_light.png`, `variant-a_inbox_phone_dark.png` |
| H | projects | In the live-room strip, the cells for rooms waiting on me (`.room.you`) turn solid amber with small capitals. The line "ЧЕКАЄ НА ТЕБЕ · питання 6 хв" disappears (1.0:1), and the model name wraps as "NEMOTRON-3- / SUPER". The two cells that matter most are the least readable | `variant-a_projects_desk_light.png`, `variant-a_projects_phone_dark.png` |
| H | projects (phone) | The page is 496 px wide in a 390 px viewport and scrolls sideways. The table's hidden columns leave stray "—" lines in each row | `variant-a_projects_phone_dark.png`, `variant-a_projects_phone_dark_scroll2.png` |
| H | task (phone) | The attempts table is 454 px wide: it scrolls sideways, and "error · no-commits · 12 файлів прочитано" wraps one word per line | `variant-a_task_phone_dark_scroll2.png` |
| M | all (phone) | The nav and the ticker are cut off mid-word ("ЗАД", "З") with no scroll cue. Задача, Стенд, Провайдери and Налаштування cannot be found | `variant-a_now_phone_dark.png` |
| M | inbox | The queue is a fixed-height box with its own scroll, cut mid-row at the fold. The page below it is empty | `variant-a_inbox_desk_light.png` |
| M | inbox (phone) | The 19-row list comes first. The first actionable card is about 1.5 screens down | `variant-a_inbox_phone_dark_scroll2.png` |
| M | inbox | "ІНШІ ТИПИ КАРТОК · ЗРАЗКИ" is mock scaffolding in the operator's view | `variant-a_inbox_desk_light.png` |
| M | all | Grey meta text is 2.78:1 in light mode: 136 text nodes on Projects are under 3:1. The text runs from 8.6 to 10.5 px, in capitals, with letter-spacing | `variant-a_projects_desk_light.png`, `variant-a_task_desk_light.png` |
| M | projects | "ще не запускалась" runs into the РЕВ'Ю column, and "немає зеленого про…" is truncated in ВОРОТА, the column that answers S3 | `variant-a_projects_desk_light.png` |
| L | task (phone) | The tabs wrap as "ФАЙЛИ Й / ДИФ (S1)" and "НОТАТКИ / 3" | `variant-a_task_phone_dark.png` |
| L | all | Labels are all capitals with tracking: hard to scan in Cyrillic, and long words cost width | - |

### Variant B «Дошка»

| Sev | Page | Defect | Screenshot |
|---|---|---|---|
| H | projects (dark) | **The Тобі column cannot be read in dark mode.** `.col.you` inherits the shared `.you` rule (text `#1b1100`, capitals, 0.72em, weight 800), so its task ids, reasons and stage lists are near-black on the dark card (1.18:1). This is the column that answers S1 on the board | `variant-b_projects_desk_dark.png`, `variant-b_projects_desk_toggledark.png`, `variant-b_projects_phone_dark.png` |
| M | projects (light) | The same leak in light mode puts every Тобі card in bold capitals ("КІМНАТА ЕТАПУ S1 ПИТАЄ: ДРАЙВЕР…"), unlike the other three columns | `variant-b_projects_desk_light.png` |
| M | projects | An umbrella's stages are scattered across columns, plus "ще 10 чекають по ланцюгах етапів". There is no place that shows a project's tasks as a list | `variant-b_projects_desk_light.png` |
| M | now | The progress ring means minutes, steps or a clock time depending on the card | `variant-b_now_desk_light.png`, `variant-b_now_phone_dark_scroll2.png` |
| M | all (phone) | The nav pill hides Задача and Стенд off-screen with no cue | `variant-b_inbox_phone_dark.png` |
| L | inbox, task | Grey meta (project · room · age) is 2.81:1 in light mode | `variant-b_inbox_desk_light.png` |
| L | inbox (desktop) | The content is about 760 px wide on a 1440 px screen. Fine for cards, but almost half the screen is unused | `variant-b_inbox_desk_light.png` |
| L | projects | The heading "Хто має м'яч" is a sports calque. "Чия черга" or "Хто діє далі" reads more naturally | `variant-b_projects_desk_light.png` |

### Variant C «Хроніка»

| Sev | Page | Defect | Screenshot |
|---|---|---|---|
| H | now, projects (phone) | The timeline stays horizontal at 390 px, and its text overprints. "00:00" collides with "зараз". The track captions print over the status lines ("dc8598cc · reasoning" under "рев'ю, раунд 2"; "≈88 кроків до ліміту" over "редагує asset-table.ts"; "strong" over "stuck, без помилки"). The "сам rig" glyphs pile up at "зараз" | `variant-c_now_phone_dark.png`, `variant-c_now_phone_dark_scroll2.png`, `variant-c_projects_phone_dark.png` |
| H | inbox | 11 of the 19 items are one line of ids with no actions, and the fold breaks the promised "longest-waiting first" order | `variant-c_inbox_desk_dark.png` |
| M | now, projects (desktop) | The same "00:00зараз" collision. Captions run under the "зараз" line ("4e0d1e92"). The last planned glyph is cut at the right edge | `variant-c_now_desk_light.png`, `variant-c_projects_desk_light.png` |
| M | projects | 31 of the 45 tasks are only id lists by state. No umbrella shows its stages. "наведи на позначку" relies on hover | `variant-c_projects_desk_light_scroll2.png` |
| M | task (phone) | "Чому s1 ще не злито" comes after the whole story, about 4 screens down | `variant-c_task_phone_light.png`, `variant-c_task_phone_light_scroll3.png` |
| M | now | "ЩО RIG ЗРОБИТЬ САМ" lists a past event (22:02 "lead розбив vicus-prod-47") | `variant-c_now_desk_light_full.png` |
| M | now | "ЧОМУ НЕ РУХАЄТЬСЯ" starts at the bottom edge of the first desktop screen and about 3 screens down on the phone. Only the weather paragraph carries it above the fold | `variant-c_now_desk_light.png` |
| L | inbox | "Ти тримаєш rig у 19 місцях" reads like a literal translation. "19 справ чекають на тебе" says it plainly. "Rig працює, але не росте" reads oddly too: say what does not grow ("нові кімнати не відкриваються") | `variant-c_inbox_desk_light.png`, `variant-c_now_desk_light.png` |
| L | all | The open-circle "not yet" marks on the task gate are 2.51:1. The tiny all-caps mono kickers ("ПИТАННЯ КІМНАТИ · VICUS · ЕТАП 1 З 3") are hard to read at night | `variant-c_task_desk_light.png` |

### Index page

There are no defects. The legend and live thumbnails work in both themes and at the phone width
(`index_desk_dark.png`, `index_phone_dark.png`).

## State colours and icons

The shared vocabulary is good, and it is the strongest part of the design. Nine states each have a distinct
shape (hollow circle, clock, play, eye, fork, check, diamond, octagon, bars). They read without colour and
mean the same thing in all three variants.

What weakens it:

- **needs me** (amber diamond) and **given up** (red octagon) are told apart well in A's and B's inboxes. In C,
  the age figures of both are large amber or red numbers, and the eye goes to the number, not the icon.
- **The health dots** (green, amber triangle, red square) are clear everywhere.
- **The room-liveness colours on A's Now.** The event age shows in amber for "6 хв" on a room waiting for me and
  for "11 хв" on a quiet room. Two meanings share one colour in one column.
- **The "ТА САМА МОДЕЛЬ" flag** reads at once, in B and C.

On answer **taste question 3** in design.md: keep given-up red. On the phone, the red/amber split is how I know
which cards are "the rig failed" without reading.

## The Ukrainian

It is mostly natural and clearly written by someone who knows the rig's own terms: прогін, рев'ю, парасолька,
кімната, "rig здався". Problems, beyond those listed per variant:

- "3 з 2". See the shared defects.
- The авто- spelling. See the shared defects.
- Untranslated labels next to Ukrainian ones: "CHECK", "default" (C Now), "ЗА ЗАМОВЧ." (an abbreviation
  where there is room for the word).
- A uses an ASCII hyphen with spaces as a dash throughout ("ще не було - кімната не закінчила"). In Ukrainian
  text that is a dash (—). This is minor, but it is everywhere.
- "Ворота злиття" for merge gate is understandable but a calque. Consider "Умови злиття", which is also what the
  gate lists.

## My choice as the operator

**B «Дошка» as the frame, with A's Projects table and A's merge-gate pane on the task page.**

design.md recommends the reverse: A as the frame with B's cards on the phone. I disagree for one reason. Most
days I open the panel to do S1 and S5: find what needs me and answer it, from the phone, in the dark. B is the
only variant where that works now:

- every inbox card can be acted on where it sits;
- the options are full-width buttons, and the default and its deadline are shown;
- dark mode on the inbox and Now is legible;
- the Now page is complete.

A is the best desk tool: Now (S2), the reason column (S3) and the grouped Projects table (S4) are excellent. But
on the phone A breaks: pages scroll sideways, the nav is cut, the "19" cannot be read, and the inbox is a list
before a card. Fixing that means building a second phone UI, which B already is.

C has the best ideas and the worst execution. The "weather" paragraph, the waiting-time ordering and the
"Чому s1 ще не злито" heading should be borrowed. The timeline itself should not be.

So: take B's inbox and Now. Put A's Projects table at `/projects`, where B's board is weakest. It collapses to
B-style cards on the phone. Put A's gate pane on the task page, laid out as one of B's cards. Add C's
weather sentence above Now's "why" card.

## Top fixes before the owner sees it

1. **Rename the shared `.you` class** (to `.tag-you`, for example) in `shared/states.css` and its users. This
   one change fixes A's invisible "ТОБІ 19" ticker, A's amber room cells and B's unreadable Тобі column in dark
   mode.
2. **Fix the dark-mode primary buttons**: white on light green is 1.96:1. Use dark text, or a darker green in
   the dark theme.
3. **No horizontal scrolling at 390 px**: A's Projects table (496 px) and its attempts table (454 px). Rows
   collapse to cards, and the stray "—" lines go.
4. **C's timeline on a phone**: turn it vertical as design.md promised, or replace it with a list under 600 px.
   Stop the captions overprinting the status lines and the "00:00 / зараз" axis label at both widths.
5. **Every inbox item must be actionable**: no "ще 11" id line (C), and no fixed-height queue box cut mid-row
   (A). Keep the order consistent with what the heading promises.
6. **The phone nav must show every page or show that it scrolls**: A and B cut off Задача, Стенд and the rest.
7. **Raise the grey meta text to at least 4.5:1** and the smallest text to at least 11-12 px, A especially:
   capitals at 8.6-10.5 px and 2.78:1 cannot be read at night.
8. **Remove the mock scaffolding** ("ІНШІ ТИПИ КАРТОК · ЗРАЗКИ"). Fix "ЩО RIG ЗРОБИТЬ САМ" in C, which lists a
   past event.
9. **Fix the wording**: "3 з 2" → "зайнято 3 при ліміті 2"; автозлиття and автофікс as one word; translate
   "CHECK", "default" and "ЗА ЗАМОВЧ.". Rephrase "Ти тримаєш rig у 19 місцях" and "Хто має м'яч".
10. **Choose fonts a phone has**, or state that the phone falls back to the system faces, and judge the look
    on that fallback. Make B's progress ring mean one thing: steps of the run budget. Show minutes waiting as
    text.
