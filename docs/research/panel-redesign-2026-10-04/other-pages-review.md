---
title: Panel redesign - the operator's review of the pages the redesign does not cover
reviews: the live panel on LXC 109 (http://localhost:8099), files byte-identical to origin/main at b71962b (archive «scout - register in rigcore LAYERS and HOST_SAFE; name its prompt…»)
reviewed_on: 2026-10-04
reviewer: claude-opus-5.5, acting as the rig's owner and daily operator (often on a phone)
status: review only - nothing live was changed
companion_to: design.md (variants A/B/C), visual-review.md (the operator's choice of variant D)
---

# The other pages: providers, settings, dash, review, tasks, hand-over

`design.md` redesigns four pages: Inbox, Now, Projects and Task (with the review views as a tab). This
review covers every other route `review-server` serves. I judged each page as the person who opens it at
night on a phone and wants to find a thing, change it, and know that the change took.

## How this was measured

- **Routes.** `do_GET` in `devtools-stacks/host-scripts/review-server` serves five pages: `/` (the
  standalone review), `/tasks`, `/dash`, `/providers` and `/settings`. It serves two more that are not in
  the nav: the **hand-over** page (`handover.html`), which every page request on 8099 gets when the TLS
  port is up, unless `?plain=1` is passed; and the **rooms-absent** page (`rooms.html`, a 501), which only
  a panel configured with no room integration serves. This rig has the integration, so that page cannot
  be reached live. I reviewed it from its source only.
- **Parity.** The md5 of every page, `panel.js`, `panel.css` and `review-server` on 109 matches origin/main.
- **Screenshots.** I used headless Chromium (Playwright) on LXC 109, against `http://localhost:8099/<page>?plain=1`.
  - Sizes: desktop 1440×900 (dsf 1), and phones at 390×844 and 360×780 (dsf 2, touch).
  - Themes: light and dark, each set through the panel's own `dash.theme` key.
  - The hand-over page was shot with JavaScript off. With JavaScript on, it leaves for :8100 at once.
  - Fonts: 109's default sans is a CJK face, so a private `FONTCONFIG_FILE` mapped sans/system-ui/mono to
    Liberation, as in visual-review.md.
  - A second pass opened provider cards, a review task and a task group. It clicked expanders only, and no
    button that writes.
- **Masking.** Before every shot, a masker blurred these:
  - every text node, input or select that looked like a key, a token, a bot token or a chat id;
  - the whole Messenger platform, chat and destination controls on /settings.
  The token is in the page's meta tag, and it was never read, printed or stored.
- **Numbers.** Each page was measured the same way: horizontal overflow, tap targets under 32 px, font
  sizes in use, and WCAG contrast of every text node.
- **The shots in the repo.** `shots-other/` holds a selection of 29 shots, saved as 256-colour PNGs.

**Measured across all pages:**
- No page overflows sideways at 360 or 390 px. That is better than the mocks.
- Body text is mostly 11-12 px on a phone. /dash has 1 033 text nodes at 12 px and 44 at 10.5 px.
- Most controls are under 32 px tall: 142 of 156 on /dash Головне, 36 of 42 on /settings, and
  "додати задачу" on /tasks is 21 px.
- Only one text node fails contrast badly: the "286" badge on the Головне tab, at 2.02:1 in dark mode.
- "рекомендована" on the review page is 4.43:1, just under 4.5.

## Summary: what the redesign absorbs, and what stays

| Route | Redesign (design.md §4) | What is left for this review to fix |
|---|---|---|
| `/` standalone review | list moves to `/review` (slice 2), its files/diff/card become the Task page tab (slice 4), the list is removed (slice 7) | only cheap safety fixes until slice 4 ships |
| `/tasks` | replaced by `/projects` (slice 5); ⚙ automation gets its own row | wording only; the rest is slice 5 |
| `/dash` Головне | health line and Кімнати move to Now (slice 2b) | everything else on Головне has no home in the design: throughput, notices, lane quality, Разом, Ціна задачі, Задачі, Ліміти |
| `/dash` Маршрутизація, Історія | "stay as they are" | they stay, so their problems stay |
| `/providers` | "stay as they are" | everything below |
| `/settings` | "stay as they are" | everything below |
| hand-over, rooms-absent | not mentioned | wording and phone margin |

The design treats /providers, /settings and /dash's ops tabs as a stable back office. They are not
stable. Two of them lose the operator's input without telling him (P1, S1).

---

## /providers - keys, limits, paid mode

**What it is for.** The owner adds or replaces a provider's key, sets its limits, and switches paid,
last-chance and lead on or off. Nobody else acts here. He comes when a provider breaks, when a quota runs
out, or when he wants to add capacity.

Shots:
- the list: `providers_desk_light.png`, `providers_desk_dark.png`, `providers_p390_dark.png`, `providers_p360_light.png`;
- open cards: `providers_desk_light_open_github.png`, `providers_p360_light_open_cloudflare.png`;
- one whole card on a phone: `providers_p390_dark_card_nvidia_full.png`;
- the "Не додано" group: `providers_desk_light_notadded.png`.

**Information inventory.**
- *Shown:*
  - two facet rows (access, tags) with counts, a filter, and the groups "Додано 12" and "Не додано 39";
  - each card header: name, a state pill, the last error, an access pill, tag pills, the env var names,
    "N викликів · M провалів · P%";
  - each card body: why the provider is here, the note, the last save, last-chance and lead spend, the
    source of the numbers, and how to get a key;
  - the controls: the key box, three switches with order boxes, four or five limit boxes with long hints,
    and save / check / remove;
  - at the bottom, "Відповіді шлюзу": the last 6 gateway results.
- *Noise:*
  - The two facet rows say the same thing twice: безкоштовно 12 / безкоштовний тариф 12, за токени 14 /
    оплата за токени 14, локально 3 / локальний 3, хмарний акаунт 3 / 3. Every card repeats both pills.
  - The env var names (`CLOUDFLARE_API_KEY, CLOUDFLARE_ACCOUNT_ID`) sit in the header line. They are
    needed only inside the key box.
  - "Не додано" cards carry a "не додано" pill inside a group that is already called "Не додано".
  - The access facet shows raw registry slugs: `access_free_with_account 1` and `access_account_blocked 1`.
- *Missing:*
  - **Why a provider is in its state, and what to do.**
    - GitHub Copilot reads "чекає · моделі не відкриті · увійшли". The one thing to do is in the folded
      body, under "що бачить шлюз": "signed in … not yet added to the model list - press Save to route it".
    - LLM7, Ollama, SambaNova and OpenCode read "чекає" with 0 calls, and nothing says what they are
      waiting for.
  - **A truthful state.**
    - Mistral La Plateforme is a green "працює" with "16 викликів · 16 провалів", which is 100 % failed.
    - NVIDIA NIM is "працює" with 183 of 548 failed.
  - **The return time of a paused provider.** Already filed: rig-model-2026-10-04-the-panel-shows-paused-providers-with-a-return-time.

**Grouping and hierarchy.**
- The order inside "Додано" is failing → waiting → working, and that part is right.
- But the header line puts nine items in a row with equal weight. The state pill is the same size as
  "OpenAI-сумісний".
- The percent pill ("0.8%") sits right after "183 провалів", so it reads as a failure rate. It is the
  share of the day's quota ("від добової", in the code only).
- On a phone the first card starts 1.3 screens down, under the lede, 10 facet chips and the filter
  (`providers_p390_dark.png`).

**Actions and feedback.**
- **P1 (bug, high).** The page redraws itself every 120 s (`setInterval(boot, 120000)`) and also when a
  save finishes (`watchRequest` → `boot()`). The redraw rebuilds every card from scratch:
  - Every open card collapses. Measured: 3 open before `boot()`, 0 after, at all three sizes.
  - Every number typed but not yet saved is lost.
  - The new **live status line** (`[data-said]`: "збережено на панелі - чекаю…" → "шлюз забрав запит" →
    "маршрут працює") is redrawn inside a card that is now collapsed. So the one place that says whether
    the save took becomes invisible at the moment it has the answer. Only a toast is left, and a toast
    goes away.
  - If the gateway takes longer than 2 minutes, which the page itself says is normal, the line disappears
    mid-wait.
- The **switches look instant but are not.** Paid, last-chance and lead are checkboxes. They do nothing
  until "зберегти". The page shows no "не збережено" mark, and nothing warns when you leave a changed card.
- Save sends **every** limit box. The boxes are pre-filled with the provider's published limits
  (`suggested`). Nothing marks a value as "your cap" or "the provider's default", so a key save also
  writes the caps.
- "прибрати" and "забути вхід" ask for confirmation, and that is good. "лише перевірити" sits between
  save and remove with the same look as both.
- **The header row is not nested** (no buttons in a clickable header). Keep that.

**Mobile.**
- An open card is 1 364-1 576 px tall at 360 px, about two screens.
- The three switch rows are a 3-column flex. At 390 px the label wraps one or two words per line ("остання
  / надія / (платні / гроші / лише з …") beside a hint column of the same height
  (`providers_p390_dark_card_nvidia_full.png`).
- The "місце" order box is an unstyled white input in dark mode.
- The save / check / remove row is at the bottom of a two-screen card, with no sticky bar.

**Contrast and legibility.**
- It passes WCAG. Hints are 11 px, and there are many of them.
- `lcHint` has "ПЛАТНІ" in capitals and literal backticks: "`:free`".

**Ukrainian.**
- The chrome is natural, apart from these:
  - "моделі не відкриті": write "моделі не знайдено";
  - "лейн"/"лейнів" here, while /dash says "смуга" and "доріжка";
  - "головний сервіс: off": an English value;
  - "19d тому": an English unit;
  - "single-shot";
  - "last-chance" inside the Ukrainian text.
- Every limit hint, every provider description ("a free daily allowance on its own clock…"), and "звідки
  числа: documented: 40 requests a minute…" are English. They come from the registry (`caps[].why`,
  `row.why`, `limits.source`) and are shown under Ukrainian labels with no marker.

**Proposed layout (variant D, phone-first).**
1. **The header is one line in the state vocabulary**: the name, a state chip, then **one reason line
   that says what to do**:
   - "працює · 548 викл., 33 % провалів" in amber when failures pass a threshold;
   - "чекає: увійшли, але моделі не додано - натисни «зберегти»";
   - "пауза до 02:00 (квота)".
   - The access facet becomes a small grey label. Tag pills and env names move into the body.
   - The quota share gets its unit: "8 % добової квоти".
2. **"Потребує тебе" comes first.** Order the groups as needs-you (failing, or waiting for an owner step),
   then working, then not added. Fold the facets into a "фільтри" disclosure on the phone.
3. **The card body has four labelled blocks**: Ключ, Гроші (paid / last-chance / lead, each switch on its
   own row with the hint under it), Ліміти (the four boxes, each with "твоя межа" and "провайдер дає"
   apart), and Деталі (why, source, how to get a key: folded).
4. **A sticky action bar** on an open, changed card: "не збережено · зберегти · скасувати". After a save,
   the bar turns into the live status line and stays until the gateway answers.
5. **The redraw keeps the operator's place.** Open cards stay open, typed values stay, and the 2-minute
   refresh pauses while a card is open or changed.

---

## /settings - appearance, messenger, rig, dispatch

**What it is for.** The owner sets the panel's look, where Telegram notices go and which kinds, the rig's
language, and the instruction every new room starts with. He visits rarely, but each change matters
(quiet hours, which categories reach his phone).

Shots: `settings_desk_light_full.png` (Messenger blurred), `settings_p360_dark.png`, `settings_p390_light.png`.

**Information inventory.**
- *Shown:* four cards: Вигляд (5 fields), Месенджер (platform, destination, bot token, chat, who may act,
  11 category switches, quiet hours with from / to / mute-critical), Риґ (language), Диспетчеризація (the
  starting instruction).
  - Each field also shows a raw `where` badge (`browser`, `host`, `bridge`, `rig`), a hint, and a
    "читає: …" line.
- *Noise:*
  - The "читає:" lines are **English sentences under Ukrainian labels**, for example "читає: panel.js
    applyAppearance() on all four pages - this is the default a browser with nothing stored starts from".
    There is one per field, about 25 in all, and each category switch carries a list of script names.
  - The 2026-09-29 audit called this self-documentation a strength. For the author it is. For the operator
    on a phone it doubles the page (3 880 px at 390), and it is in the wrong language.
  - The `where` badges are raw English tokens.
- *Missing:*
  - Which categories are actually firing, and how many notices each sent today.
  - A preview of the theme or density before you save it.

**Grouping and hierarchy.**
- "Мова за замовчуванням" appears twice: the panel language (Вигляд, a select) and the rig's language
  (Риґ, a free-text box holding "uk"). Nothing says which is which.
- Диспетчеризація has the heading "Стартова інструкція" twice in a row.
- Messenger mixes three jobs in one card: the connection (platform, token, chat), who may act, and what
  is sent when. It is the longest card, and it holds the settings that matter most at night.
- The last line, "автоматизація налаштовується на вкладці «задачі»", is a link, and it is right. When
  slice 5 ships it has to point to /projects.

**Actions and feedback.**
- **S1 (bug).** Each card has its own "зберегти". `saveSection()` ends with `draw()`, which rebuilds
  **all four cards** from the server. Unsaved edits in the other three cards are silently thrown away.
  Example: change the quiet hours, then the theme, and save Вигляд. The quiet hours are back to what they
  were.
- The result line after a save is raw: "theme, density → збережено", or `JSON.stringify(refused)`.
- A change to theme or density shows only after save, and nothing says the page is changed and not
  saved.
- The category checkboxes are misaligned. The box sits above and to the left of its label, not beside it
  (`settings_desk_light_full.png`, "моделі й смуги" … "безпека").
- The starting-instruction textarea is about 200 px wide on a 1440 px screen, with an English placeholder
  ("e.g.: always write commit messages in English…").

**Mobile.**
- No overflow.
- 36 of 42 controls are under 32 px. The selects are 29 px tall, and the save pills are small.
- The nav is scrolled so that "налаштування" is visible, and the FreeLLM brand and "рев'ю змін" are cut
  off with no scroll cue (`settings_p360_dark.png`).

**Contrast.** It passes. The smallest text is 10 px: the `where` badges.

**Ukrainian.**
- "Риґ" (with ґ) is the only place the word is written in Cyrillic. Everywhere else it is "rig".
- "тримання смуг" means "lane holds", and it is unclear.
- "дерева задач, що лишились" is unclear.
- The "читає:" lines are English (see above).

**Proposed layout.**
1. **One save bar for the page**, sticky at the bottom on a phone. It shows "змінено: 3 поля · зберегти ·
   скасувати", and a save writes only the changed fields, wherever they are. No redraw throws input away.
2. **Messenger becomes three cards:**
   - **Куди**: platform, destination, chat, test.
   - **Що й коли**: the 11 categories as a 2-column checklist, each with "сьогодні: N", then the quiet
     hours.
   - **Хто може діяти**.
3. **Each field shows the Ukrainian label, the value and a one-line Ukrainian hint.** The `where` and
   "читає" lines move behind one "ⓘ як це працює" disclosure per field, and they stay English there,
   marked `lang=en`.
4. **Tell the two languages apart:** "Мова панелі" and "Мова кімнат (бриф)". Remove the duplicate
   heading. Widen the textarea to the card.

---

## /dash - стенд (Головне / Маршрутизація / Історія)

**What it is for.** The owner checks rig health, throughput, cost and the notices. The design keeps
Маршрутизація and Історія, and moves Головне's health line and its Кімнати block to Now.

Shots:
- Головне: `dash_desk_light_tab0_full.png`, `dash_p390_dark_tab0.png`, `dash_p360_light_tab0_full.png`;
- Маршрутизація: `dash_desk_dark_tab1.png`, `dash_desk_dark_tab1_full.png`;
- Історія: `dash_desk_light_tab2.png`, `dash_p390_dark_tab2.png`.

**Information inventory (Головне, 3 544 px desktop, 5 576-5 748 px phone).**
- *Shown:*
  - Стан: health pills;
  - Пропускна здатність: an 11-row table, with a filter;
  - "Простій доріжок";
  - За проектом: 11 collapsed project rows;
  - Сповіщення: "непрочитаних: 286 · … · усього 1303", the top 5 notices, and "позначити все прочитаним";
  - Смуги агента: a lane-quality probe table;
  - Разом: 8 tiles;
  - Кімнати: Робота 38 / Механіка 2;
  - Ціна задачі: 7 rows;
  - Задачі: a 12-row table with a filter, plus a link to /tasks;
  - Ліміти: the paid lanes and their reset times.
- *Noise:*
  - A filter box on tables of 11 and 12 rows.
  - "Задачі" repeats /tasks, which is linked right above it.
  - "За проектом" and "Ціна задачі" are both per-project lists of collapsed rows.
  - Each notice is 15 px bold, larger than the 14 px section headings. Five near-identical
    `rig-vhost-nfs-guard` lines are the loudest thing on the page.
- *Wrong or confusing:*
  - **The tab badge "286" is the unread-notice count, drawn as a red alarm.** 286 unread notices is an
    unread backlog, not 286 alarms. It sits on the tab you land on. Its contrast is 2.02:1 in dark mode.
  - The Кімнати line is English: "the canvas holds 40 conversation(s): 2 machinery, 38 work". So is the
    status pill "шлюз: connected".
  - "Разом" says "5 кімнат у роботі". "Кімнати" below says "Робота 38", with "з них впало 4".
  - In Пропускна здатність, "Кімнат запущено" reads 70 for both 7 д and 30 д. Either the history is only 7
    days deep or it is a real coincidence, and the page does not say which.

**Маршрутизація (9 419 px desktop, 16 403-17 061 px phone).**
- It has these blocks: Демо, Провайдери, Здоров'я маршрутів (about 50 rows), Черги моделей, Сервіси за
  добу and Політика.
- The Провайдери block is a **second, read-only providers list**. It has English descriptions cut
  mid-word ("…and the plan decides what answers. Our"), and it shows the same false "працює" for Mistral
  (16 of 16 failed) as /providers.
- In Здоров'я маршрутів, about 40 of the 50 rows are "100 % · 1.00", healthy routes listed at full
  height. The ten that matter are at the top, but the healthy forty make it a 17 000 px phone page.

**Історія.**
- The time axis is US: "4am … 12pm … 10/3/26", inside a Ukrainian UI.
- The legend reads "оновлено: -- викликів: -- …" until you hover a point. A phone cannot hover.
- The chart has two y-scales, and nothing says which line uses the right one.
- "рівень" is a fourth word for lane.

**Grouping and hierarchy.**
- Головне is "everything at once", in the order the code grew. Health is first, which is right.
- After that, the order is throughput, then projects, then notices, then lanes, then totals, then rooms,
  then cost.
- The page cannot answer the operator's question "is anything burning" without a scroll through all of
  it.

**Mobile.**
- No overflow. Tables become stacked cards, which works, but each throughput row is a 120 px card.
- The sub-tabs and the nav are 28-30 px tall.

**Ukrainian.** One concept has four names on this one page: **смуга** (Смуги агента, Ліміти: "платні
смуги"), **доріжка** ("Простій доріжок", "збій доріжки"), **рівень** (Історія, Відмови за причиною)
and, on /providers, **лейн**. Also:
- "За проектом" should be "За проєктом", per the 2019 orthography the rest of the panel follows.
- "3 кімната вже працювала" and "1 відкритих задач" are wrong plurals (see the vocabulary task).

**Proposed layout.**
- **Головне becomes "Стан rig"**, as slice 7 names it:
  1. the health pills;
  2. **one "що горить" list**: failed units, providers failing or out of quota, lanes degraded (with
     rig-panel-2026-10-03-the-panel-shows-which-model-serves-each-lane), and paid limits near their cap;
  3. the Разом tiles, with their units;
  4. throughput, collapsed to one row "за 7 днів: 6 злито · 70 кімнат · медіана до злиття 9 год", which
     expands to the table;
  5. notices as a triaged list (rig-panel-2026-09-29-the-notices-block-has-no-triage-only-a-count). The
     red badge counts only critical unread notices from the last 24 h.
  - Кімнати and За проектом / Ціна задачі / Задачі move out: rooms to Now, project figures to /projects.
- **Маршрутизація:**
  - The Провайдери block becomes "Провайдери з проблемами (3) → /providers".
  - Здоров'я маршрутів hides routes at 100 % behind "ще 40 здорових".
  - Демо moves to the apps page (rig-panel-2026-09-29-live-apps-and-demos-have-no-page).
- **Історія:** 24-hour Ukrainian time ("04:00", "3 жовт"), a legend that shows the last value without a
  hover, and a label on each axis.

---

## / - the standalone review (рев'ю змін)

**What it is for.** The owner picks a task with a room, reads its card and files, writes notes, and
merges or parks the branch. It is the panel's landing page today.

Shots:
- landing: `review_desk_light.png`, `review_p360_dark.png`, `review_p390_light.png`;
- a task picked: `review_desk_light_picked.png`, `review_p390_dark_picked.png`.

**Absorbed by the redesign.** Slice 2 makes `/` the inbox and moves this list to `/review`. Slice 4
reuses its files/diff/card as the Task page tab. Slice 7 removes the list. So I propose no layout here,
only the fixes that are cheap and protect a decision until slice 4 ships.

**Top problems.**
- **The decision buttons are live when nothing is picked.** "надіслати нотатки", "злити" and "лишити
  гілку" are enabled on the landing page, with two empty panes ("виберіть файл"). Measured:
  `disabled=false` at every size. Pressing "злити" opens a confirmation for "без гілки" and then posts
  `cid: null`.
- **"злити" looks the same whether the gate is open or closed.** On the picked pie-js-25 card, the card
  says "ворота: зачинені - рев'ю просило правки". The merge button sits beside the primary button with no
  sign that the gate refuses it.
- **On a phone, picking a task jumps to the card.** The task row opens the diff pane, which shows the
  card. The decision buttons are at y = 1 574 px on an 844 px screen, two screens down.
- **The counts carry no unit.** "26 / 47" carries no unit (filed: the-same-project-shows-three-counts,
  done; this header was missed). "потребує тебе 26" includes 13 tasks that are only "у рев'ю"
  (rig-panel-2026-09-29-the-inbox-counts-the-rigs-own-work-as-mine).
- **The wording is mixed.** The header reads "diff" and its toggle reads "дифф". "рев'ю: changes" is
  English. "6 кімната вже працювала" is a wrong plural.

---

## /tasks - project → task tree

**Absorbed:** fully, by /projects (slice 5).

Shots: `tasks_desk_light_full.png`, `tasks_p360_dark.png`, `tasks_desk_light_group.png`,
`tasks_p360_light_group.png`.

What the slice must not carry over:
- **Wrong plurals in every summary line**: "3 кімната вже працювала і лишила файл незмінним", "1
  відкритих задач", "червон(а/і)".
- **"з parentом і чеканням"** in the page lede: a Latin root with a Cyrillic ending.
- **Closed counts that disagree.** The open group says "закритих: 31" and the closed group says
  "Закриті (20)": the list is capped at 20 with no "ще 11". kontrl shows 45 against (20).
- **Raw markdown and cut text** in the about line: `**second spatial contract**`, backticks, cut
  mid-word at "what i".
- **An umbrella that contradicts itself.** pie-js-12 shows "ще не почато" beside "кімната вже працювала",
  while its stages are being worked on (filed: rig-panel-2026-09-29-stages-do-not-show-under-their-umbrella).
- **English inside Ukrainian lines**: "попередні спроби: 1, остання: finished: done".
- **"0 днів тому"**: write "сьогодні".
- **The ⚙ налаштування button wraps under the project name on a phone.** Slice 5 already plans its own
  row.

---

## Hand-over page (8099 → 8100)

**What it is for.** It sends a person who opened a page on the plain port to the TLS port, and carries
their local settings in the URL fragment. Nobody acts on it. It is seen for a moment, or for longer if
the move fails.

Shots: `handover_p390.png`, `handover_desk.png`.

Problems:
- **It is English only** ("Going to the panel's https port… Not moving? open it now · stay on the plain
  port"). It is the first thing a fresh phone sees.
- **It is always dark**, and it ignores the theme it is carrying.
- **At 390 px the box touches both screen edges**: the body has no side padding.

**Proposal:** a Ukrainian text with English under it, as `rooms.html` already does ("Переходжу на
захищений порт панелі…"). Add `padding:1rem` to the body.

## Rooms-absent page (501)

This page is reviewed from source only. It cannot be served on this rig. It is already bilingual, and it
links to /dash, /providers and /settings. Nothing to fix.

---

## Shared across these pages

- **The phone nav.**
  - The bar scrolls sideways (since rig-panel-2026-09-27-tasks-settings-readable-on-mobile), and the
    active tab is scrolled into view.
  - On /settings and /providers that pushes the brand and the first tabs off the left edge, with no
    fade or arrow to say there is more.
  - The out links (канва, код, шлюз) and EN are 26-28 px tall.
  - The redesign's top-fix 6 has the same need. Fix it once in `panel.css`.
- **One vocabulary.** The design's state vocabulary is used on none of these pages yet. Until slice 1
  ships, these pages should at least agree with each other:
  - one word for lane;
  - "проєкт";
  - plural agreement through one `plural()` helper in panel.js;
  - 24-hour times;
  - no English values ("off", "connected", "19d", "changes") in Ukrainian lines.
- **Refresh that throws away input**: /providers (P1) and /settings (S1). This is the rule the redesign
  must keep on every page it adds: a redraw never discards what the operator typed, or what he has open.

## Top 3 per page

| Page | 1 | 2 | 3 |
|---|---|---|---|
| /providers | the 2-min redraw and the post-save `boot()` collapse open cards, wipe typed values and hide the new live status line | the state lies or says nothing: "працює" at 16/16 failed; "чекає" with the next step folded away | phone card is two screens tall; switch labels wrap word-per-word; unstyled "місце" box; English hints |
| /settings | saving one card rebuilds all four and drops unsaved edits elsewhere | 25 English "читає:" lines and raw `where` badges double the page | Messenger is one 11-switch card with misaligned checkboxes; two unlabelled "Мова за замовчуванням" |
| /dash | Головне is 11 blocks in growth order; the red "286" tab badge is an unread backlog, not an alarm (2.02:1 dark) | four words for lane (смуга, доріжка, рівень, лейн) and English leftovers ("connected", "the canvas holds…") | Маршрутизація is 17 000 px on a phone: a second providers list with cut English text and ~40 healthy route rows; Історія uses US time and hover-only values |
| / review | злити / лишити гілку / надіслати are live with nothing picked | "злити" looks the same when the gate is closed | on a phone the buttons are two screens below the card; "26 / 47" has no unit |
| /tasks | wrong plurals and "parentом" in every summary | "закритих: 31" vs "Закриті (20)" with no "ще" | raw markdown and mid-word cuts in about lines |
| hand-over | English only | always dark | box touches the edges at 390 px |

## Task files

Filed in `docs/TASKS/proposed/`. Each one is a finished slice:

- `rig-panel-2026-10-04-a-provider-card-keeps-what-you-typed-and-shows-the-save-result.md` (P1 and the save bar)
- `rig-panel-2026-10-04-a-provider-says-its-real-state-and-the-next-step.md` (header, state truth, facets)
- `rig-panel-2026-10-04-the-provider-card-body-works-on-a-phone.md` (body layout, inputs, Ukrainian)
- `rig-panel-2026-10-04-settings-saves-only-what-changed-and-reads-in-ukrainian.md` (S1, the save bar, the regrouping)
- `rig-panel-2026-10-04-dash-main-says-what-is-burning-first.md` (Головне and Маршрутизація trimmed, Історія locale)
- `rig-panel-2026-10-04-one-vocabulary-and-a-phone-nav-that-shows-it-scrolls.md` (lane word, plurals, проєкт,
  English leftovers, hand-over text, the nav cue)
- `rig-panel-2026-10-04-review-buttons-wait-for-a-pick-and-the-gate.md` (the standalone review, until slice 4)

Referenced, not duplicated:
- rig-panel-2026-09-29-the-notices-block-has-no-triage-only-a-count
- rig-model-2026-10-04-the-panel-shows-paused-providers-with-a-return-time
- rig-panel-2026-09-15-a-saved-provider-that-can-never-answer-still-reads-as-saved
- rig-panel-2026-10-03-the-panel-shows-which-model-serves-each-lane
- rig-panel-2026-09-29-live-apps-and-demos-have-no-page
- rig-panel-2026-09-29-the-inbox-counts-the-rigs-own-work-as-mine
- rig-panel-2026-09-29-stages-do-not-show-under-their-umbrella
- rig-panel-2026-09-29-small-polish-favicon-and-mixed-language-labels
- rig-panel-2026-09-29-the-panel-server-carries-its-whole-front-end-as-python-strings
