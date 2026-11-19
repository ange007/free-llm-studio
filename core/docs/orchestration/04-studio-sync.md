# Узгодження з free-llm-studio

Для агента, який реалізує оркестрацію в `free-llm-studio` (план `docs/plans/PLAN-fl-orchestrate-integration.md`,
фази F1–F6). Документ перелічує зміни в контракті core, які приносить цей план, і що studio має зробити,
може зробити або не повинна робити. Контекст — [00-architecture.md](00-architecture.md), деталі core —
[01-free-llm.md](01-free-llm.md), кроки — [05-implementation-steps.md](05-implementation-steps.md).

## 1. Головне

- **Studio лишається на базових (mixed) lanes.** Кімнати, scout, ladder, review працюють як зараз.
  Розділення `-free`/`-paid` — лише для зовнішніх агентів (OpenCode, IDE).
- Усі зміни контракту core — **additive**: нові поля й нові рядки, жодне наявне поле не змінює значення,
  літеральні `POOLS` (`lane_roles.py:395-405`) не змінюються, `guard.json` лишається v1, `usage.json` — v2.
- Core-зміни треку P2–P4 мерджаться **після** F1 studio і несуть I8-нотатку. Studio оновлює `core.pin`,
  коли сама вирішить, і проганяє свої pin-тести.

## 2. Зміни контракту і що з ними робити

| # | Зміна в core | Де studio це побачить | Ламає? | Що робити studio |
|---|---|---|---|---|
| 1 | Нові рядки в guard.json `lane_roles.lanes`: `<lane>-free` для `code, review, reasoning, plan, strong, fast, bulk`; `<lane>-paid` (лише за opt-in policy); `vision` (рядок є завжди, lane-група — лише якщо оператор додав `tiers: vision`) | `laneroles.published()`, похідні пули `client`, `loop`, `paid` | Ні. `test_one_place_rules_2026_11_11.py` пінить лише літеральні `POOLS` | Нічого обов'язкового. Варіанти мають `rooms: False` і `client: "no"` (не успадковують `client` бази), тож у пулі `client` їх немає; у `panel_main` вони можуть з'явитися лише через `loop`. `-paid` варіанти — у пулах `paid` і `paid_by_design`. `vision` має `client: "no"`, `rooms: False` |
| 2 | `ladder` / scout | `_LANE_RE = ^[a-z][a-z0-9]{1,20}$` (`ladder.py:120`) | Ні | Нічого: дефіс не проходить, тож scout ніколи не маршрутизує на варіанти. Це бажана поведінка — не розширювати regex |
| 3 | `base_lane` / `lane_deployments` (`-fbN`) | `code-free-fb1` → `code-free` | Ні | Нічого |
| 4 | Нове поле guard.json **`lane_cards`** (картки lanes: `band`, `contextTokens` — гарантований мінімум по fallback-графу, `headContextTokens`, `outputTokens`, `toolCall`, `vision`, `families`, `basis`, `checkedAt`) | файл guard.json, який studio вже переносить | Ні | **Може** використати замість хардкоду вікон (коментар `canvas_ui_tool.py:646` про 262 144 для `code`) і для розміру brief у scout. Окремий маршрут у rig-api не потрібен — дані вже в guard.json |
| 5 | Нові поля ролей у `lane_roles.lanes[x]`: `strict_free`, `external`, фільтр модальності для `vision`; нове значення `paid: "only"` | guard.json | Ні: studio читає `client, shape, tools, category, why, patience, rooms` | Нічого. Якщо колись читатиме `paid` — `only` означає «лише платні рядки» |
| 6 | `price_class` — **без змін** (`free`/`included`/`priced`/`unknown`). Нове поле `band` є лише в картках | `ladder.deployment_class` | Ні | Нічого. Семантика збігається: `included` — це гроші (квота підписки) |
| 7 | Task Assessment: новий context-ключ `has_images` (additive); етапи можуть мати `required_capabilities: ["vision"]` | клієнт `rigcore/assessment.py` через rig-api | Ні: читач studio не вимагає повної схеми й не читає capabilities | **Може** передавати `has_images`, якщо задача має зображення |
| 8 | `GET /v1/task-capabilities` приймає generation-ключ клієнта (лише GET, картки лише доступних ключу lanes) | — | Ні | Нічого; studio краще читати `lane_cards` з guard.json (п. 4) |
| 9 | `workstation-key` будує список із `lane_roles` (aliases + `-free` варіанти + базові external lanes на перехідний період + public names) | ключі IDE-клієнтів | Ні для кімнат | Якщо studio випускає або оновлює workstation-ключі — після оновлення в них з'являться `-free` імена |
| 10 | Новий opt-in платний клієнтський ключ і gate для `-paid` lanes | — | Ні | Нічого; кімнати й надалі витрачають гроші лише через ladder → `last-chance` |
| 11 | Unit `task-assessment-http` отримує `User=` і sandbox-налаштування; дубль дверей `litellm/task-assessment` (:4087) прибирається | двері на 127.0.0.1:4100, які F1 викликає через rig-api | Ні: порт і контракт POST не змінюються | Перевірити після оновлення, що rig-api досі читає токен (`/etc/litellm/assessment-token`) — якщо власник файлу зміниться разом із `User=`, оновити права читання для rig-api |
| 12 | Трек E: аналізатор точніше рахує scope (шляхи файлів у брифі), complexity (розмір), risk (межі слів), роль єдиного етапу за типом задачі; форма документа й `schema_version` не змінюються | значення `analysis.complexity/risk/scope` і `recommendation.stages` у відповіді Assessment | Ні за формою; змінюються числа | Scout studio читає ці числа як докази (I3): перевірити свої пороги після оновлення; деталі — [06-assessment-eval-2026-11-18.md](06-assessment-eval-2026-11-18.md) |
| 13 | E-18: аналізатор надійніше читає розмір із `context.affected_files`/`changed_lines` | запит studio до Assessment (F1) | Ні | **Рекомендовано:** передавати числа зі свого `size_log` (кількість файлів, рядків diff, якщо відомі до старту) — без них розмір із тексту читається слабко (06 §10) |
| 14 | Lane `vision` (P4-3) не має дефіса, тож проходить фільтр імен studio; `routable` — список заборонених імен і не читає `rooms`/`paid` | scout studio | **Так, ризик I1**: scout міг би маршрутизувати кімнату на `vision` | **До** того, як core увімкне `vision` на хості: `routable` і читачі пулів мають поважати опубліковані `rooms: False`/`paid` з `lane_roles.lanes` (не лише імена). Core не вмикає `vision` у прикладі policy, доки studio цього не зробить |
| 15 | Варіанти `-free` ділять deployments із базою | usage.json `day.rows` за alias | Ні | Один deployment може рахуватись під `code` і `code-free`; F5 (lane auto-react) має групувати за базою (`variantOf` у картках) |
| 16 | Плагін: питання з відповідями й режим `questions.mode=recommended`: припущення (assessment `missing_information` -> нотатка scout) не є вимогами власника | handoff рев'юера плагіна: «These assumptions were taken without the user…» | Ні | Паритет: reviewer studio має вважати припущення scout оскаржуваними, а не вимогами власника; studio поки нічого не робить, **перевірити** |

## 3. Чого studio робити не повинна

- Не маршрутизувати кімнати на `-free`/`-paid` варіанти й не додавати їх у `FALLBACK`/`POOL_OF`.
- Не дублювати обчислення карток — читати `lane_cards`.
- Не змінювати core у своєму дереві (`core/`) — лише bump `core.pin`.
- Не плутати терміни: у core-документах **band** = клас ціни (`free`/`included`/`priced`); у studio
  «money bands» (F6) = lanes `last-chance`/`lead`/`plan-paid`. Це різні речі; при потребі називати F6
  «money lanes».

## 4. Порядок

1. Studio завершує F1 (маршрут rig-api до дверей). Core у цей час робить лише трек P0/P1 (plugin і
   гігієна), який studio не зачіпає, крім п. 11 (unit).
2. Core мерджить P2 (картки), P3 (варіанти), P4 (vision) з I8-нотатками в commit.
3. Studio оновлює `core.pin`, проганяє `tests/test_one_place_rules_2026_11_11.py` і свої тести читачів
   guard.json, за бажанням підхоплює `lane_cards` (п. 4).

## 5. Рев'ю F1–F5 (2026-11-18)

Незалежне рев'ю реалізації studio лежить у репозиторії studio (дослідження за 2026-11-18, «fl-orchestrate F1-F5 review»)
(два HIGH щодо I2 — бюджет запуску скидається після кожного перепланування й не охоплює частину кімнат; F6 не почато).

## 6. Відкриті питання для власника studio

- Чи показувати варіанти lanes у панелі studio (п. 1)?
- Чи переводити розмір вікон canvas/scout на `lane_cards.contextTokens` (п. 4)?
