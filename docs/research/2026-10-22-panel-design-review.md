# Panel visual design and UX review (2026-10-22)

An independent reviewer (no prior context) read 99 screenshots of the LIVE panel, taken read-only on CT 109 against
`https://127.0.0.1:8100`. They cover 8 pages plus one task page, at desk 1440x900 and mob 390x844, in the light and
dark themes. The reviewer also read `devtools-stacks/review-panel/` (panel.css, dash.css, review.css, the `<style>`
of each `pages/*.html`, panel.js). Contrast ratios were computed from the actual colour values (WCAG 2.2).

The operator checked these claims against the code and on screenshots: #1 (`panel.css:38` has no `margin:auto`; the
pages override the width with 880/980/1000/1560px), #4 (`panel.css:84-85` gives every `.field input`, checkboxes
included, `min-width:220px`; `desk-light-settings-4`), #5 and #6 (`desk-light-home-1`) and #7 (`dash.html:548`).

The owner's own notes, before the review: content is not centred, some blocks have no padding between them, some
places lack visual separation, maybe low contrast. All four are confirmed.

The review text follows as written (in Ukrainian, for the owner).

## 1. П'ять найбільших проблем

1. Контент притиснутий ліворуч, і ширина стрибає між сторінками (880 / 980 / 1000 / 1180 / 1560px). На 1440px праворуч лишається 260–580px порожнечі.
2. Поверхні й межі майже не розрізняються в обох темах (1.06–1.31:1). Межі полів і кнопок мають 1.18–1.31:1, а WCAG 1.4.11 вимагає 3:1.
3. Прапорці в налаштуваннях зламані: `.field input{min-width:220px}` діє й на checkbox, тому квадрат стоїть за 110px від краю, підпис за 220px, і довгий підпис переноситься в чужу колонку.
4. Ієрархія заголовків перевернута: h2 (14px) менший за основний текст (15px), а на dash, settings і providers немає h1.
5. Між блоками нульові відступи (`details.fold` без margin), а перший рядок головної «дірявий»: посилання мають порожній відступ ~24px і висоту 44px.

## 2. Знахідки

| # | сторінка(и) | що не так | виправлення | пріор. | обсяг |
|---|---|---|---|---|---|
| 1 | усі, desk | `panel.css:38` `main{max-width:1180px}` без `margin:auto`; сторінки перевизначають ширину (`now.html:14` 1560, `inbox.html:14` 980, `providers.html:13` 1000, `settings.html:11` 880) | `main{max-width:var(--w,1200px);margin-inline:auto;padding-inline:clamp(12px,3vw,32px)}`, у сторінках лише `--w`; внутрішню частину `.topbar` вирівняти так само | P1 | S |
| 2 | усі | Картки не відрізняються від фону (light 1.06:1, dark 1.08:1), `--line` має 1.25/1.21:1 (`panel.css:10,22`) | токени з розділу 3: темніший `--bg`, контрастніший `--line`, `--shadow-1` на `.pcard,.proj,.prov,details.fold,table.rt,.card` | P1 | M |
| 3 | settings, inbox, proposed, providers | Межі `.btn` (`panel.css:284`), `.field input` (`:84`), `.seg` (`settings.html:24`) мають 1.18–1.31:1; кнопка `.btn` у dark ≈1.0:1 | новий `--border-ctl` (light `#7f8896` 3.58:1, dark `#6b7586` 3.67:1) на `.btn, .field input, .field select, .tbar input, .seg, .stepper, dialog.ask` | P1 | S |
| 4 | settings | `min-width:220px` діє на checkbox; `.switch+.hint{margin-left:29px}` уже не збігається з підписом | `.field input:not([type=checkbox],[type=radio])` | P1 | S |
| 5 | home | `.weather a.hl` (`now.html:30`) має inline-flex, min-height 44px і padding 8px, а `.hl::before` без класу рівня лишає порожній квадрат | `.weather a.hl{display:inline;min-height:0;padding:0;font-size:inherit}`, `::before` без рівня прибрати, `.whl` зробити сіткою | P1 | S |
| 6 | home, inbox | `details.fold` (`panel.css:450`) не має margin, тому блоки злипаються | `main.redo>*+*{margin-top:var(--s-3)}`, `details.fold+details.fold{margin-top:8px}` | P1 | S |
| 7 | dash (dark) | Бейдж «Головне»: `#fff` на `--bad #ff9aa2` = 2.02:1, стиль інлайном (`dash.html:548`) | клас `cnt bad` з токенами `--st-gaveup`/`--on-gaveup` | P1 | S |
| 8 | усі | 15 розмірів шрифту; h2 14px < body 15px; на providers h2 13px | шкала з розділу 3, `h2{font-size:var(--fs-lg);font-weight:600}` | P1 | M |
| 9 | dash, settings, providers | Немає h1, і сторінки не мають класу `main.redo` | один компонент `.page-head` (h1 24px + `.sub`) і перехід на `main.redo` | P2 | M |
| 10 | proposed | `.redo .grp{margin:18px 0 8px}` випадково діє на фільтри `.pfilt .grp`, звідси 40–54px порожнечі | `.pfilt .grp{margin:0}` або перейменувати на `.fgrp` | P2 | S |
| 11 | proposed, inbox, providers, dash, settings | Чотири різні вигляди «вибраного»; `.btn[aria-pressed=true]` суцільний `--ink` (`panel.css:355`) | один стан: `--sel` фон, межа й `inset` у `--accent` | P2 | S |
| 12 | dash | Сповіщення стилізовані інлайн (`dash.html:668-672,719`), для `.item` немає CSS, рядки ~150 символів | клас `.notice` у картці, `.unread` з лівою смугою, обрізати до 2 рядків | P2 | S |
| 13 | dash | Заголовки числових колонок ліворуч, а числа праворуч (`panel.css:107,110`) | `.rt th.num{text-align:right}` і `class=num` на `<th>` | P2 | S |
| 14 | providers, dash (mob) | Текст, приглушений через opacity, дає 1.89–3.41:1 (`panel.css:138,140,219`, `providers.html:123`) | колір `--dim` замість opacity, мінімум 12px; неактивний чіп малювати пунктиром | P2 | S |
| 15 | dash, settings | Текст 10–11px (`.where`, `.pill`, `.hist`), «як це працює» повторюється ~25 разів | мінімум 12px; «детальніше» один раз на поле | P2 | S |
| 16 | усі (mob) | Верхня панель на телефоні показує лише «FreeLLM», 44px смуги марно | на ≤720px сховати або показувати назву сторінки | P2 | S |
| 17 | dash, providers, settings, proposed (mob) | Сторінка в меню «ще» не підсвічена в нижній панелі (`panel.js:739-744`) | `class=on` на `<details>` і `.tabbar>details.on>summary` | P2 | S |
| 18 | dash (mob) | Елементи менші за 44px: `.tabs button` 30px, `.fchip` 26px, `.noticesMarkBtn` 28px | додати їх у `@media (pointer:coarse),(max-width:720px)` з `min-height:44px` | P2 | S |
| 19 | settings, providers (mob) | Власний `main{padding:14px 18px}` перекриває мобільні 12px | прибрати `padding` зі сторінок | P2 | S |
| 20 | projects | Монотипні слаги в колонках ~160px ламаються на 3–4 рядки | `.cell code{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}` + `title`; перша колонка `minmax(200px,1.2fr)` | P2 | S |
| 21 | proposed, dash | Описи ~170 символів у рядку | `max-width:80ch` на текстових блоках | P2 | S |
| 22 | inbox, task (desk) | `details.says>summary{min-height:44px}` діє на всіх ширинах | 44px лише під `pointer:coarse` | P3 | S |
| 23 | settings, providers | Висота контролів 44 / 44 / 32px поруч | `--ctl-h`: 36px на десктопі, 44px на дотик | P3 | S |
| 24 | dash, providers, home, projects | Чотири різні маркери розгортання | один маркер скрізь | P3 | S |
| 25 | home (desk) | Колонки різної висоти, під двома ~650px порожнечі | квоти на всю ширину під колонками | P3 | M |
| 26 | dash | Картки «Разом» переносять одну на новий рядок | `grid-template-columns:repeat(auto-fill,minmax(150px,1fr))` | P3 | S |
| 27 | усі | 11 радіусів, 25 значень відступів | токени з розділу 3 | P2 | M |
| 28 | усі | Дві точки перелому, 640 і 720px (з коду) | одна, 720px | P3 | S |
| 29 | dash, settings | `overflow:hidden` обрізає кільце фокусу (з коду) | `outline-offset:-2px` там | P3 | S |
| 30 | dark | Білий на `--accent #4c8dff` = 3.20:1 (`.btn.go`, з коду) | `--accent-solid #2f6fe0` (4.70:1) | P3 | S |
| 31 | усі | Вписані кольори (`panel.css:42-43,177-178`, `dash.css:24`, `#c33`) | токени `--code`, `--on-accent`, `--scrim` | P3 | S |
| 32 | dark | `--good/warn/bad-line` 1.46–2.22:1 | ~2.5:1 або тонований фон | P3 | S |
| 33 | task | Лічильники у верхній панелі й вкладки на /task виглядають інакше (не перевірено) | звірити розмітку `.cnt` | P3 | S |

## 3. Токени (усунути причину, а не латати місця)

```css
--s-1:4px; --s-2:8px; --s-3:12px; --s-4:16px; --s-5:24px; --s-6:32px; --s-7:48px;
--fs-xs:12px; --fs-sm:13px; --fs-md:15px; --fs-lg:17px; --fs-xl:20px; --fs-2xl:24px; --lh-tight:1.3; --lh:1.5;
--w-narrow:880px; --w-page:1200px; --w-wide:1440px; --gutter:clamp(12px,3vw,32px); --measure:80ch;
--r-sm:6px; --r-md:10px; --r-pill:999px;
--ctl-h:36px;   /* 44px under pointer:coarse */
main{max-width:var(--w,var(--w-page));margin-inline:auto;padding:var(--s-4) var(--gutter) var(--s-7)}
```

| токен | light | контраст | dark | контраст |
|---|---|---|---|---|
| `--bg` | `#f1f3f6` | — | `#0d0f13` | — |
| `--panel` | `#ffffff` | 1.11 до bg | `#181c23` | 1.12 до bg |
| `--raise` | `#eceff3` | 1.15 до panel | `#222832` | 1.15 до panel |
| `--line` (декор) | `#d6dbe2` | 1.39 | `#2f3641` | 1.40 |
| `--border-ctl` (нове) | `#7f8896` | 3.58 | `#6b7586` | 3.67 |
| `--ink` | `#181c22` | 17.1 | `#e6e8eb` | 13.9 |
| `--dim` | `#5b6572` | 5.92 | `#959eac` | 6.32 |
| `--accent` (текст) | `#1a63d8` | 5.50 | `#5b97ff` | 5.95 |
| `--accent-solid` + `#fff` | `#1a63d8` | 5.50 | `#2f6fe0` | 4.70 |
| `--shadow-1` | `0 1px 2px rgb(16 24 40/.06)` | — | `0 1px 0 rgb(255 255 255/.03) inset, 0 1px 2px #0008` | — |

Різниця поверхонь 1.1:1 — це нормально. Відокремлення має давати поєднання межі, тіні й відступу. Лише межі
елементів керування повинні мати 3:1, тому для них окремий `--border-ctl`. `--sunk`, `--press`, `--sheen` злити в
`--raise` і `--sunk`. `--good/warn/bad-line` замінити тонованим фоном. Зі сторінок прибрати `main{max-width;padding}`.

## 4. Що зберегти

- Словник станів (`panel.css:225-280`): кожен стан має свою форму і колір, пари `--on-*` дають ≥4.5:1, є `prefers-reduced-motion`.
- Темна тема без чистих чорного й білого.
- Глобальне кільце фокусу `:focus-visible`.
- Неактивні кнопки пунктирні, а не прозорі.
- На телефоні таблиці стають картками й горизонтальної прокрутки немає.
- Нижня панель із `safe-area`.
- Картка «Потребує мене» — найкращий компонент панелі і зразок для `.prov` і `.proj`.
- Прикріплена панель збереження, `tabular-nums`, вкладки в URL.
