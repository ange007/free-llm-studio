# Оркестрація агентів — кроки реалізації

Канонічний список кроків. Кожен крок — одна логічна зміна, один commit, власний тест. Виконувати по
порядку всередині треку; залежності між треками вказано в кроках. Перед початком прочитати
[00-architecture.md](00-architecture.md) (що будуємо) і відповідний розділ [01](01-free-llm.md) /
[02](02-plugin.md). Знахідки з ID (NEW-xx, AUD-xx) — у [03-audit-2026-11-18.md](03-audit-2026-11-18.md).

## Правила для виконавця

1. **Правила core** (`AGENTS.md`): жодних імен провайдерів/моделей у коді; пороги — ключі policy або
   `hooks.env` через `lib/env.py`; `config.yaml`/`providers.yaml` — лише через `gateway_store`; склад lanes —
   лише `model-plan`; байти на диск — `lib/filestore.atomic_write`; новий файл → рядок у
   `install/manifest.tsv`; unit, що витрачає гроші, — `enable=no`; `lib/` — лише stdlib.
2. **Контракт**: додати поле — можна без bump; змінити/прибрати — bump `version` + запис у
   `docs/contract.md`. Snapshot карток лишається `schemaVersion: 1` (plugin відкидає інші).
3. **Тести**: core — `python3 tests/<name>.py` (простий скрипт, офлайн, без `/etc/litellm`, назва за
   виміряною проблемою); plugin — `cd agent-tools/opencode/fl-orchestrate && npm test` **у WSL** (на
   Windows через UNC `npm test` не працює, частина тестів падає через ACL — див. 03 §5). У WSL системний
   `node` — v12; брати новіший: `export PATH=$HOME/.nvm/versions/node/v22.23.1/bin:$PATH`. Новий тест-файл
   plugin додати в `scripts.test` у `package.json`.
4. **Гроші**: будь-який новий шлях до платного виклику мусить проходити `escalation.mode` (00 §5). Якщо крок
   цього не забезпечує — крок не готовий.
5. **Не чіпати чужі незакомічені зміни.** На 2026-11-18 у дереві є незакомічені `gui.tsx`, `docs/contract.md`,
   `install/manifest.tsv`, `litellm/model-bootstrap`, `litellm/workstation-key` і нові файли дверей. Перед
   кроком, що їх зачіпає, з'ясувати у власника, чи їх уже закомічено.
6. **Commit**: англійською, коротко, що змінилося в поведінці; якщо змінено контракт — так і написати.
7. **Studio**: кроки з позначкою «Sync» мають I8-нотатку в commit (див. [04-studio-sync.md](04-studio-sync.md)).

## Огляд

| Трек | Мета | Кроки |
|---|---|---|
| P0 | Безпека й гігієна | S-1, P0-1 … P0-7 |
| P1 | Plugin: band і каскад | P1-1 … P1-9 |
| P2 | Картки lanes | P2-1 … P2-12 |
| P3 | Варіанти `-free`/`-paid`, ключі | P3-1 … P3-5 |
| P4 | Vision | P4-1 … P4-4 |
| E | Точність аналізатора задач | E-0 … E-18 |
| P6 | Паритет плагіна зі studio | P6-1 … P6-6 |
| P7 | Економія: модель за складністю, контекст без повторного пошуку | P7-1 … P7-3 |
| P5 | Відкладено | P5-1 … P5-3 |

Рекомендований порядок: S-1 → P0 → P1 → P2 (core-частина після F1 studio) → P3 → P4. Трек E — паралельно з P2
(core, лише `task_analysis.py`), бо від нього залежать рівні L1/L2 і хибні `premium_preferred`. P5 — окремим рішенням.

---

## Трек P0 — безпека й гігієна

### S-1 — Live-інвентаризація lanes (лише читання)
- **Мета:** фактичні характеристики кожної lane для рішень щодо довгого контексту, `plan` і free-гарантії.
- **Дія:** через наявний тунель (`connect-assessment.ps1` або SSH до шлюзу) прочитати
  `GET /v1/task-capabilities` з assessment-токеном. На шлюзі прочитати `config.yaml` (лише читання) і
  для кожної lane з `paid: no` перелічити рядки, у яких `model_info.price_class != "free"`.
- **Результат:** заповнити таблицю [03 §4](03-audit-2026-11-18.md): lane, priceClass, contextTokens,
  outputTokens, toolCall, capabilities, рядки ≠ free у lanes з `paid: no`.
- **Стан:** зроблено 2026-11-18 — див. 03 §4 (знахідки S1-01…S1-03).
- **Не робити:** нічого не змінювати на шлюзі; не виводити токени в документ.
- **Приймання:** таблиця заповнена; висновок: чи вміщує якась lane 300K; чи `plan` сьогодні `free`.

### P0-1 — GUI не вмикає платне без згоди (NEW-01, critical)
- **Файли:** `agent-tools/opencode/fl-orchestrate/gui.tsx`, `settings.js`, тест `tests/test-settings.js`
  (або новий `tests/test-gui-policy-default.js`, якщо логіку винесено в чисту функцію).
- **Зміна:**
  1. Дефолт сигналу policy — `"free_first"` (`gui.tsx:156`), fallback при читанні профілю —
     `result.effective?.policy ?? "free_first"` (`gui.tsx:184`).
  2. При Save (`gui.tsx:240-244`) не записувати `policy`, якщо користувач її не змінював (порівняти з
     завантаженим значенням); винести побудову профілю в чисту функцію в `settings.js`, щоб її тестувати.
- **Не робити:** не міняти семантику `balanced`/`quality_first` у runner (це P1-5).
- **Тест:** профіль без policy + Save без зміни policy → у збереженому профілі немає `policy`; ефективна
  policy = `free_first`.
- **Приймання:** тест проходить; `npm run build:gui` збирається.
- **Стан:** зроблено 2026-11-18: `gui-profile.js` (`buildSavedProfile`, `DEFAULT_POLICY`), тест
  `tests/test-gui-profile.js`; Save неактивна до успішного завантаження налаштувань. Збірку GUI перевірити
  через `link-opencode.ps1` (у `node_modules` лінуксові нативні бінарники rollup).

### P0-2 — Одні двері Task Assessment (AUD-11)
- **Файли:** `litellm/task-assessment` (видалити), `docs/contract.md` §1b/§1c (перевірити посилання).
- **Зміна:** `grep -rn "task-assessment\b\|4087\|healthz" litellm tests docs install agent-tools` — якщо
  посилань, крім самого файлу, немає, видалити `litellm/task-assessment`. Якщо потрібен `/healthz` — додати
  його в `task_assessment_http.py` (`do_GET`) з тестом у `tests/task-assessment-http.py`.
- **Приймання:** `python3 tests/task-assessment-http.py` проходить; `bash tests/smoke-install.sh` проходить.
- **Стан:** зроблено 2026-11-18: посилань не було; незакомічений файл перенесено в резервну копію
  `../free-llm-task-assessment-4087.bak` поза репозиторієм.

### P0-3 — Документи контракту відповідають коду (AUD-12, AUD-20)
- **Файли:** `docs/contract.md`, `docs/tiers.md`, `README.md`, `SETUP-PC.md`.
- **Зміна:** (а) `contract.md:11, 119`: usage.json — version 2 (як пише `model-usage-json:51`); (б) за
  рішенням власника незакоміченої зміни aliases: або прибрати з документів обіцянку `claude-*` aliases
  (`contract.md:32-34`, `tiers.md:62`, `README.md:43`, `SETUP-PC.md:181-182, 287`), або повернути aliases у
  `model-bootstrap`/`workstation-key`.
- **Приймання:** `grep -rn "claude-opus\|claude-sonnet" docs README.md SETUP-PC.md` відповідає рішенню.

- **Стан:** зроблено 2026-11-18: usage.json v2 у `contract.md`; обіцянку `claude-*` aliases прибрано з
  `contract.md`, `tiers.md`, `README.md`, `SETUP-PC.md`.

### P0-4 — Unit дверей не працює від root (NEW-16)
- **Файли:** `litellm/task-assessment-http.service`, `install/manifest.tsv` (якщо потрібен новий користувач),
  `tests/task-assessment-provision.py`.
- **Зміна:** окремого системного користувача в ядрі немає (інсталятор не створює користувачів, усі unit
  працюють від root), тож новий install-контракт не вигадуємо. Лишаємо root, але звужуємо радіус дії:
  `NoNewPrivileges=yes`, `ProtectSystem=strict`, `ReadWritePaths=-/etc/litellm` (лише каталог токена
  `{etc}`), `ProtectHome=yes`, `PrivateTmp=yes`, `PrivateDevices=yes`, `ProtectKernel*`, `ProtectControlGroups`,
  `RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX`, `RestrictSUIDSGID`, `LockPersonality`,
  `MemoryDenyWriteExecute`, `SystemCallArchitectures=native`, порожній `CapabilityBoundingSet=`. Читання
  `config.yaml` і stores лишається (strict дозволяє читання); токен лишається 0600 root, тож rig-api і
  `--export-token` через sudo працюють як раніше. Тест: `tests/task-assessment-unit-is-sandboxed.py`.
- **Не робити:** не змінювати порт і контракт POST.
- **Sync:** studio п. 11 — rig-api читає той самий токен-файл; перевірити права.
- **Приймання:** `python3 tests/task-assessment-provision.py` проходить; `bash tests/smoke-install.sh` проходить.
- **Стан:** зроблено 2026-11-18: unit у пісочниці без нового користувача (див. Зміна); окремий користувач — лише якщо ядро колись отримає механізм service-user.

### P0-5 — Усі тести plugin у `npm test` (AUD-17)
- **Файли:** `agent-tools/opencode/fl-orchestrate/package.json`.
- **Зміна:** додати `node tests/test-gates.js` і `node tests/test-module-shape.js` у `scripts.test`.
  `tests/test-offline-smoke.js` **не додавати**: він читає справжній глобальний `opencode.jsonc` користувача
  (у WSL без нього падає з `ENOENT`) — це ручний smoke інсталяції, не герметичний тест. Позначити це в
  коментарі на початку файлу.
- **Приймання:** `npm test` у WSL проходить повністю.
- **Стан:** зроблено 2026-11-18 (разом із P0-1, P0-2).

### P0-6 — Allowlist конфігурації і GET карток (AUD-15, NEW-12)
- **Файли:** `contracts.js` (`CONFIG_SHAPE`), `settings.js:10-12`, `litellm/task_assessment_http.py`,
  `tests/test-contracts.js`, `tests/test-settings.js`, `tests/task-capabilities.py`.
- **Зміна:**
  1. Одна спільна константа ключів `generation` для `contracts.js` і `settings.js` (експорт із
     `contracts.js`), включно з `capabilitySnapshotFile`, `capabilitySnapshotEnv`; додати
     `capabilityGatewayOrigin` (зараз читається в `runner.js:703`, `v2.js:158`, але відкидається).
  2. У дверях GET `/v1/task-capabilities`: кеш побудованого документа на 30–60 с (не перечитувати
     config і stores на кожен запит); перевірка розміру відповіді вже є — додати тест розміру.
- **Приймання:** тест, що профіль із `capabilityGatewayOrigin` проходить валідацію; тест кешу (два GET → одна
  побудова); усі тести проходять.

- **Стан:** зроблено 2026-11-18: `GENERATION_KEYS`/`PROFILE_GENERATION_KEYS` експортує `contracts.js`, профіль GUI
  не може задавати джерело snapshot і origin; кеш `TASK_CAPABILITIES_CACHE_SEC` (30 с).

### P0-7 — Snapshot без кроків fallback (S1-01)
- **Файли:** `litellm/task_capabilities.py` (`read_snapshot`, рядки ~100-102), `tests/task-capabilities.py`.
- **Зміна:** той самий фільтр `-fb\d+$` застосувати й до ключів `router_settings.model_group_alias`, які
  додаються в `names`. Aliases без суфікса (`lane`, site-aliases) лишаються.
- **Тест:** конфіг з alias `code-fb6` → його немає в `lanes`; alias `lane` є.

- **Стан:** зроблено 2026-11-18: функція `lane_names` у `task_capabilities.py`.

---

## Трек P1 — plugin: band і каскад

### P1-1 — SPIKE: класи помилок дочірньої сесії (NEW-07)
- **Мета:** дізнатися, що OpenCode 1.19 (V1) і 2.3 (V2) кладуть у `info.error` для: 429, 5xx, 401/403,
  переповнення контексту, обриву, перевищення виводу.
- **Дія:** прочитати типи `@opencode-ai/sdk` (`dist/gen/types.gen.d.ts`, `dist/v2/gen/types.gen.d.ts`):
  імена помилок і поля (`statusCode`, `isRetryable`, `responseBody`…). За можливості — stub-провайдер, що
  повертає ці статуси, у тимчасовому профілі.
- **Результат:** таблиця «помилка → клас» (`technical`, `unavailable`, `auth`, `context_overflow`,
  `aborted`) у [02-plugin.md](02-plugin.md) §4 і функція-класифікатор (крок P1-5).
- **Приймання:** таблиця покриває обидві версії; невідоме → `technical`.

- **Стан:** зроблено 2026-11-18: класифікатор `errors.js` (`classifyChildError`), таблиця в 02 §4.

### P1-2 — Band у контрактах (AUD-02, NEW-03)
- **Файли:** `contracts.js`, `gateway-lanes.js`, `tests/test-contracts.js`, `tests/test-gateway-lanes.js`.
- **Зміна:** `ALLOWED.bands = ["free","included","priced"]`; функція `laneBand(card)` за правилами
  [02 §3](02-plugin.md): `card.band`, якщо є; інакше `priceClass` `free` → `free`, `premium` → `priced`;
  `mixed`/`unknown`/відсутнє → `null` (непридатна). `validateSnapshot` приймає нові необов'язкові поля
  (`band`, `variantOf`, `headContextTokens`, `limitsComplete`, `families`, `basis`, `checkedAt`) і
  `publicModels`.
- **Тест:** старий snapshot (лише `priceClass`) → ті самі рішення, що й зараз для `free`; `premium` →
  `priced`; `mixed` → `null`; новий snapshot з `band: included` → `included`.

- **Стан:** зроблено 2026-11-18: `laneBand`/`laneMatchesBand`; `band` дорожчий за `priceClass` не дешевшає.

### P1-3 — Нормалізація маршрутів і нові ключі конфігурації
- **Файли:** новий `routes.js` (чиста функція `normalizeRoutes`), `contracts.js` (валідація `roleBands`,
  `providerBands`, `roleRoutes`, `escalation`, `limits.maxPaidDispatchesPerDay`), `settings.js` (merge),
  `model-routes.js`, `runner.js` (читає лише нормалізоване), тести `tests/test-routes.js` (новий),
  `tests/test-settings.js`.
- **Зміна:** за [02 §2](02-plugin.md). Пріоритет джерел маршрутів і переклад `recommended_lane` на варіант.
  Дефолти: `roleBands` — усі три band для кожної ролі; `escalation = {mode:"ask", independence:"heads",
  strictRiskAtLeast:4}`; `maxPaidDispatchesPerDay = 8`.
- **Не робити:** не переписувати збережений профіль користувача автоматично.
- **Тест:** старий профіль (`roleLanes` + `roleModels.premium`) → ті самі маршрути, `premium` → band
  `priced` (або з `providerBands`); `roleRoutes` має пріоритет; `code` → `code-free`, коли така картка є;
  база з `band: mixed` не потрапляє у free.

- **Стан:** зроблено 2026-11-18: `routes.js` (`normalizeRoutes`, `stageCandidates`); рекомендована lane
  додається лише коли для ролі нічого не налаштовано (як раніше).

### P1-4 — Сховище run v2 (AUD-22, NEW-09)
- **Файли:** `run-store.js`, `tests/test-run-store.js`, `tests/test-durable-runner.js`.
- **Зміна:** за [02 §6](02-plugin.md): `VERSION = 2`, читання v1 з міграцією в пам'яті, точні імена секретів
  у `safeValue`, нові поля в `RUN_FIELDS`.
- **Тест:** v1-запис читається й працює resume; `contextTokens` зберігається; `token`, `apiKey`,
  `authorization` — ні; запис v3 → зрозуміла помилка лише для цього запису, не блок усього workspace (або,
  якщо блок лишається, — явне повідомлення з шляхом файлу).

- **Стан:** зроблено 2026-11-18: v2 з читанням v1; поганий запис пропускається (`skippedRecords`), не блокує workspace.

### P1-5 — Каскад band і одна таблиця пріоритету (AUD-01, NEW-06, NEW-07, NEW-11, AUD-27)
- **Файли:** `runner.js` (`_admitAll`, `_selectLane` → вибір із нормалізованих маршрутів, `_runStageInner`,
  `_escalate`), новий класифікатор помилок (з P1-1), `tests/test-run-manager.js`, `tests/test-gates.js`.
- **Зміна:** псевдокод [02 §4](02-plugin.md). Рівень L1/L2 — [00 §4](00-architecture.md).
- **Не робити:** не відкривати платний band через `unavailable`/`NO_ROUTE`; не повторювати технічну помилку
  writer.
- **Тести (кожен — окремий сценарій у `test-run-manager.js`):**
  1. `balanced` + `premium_preferred` + mode `ask` → `awaiting_escalation`, **нуль** платних dispatch до згоди.
  2. Два провали якості у free → запит на `included`; при `auto` — dispatch у `included`.
  3. 429 у free → `blocked`/очікування, жодного переходу в платний band.
  4. Невалідний StageResult двічі → рахується як два провали якості.
  5. Critical finding рев'юера → ревізія implementer, потім повторне рев'ю нового diff.
  6. `free_only` → жодного платного band за будь-яких провалів.
  7. Технічна помилка → alternate lane того ж band, не дорожчого.

- **Стан:** зроблено 2026-11-18 разом із P1-6/P1-7 (`_requestBand`, `_runInBand`, `_reservePaidDispatch`).
  Свідомі зміни поведінки: `premium_required` при `free_first` стартує платно лише через згоду; рев'юер без
  implementer для ревізії → `failed` замість checkpoint; без платних маршрутів у режимі `ask` два провали
  якості → `blocked`.

### P1-6 — Стан `awaiting_escalation` і згода (NEW-04, NEW-05, NEW-13)
- **Файли:** `runner.js` (deadline з `pausedMs`, `_releaseWriter`, `recover`, `resume`, `parseEnvelope`),
  `contracts.js` (новий стан), `index.js` і `v2.js` (оновлення карток при approve), `gui.tsx` + `settings-rpc.js`
  (кнопки), `default-config.js` (опис команди `/fl-resume`), тести `tests/test-run-manager.js`,
  `tests/test-durable-runner.js`, `tests/test-v2-server.js`.
- **Зміна:** таблиця [02 §5](02-plugin.md). Формат envelope `/fl-resume`: `run=<runId> approve <nonce>` або
  `run=<runId> deny <nonce>`; старий формат зі StageResult лишається для `manual`.
- **Тести:** пауза 30 хв не скасовує run; approve з аргументу tool (без envelope) → відмова; чужий/повторний
  nonce → відмова; deny → етап `blocked`, незалежні free-етапи продовжуються; restart під час очікування →
  `recover` повертає той самий стан без dispatch; при approve snapshot перечитується.

- **Стан:** зроблено 2026-11-18: nonce одноразовий, згода лише з envelope або GUI RPC; пауза годинника;
  кнопки в GUI — збірку перевірити через `link-opencode.ps1`.
  Рев’ю-виправлення: згода читається лише з несинтетичного тексту повідомлення, що починається з маркера (L3); approve/deny після зміни файлів не зависає (M5); схвалення не переживає зміну roleBands/escalation/режиму (L2).
  Рев’ю-виправлення (M1): Cancel живого запуску з неперевіреним `session.create` іде через `_cancel`, а не через `recover` («already executing»); тест у `tests/test-p6.js`.

### P1-7 — Добовий ліміт платних запусків (AUD-23)
- **Файли:** `runner.js` (`_reservePaidDispatch`), `run-store.js` (лічильник поза run, атомарний запис),
  тест у `tests/test-run-manager.js`.
- **Зміна:** спільний лічильник платних dispatch за добу (UTC) для workspace/користувача,
  `limits.maxPaidDispatchesPerDay`; перевищення → `blocked` з причиною.
- **Тест:** два паралельні runs разом не перевищують ліміт.

- **Стан:** зроблено 2026-11-18: лічильник `paid-dispatches.json` у сховищі запусків, за UTC-добою, з блокуванням.
  Рев’ю-виправлення: лічильник і замок тепер у спільному базовому каталозі (один ліміт на всі проекти, M3); застарілий замок відбирається rename+nonce (L1); смуга lane перевіряється за поточними картками перед кожним child (M1).
  Рев’ю-виправлення (M3): при заданій USD-стелі лічильник тримає `pending` (резерв без розрахунку, під тим самим локом) — поки платна сесія не розрахована, інша не стартує; тест у `tests/test-p6.js`.

### P1-8 — Хвіст логу в handoff (AUD-10)
- **Файли:** `runner.js` (побудова handoff), тест у `tests/test-gates.js`.
- **Зміна:** для tester: команда, exit code, останні ≤ 4096 байт виводу нативного shell tool, посилання на
  повний вивід. Ліміт `HANDOFF_MAX_CHARS` не перевищувати.

- **Стан:** зроблено 2026-11-18: окремий бюджет логів `HANDOFF_LOG_MAX_CHARS` = 12000 (4 KiB не вміщаються в 2400).

### P1-9 — Правила band для агентів (AUD-13)
- **Файли:** `default-config.js` (prompt `fl-coordinator`), `runner.js` (текст handoff дочірньої сесії).
- **Зміна:** 3–5 речень vendor-neutral: не просити й не перемикатися на платні/інші моделі; повідомляти про
  брак можливостей фактом і зупинятися; не відповідати на запити дозволів за користувача. Для рецензента:
  рев'ю тією ж моделлю в новому контексті прийнятне. **Не додавати поле `prompt` агентам `fl-planner`,
  `fl-implementer`, `fl-reviewer`:** у них немає власного prompt, і новий замінив би системний prompt
  OpenCode. Для них правила йдуть у текст handoff (разом із P1-8). Корінний `AGENTS.md` не чіпати.
- **Стан:** зроблено 2026-11-18: prompt координатора + блок правил у кожному prompt етапу.

---

## Трек P2 — картки lanes

Core-кроки цього треку — **після F1 studio**, з I8-нотаткою (Sync).

### P2-1 — Картки в planner → guard.json `lane_cards` (NEW-10) — Sync
- **Файли:** `litellm/task_capabilities.py` (обчислювач), `litellm/modelplan/lane_rules.py` (нова
  `publish_cards(cfg, …)` за зразком `publish_roles`/`publish_order`, рядки 280-287: той самий `_publish`
  — один заблокований read-modify-write і атомарна заміна; викликати там само, де викликаються
  `publish_roles`/`publish_order`),
  `litellm/task_assessment_http.py` (GET віддає `lane_cards`, якщо є, інакше будує як зараз),
  `docs/contract.md` §1c і розділ guard.json, тести `tests/task-capabilities.py`, новий
  `tests/lane-cards-published.py` (за зразком `tests/lane-floors-published.py`).
- **Зміна:** картки обчислюються під час запису плану; поля — P2-2…P2-6.
- **Тест:** guard.json містить `lane_cards` для кожної lane конфігу; документ GET з реалістичними даними
  < 128 KiB; без `lane_cards` двері відповідають як раніше.
- **Стан:** зроблено 2026-11-18: `task_capabilities.cards_document`/`published_cards`/`read_snapshot`, `lane_rules.publish_cards` (виклик у `modelplan/write.py` після `publish_order`), `lane_cards` у `PLANNER_KEYS` model-guard; двері віддають свіжий `lane_cards` (до `TASK_CAPABILITIES_CARDS_MAX_AGE_SEC`, 86400), інакше будують. Тести: `tests/lane-cards-published.py`, `tests/task-capabilities.py`.

### P2-2 — `band` (AUD-02, NEW-03)
- **Файли:** `litellm/task_capabilities.py`, `tests/task-capabilities.py`.
- **Зміна:** правила [01 §3.3](01-free-llm.md). `priceClass` не змінювати.
- **Тест:** {free} → free; {included} → included; {included, priced} → priced; {free, priced} → mixed;
  будь-який unknown → unknown; неповний граф → unknown.
- **Стан:** зроблено 2026-11-18: `_band` у `task_capabilities.py`; `priceClass` без змін.

### P2-3 — `families` (AUD-07)
- **Файли:** `litellm/task_capabilities.py`, `tests/task-capabilities.py`.
- **Зміна:** сім'ї моделей графа в порядку ланцюга (порядок із `written_order`/`router_settings.fallbacks`),
  без повторів, головна перша; функція сім'ї — наявна (`lane_served.family`, `lib/identity.py`).
- **Тест:** порядок head-first; два провайдери однієї моделі → одна сім'я.
- **Стан:** зроблено 2026-11-18: порядок — обхід ланцюга вглиб за порядком `router_settings` (група lane, потім її fallbacks); сім'я — `identity.family` з рядка каталогу, інакше `lane_served.family`.

### P2-4 — `headContextTokens`, `limitsComplete` (AUD-26)
- **Тест:** мала модель у хвості: `contextTokens` = мінімум, `headContextTokens` = контекст головної;
  невідомий ліміт → `contextTokens: 0`, `limitsComplete: false`.
- **Стан:** зроблено 2026-11-18.

### P2-5 — `basis` і `checkedAt` (AUD-30)
- **Файли:** `litellm/task_capabilities.py` (`facts_for` повертає значення + джерело),
  `litellm/capability_carry.py` (лише читати), `tests/task-capabilities.py`.
- **Зміна:** джерела й порядок слабкості — [01 §3.3](01-free-llm.md). Для lane — найслабше по графу.
- **Тест:** по одному сценарію на кожне значення `basis`; змішаний граф → найслабше.
- **Стан:** зроблено 2026-11-18: `load_facts()` у `task_capabilities.py` повертає значення й `sources`; `checkedAt` — mtime `model-catalog.json`/`bench-big.json` (міток часу в рядках немає).

### P2-6 — `publicModels` (AUD-28)
- **Зміна:** список public names (`identity.is_public_name`) з `band`, `contextTokens`, `toolCall`, `basis`;
  окремо від `lanes`.
- **Тест:** public name не потрапляє в `lanes`; платний deployment не потрапляє в `publicModels`.
- **Стан:** зроблено 2026-11-18, з відхиленням: `publicModels` містить усі public names із `band` (платний має `band: priced`), а не лише безкоштовні — відбір за band робить клієнт; public name не потрапляє в `lanes`.

### P2-7 — Plugin: пошук lane за можливостями (AUD-21, AUD-33)
- **Файли:** `routes.js` (з P1-3), `runner.js`, `tests/test-routes.js`.
- **Зміна:** якщо названі кандидати не задовольняють `required_capabilities` або потрібний контекст —
  шукати серед карток lanes того ж band, доступних ключу, з `toolCall` (для tool-ролей) і потрібними
  capabilities; сортувати за `contextTokens` спадно (детерміновано). Engine не змінюється.
- **Тест:** етап із `required_capabilities: ["vision"]` знаходить `vision-free`, не прописану в config.

- **Стан:** зроблено 2026-11-18: `searchLanes` у `routes.js` + пошук у `_selectLane` (`source: "capability_search"`).

### P2-8 — Незалежність рев'ю (AUD-31)
- **Файли:** `runner.js`, `tests/test-run-manager.js`.
- **Зміна:** [02 §8](02-plugin.md).
- **Тест:** `heads`, одна головна сім'я, альтернативи немає → рев'ю йде, `unverified` містить
  `same_model_fresh_context`; є альтернатива → обрано її; `strict` + risk 4 → альтернатива або згода.

- **Стан:** зроблено 2026-11-18: `_checkIndependence` / `_independencePlan` у `runner.js`, `stage.routeFamilies`, секція «Review independence» у звіті.
  Рев’ю-виправлення (M4): перевибір лейна при зміні band (`_confirmLaneBand`) зберігає `accept` незалежності, `minContext` і `skip` (`laneChoice.selectOpts`) та перераховує `stage.independence`; тест у `tests/test-p6.js`.

### P2-9 — Реєстрація lanes в OpenCode (AUD-04, NEW-15)
- **Файли:** `index.js` (hook `config`), `v2.js` (editor), `gateway-lanes.js` (`gatewayModels`),
  `tests/test-gateway-lanes.js`, `tests/test-v2-server.js`.
- **Зміна:** [02 §7](02-plugin.md).
- **Тест:** lane, оголошена користувачем без `limit`, отримує `limit` з картки; lane з явним `limit` —
  без змін; public names не реєструються; `vision` → `modalities.input` з `image`.

- **Стан:** зроблено 2026-11-18: `laneModelEntry` у `gateway-lanes.js`, однаково для V1 і V2.

### P2-10 — Text-only етапи (AUD-32)
- **Файли:** `runner.js` (`CAP_FLOOR` за роллю), тест.
- **Зміна:** для `reporter` і етапів без tools `toolCall` не вимагається.
- **Тест:** reporter може отримати `fast-free`; implementer — ні.

- **Стан:** зроблено 2026-11-18: `capFloorFor(stage)` у `runner.js` (`reporter` без `toolCall`).

### P2-11 — Доступ до карток generation-ключем (AUD-29) — Sync
- **Файли:** `litellm/task_assessment_http.py`, `tests/task-assessment-http.py`, `tests/task-capabilities.py`,
  `docs/contract.md` §1c, `capabilities.js` (plugin надсилає generation-ключ лише коли origin дверей =
  origin провайдера або loopback).
- **Зміна:** [01 §3.3 «Доступ»](01-free-llm.md). Узгодити з
  задачею `free-llm-core-2026-11-16-assessment-rejects-invalid-bearers-before-analysis`.
- **Не робити:** generation-ключ не відкриває POST Assessment; ключ не логується.
- **Тест:** валідний ключ → лише доступні lanes, без `lead`/`last-chance`; невалідний → 401 і негативний
  кеш (повторний запит не йде в LiteLLM); assessment-токен працює як раніше.
- **Стан:** зроблено 2026-11-18: `task_assessment_http.py` (`Door.generation_access`, `filter_cards`; gated = `lane_roles` `client == "no"` або `paid_by_design`), тест `tests/task-capabilities-generation-key.py`; `capabilities.js` (`generationAccess`, лише same-origin/loopback). Проводку `generationAccess` у `index.js`/`v2.js` ще не підключено.
  Рев’ю-виправлення (L4): generation-ключ іде лише на origin провайдера або, якщо обидва loopback; віддалений провайдер + loopback-assessment ключа не отримує (`capabilities.js`, `tests/test-capabilities.js`).

### P2-12 — GUI карток
- **Файли:** `gui.tsx`, `gui-models.js`, `settings-rpc.js`.
- **Зміна:** у списку lanes — band, гарантований/головний контекст, вивід, vision, сім'ї, basis; причина
  непридатності (mixed, unknown, нижче порогу, немає доступу ключа).
- **Стан:** зроблено 2026-11-18: `gui-cards.js` (`laneCardView`, `slimLaneCard`, без node-імпортів), RPC `get`
  віддає стислі картки в `effective.gatewayLanes` (без повного `basis`), список lanes у `gui.tsx` показує
  band, контекст/головний, вивід, значки tools/reasoning/vision, basis, сім'ї, причини; тест `test-gui-cards.js`.

---

## Трек P3 — варіанти lanes і ключі

### P3-1 — workstation-key із `lane_roles` (AUD-03, AUD-18) — Sync
- **Файли:** `litellm/lane_roles.py` (новий прапорець ролі `external` у `BASE`/`ROLES` для `code, review,
  reasoning, plan, strong, fast, bulk`; функція `external_lanes(pol)`), `litellm/workstation-key`,
  новий тест `tests/workstation-key-lanes-from-roles.py`.
- **Зміна:** список ключа = aliases (`lane`, `agent`) + `<lane>-free` для кожної external lane, що існує в
  конфігу + базові external lanes (перехідний період) + public names.
- **Тест:** `plan`, `review`, `bulk` лишаються в списку; нова external lane потрапляє автоматично;
  `lead`/`last-chance`/`plan-paid` — ні.
- **Стан:** зроблено 2026-11-18: прапорець `external` у `BASE`/`ROLES`, `external_lanes(pol)`; `workstation-key` читає
  `lane_names()` із ролей (`MODELS` лишився резервом, коли політику не прочитати).
  Рев’ю-виправлення (L3): `external_lanes` ніколи не віддає лейни пулів `presiding`, `last_resort`, `paid_rung`, `paid_by_design`, що б не казав `roles:` політики; тест у `tests/workstation-key-lanes-from-roles.py`.

### P3-2 — `-free` варіанти (запит власника) — Sync
- **Файли:** `litellm/lane_roles.py` (похідні рядки варіантів у `table()`, прапорець `strict_free`),
  `litellm/modelplan/eligibility.py` (`lane_pool`: при `strict_free` лишати лише рядки з
  `price_class == "free"`), джерело tier-специфікацій (`modelplan/candidates.py`, `modelplan/limits.py` —
  варіант копіює tier бази), `docs/tiers.md`, `docs/policy.md`, новий тест
  `tests/free-variant-lanes-hold-only-free-rows.py`.
- **Зміна:** [01 §3.1](01-free-llm.md). Варіант не перезаписує явний рядок `ROLES` (`plan-paid`).
  Opt-out через policy (наприклад `roles: {code-free: {disabled: true}}` або окремий ключ — обрати один і
  задокументувати).
- **Не робити:** не змінювати літеральні `POOLS`; не міняти базові lanes.
- **Тест:** рядок не-платного акаунта з `unknown`/`priced` не потрапляє у `code-free`; policy, що дає
  базі `paid: any`, не впливає на варіант; `apart_from` перекладено; `POOLS` незмінні; `plan-paid` не
  перезаписано; `model-guard` не пробує варіанти.
- **Стан:** зроблено 2026-11-18: похідні рядки в `table()` (`_variants`), `strict_free` у `lane_pool`; tier бази копіює
  `lane_roles.variant_tiers`, який викликають `stores.load_policy` і `preview` (після `default_lanes`) — єдине місце, де tiers
  стають lanes; opt-out `roles: {<lane>-free: {disabled: true}}`. Без змін `candidates.py`/`limits.py`: вони читають `pol["tiers"]`.

### P3-3 — `-paid` варіанти (opt-in)
- **Файли:** `litellm/lane_roles.py` (`paid: "only"` у `_valid`), `litellm/modelplan/eligibility.py`
  (лише не-free рядки), тест `tests/paid-variant-lanes-hold-no-free-rows.py`.
- **Тест:** жодного free рядка; без opt-in варіант не створюється; legacy-ключі policy не створюють його.
- **Стан:** зроблено 2026-11-18: policy-ключ `paid_variants: [<lane>, ...]`; `paid: only` у `PAID`/`_valid` і в `lane_pool`
  (лише не-free рядки); `paid_by_design`, `rooms: False`, `client: no`; `plan-paid`/`lead`/`last-chance` не чіпає.

### P3-4 — Платний клієнтський ключ і gate (AUD-23)
- **Увага (P2-11):** двері ховають від generation-ключа lanes з пулу `paid_by_design`, а `-paid` варіанти саме
  там; платний ключ мусить бачити свої `-paid` картки — розширити правило в `task_assessment_http._default_gated_lanes`
  для ключа з цим alias.
- **Файли:** `litellm/workstation-key` (режим `--paid` або окремий інструмент), новий gate за зразком
  `litellm/lead_gate.py` для `-paid` lanes, `install/manifest.tsv` (новий файл; unit/timer — `enable=no`),
  `docs/contract.md`, `SETUP-PC.md`, тест `tests/paid-lanes-refuse-other-keys.py`.
- **Зміна:** ключ з alias (наприклад `client-paid`), обов'язковим бюджетом LiteLLM, доступом лише до
  `-paid` варіантів; gate fail-closed (403 з реченням), журнал відмов як у `last_chance_gate.py`.
- **Тест:** інший ключ, включно з master, отримує 403 на `-paid`; ключ без бюджету не створюється.
- **Стан:** зроблено. `workstation-key --paid --budget N [--budget-duration]` (alias з `PAID_CLIENT_ALIAS`, за замовчуванням
  `client-paid`; бюджет обов'язковий — без нього ключ не створюється; models = `-paid` варіанти + free). Новий
  `litellm/paid_variant_gate.py` (fail-closed 403 з реченням, журнал відмов `PAID_VARIANT_LOG`) підключається першим у
  `callbacks` через `modelplan/write.py` (`callback_rows`), коли політика має `paid_variants`; перелік `-paid` lanes —
  `lane_roles.paid_variant_names` з таблиці ролей. Gate обмежує лише `-paid` варіанти (не `plan-paid`). Двері
  (`filter_cards`): `-paid` картка видна ключу, чий `/v1/models` її містить. Тест — `tests/paid-lanes-refuse-other-keys.py`.

### P3-5 — Plugin: база → варіант
- **Файли:** `routes.js`, `gateway-lanes.js`, тести.
- **Зміна:** free band використовує `<lane>-free`, якщо картка є; база — лише якщо її `band == "free"`;
  платні band — `-paid` lanes, якщо налаштовано платний ключ, і/або прямі моделі.
- **Тест:** при базі `mixed` free-етап іде на `code-free`; без карток варіантів — поведінка як до P3.
- **Стан:** зроблено у `routes.js` (`stageCandidates`): у free band кожна базова lane (roleLanes, alternates,
  recommended) замінюється на `<lane>-free`, якщо картка є і band бази не `free`; уже free-база лишається, варіант
  іде слідом; платні band не чіпаються; `source` отримує суфікс `+free_variant`. Тести — `tests/test-routes.js`.

---

## Трек P4 — vision

### P4-1 — SPIKE: зображення до дочірньої сесії (NEW-08)
- **Мета:** з'ясувати, як передати image parts з повідомлення `/fl-run` у prompt дитини (V1 і V2 SDK:
  тип part `file`/`image`, mime, розмір) і як повідомити двері (`context.has_images`).
- **Результат:** короткий опис у [02-plugin.md](02-plugin.md) §9 і перелік змін у `runner.js:570-574, 1075, 244`.
- **Стан:** зроблено 2026-11-18: `collectImages` (runner.js) бере з не-synthetic повідомлення `/fl-run` лише `file`-parts з `image/*` (до 8, сумарно data URL до 10 МБ; решта пропускається з діагностикою); байти лишаються в пам'яті (`run._images`), у записі run - лише `imageCount` (`run-store.js` RUN_FIELDS). Assessment отримує `context.has_images: true` (`sanitizeContext`). Лише стадії з `vision` у `required_capabilities` отримують file-parts у `parts` prompt (V1 `session.prompt`; V2-адаптер: `files: [{uri,mime,name}]`, і читає `files` user-повідомлення); після рестарту така стадія повертає "images not available after restart". Тести: `tests/test-run-manager.js` (блок P4-1). Ревізійний prompt писача образів не отримує.


### P4-2 — `vision` у картках
- **Файли:** `litellm/task_capabilities.py`, `tests/task-capabilities.py`.
- **Зміна:** `vision` у `capabilities`, якщо кожна модель графа заявляє `image` в `input_modalities`;
  `basis.vision`.
- **Тест:** одна модель без `image` → lane без `vision`.

### P4-3 — Lane `vision` (opt-in) (NEW-02) — Sync
- **Передумова (рев'ю studio, 04 рядок 14):** studio `routable` поважає `rooms: False` — інакше scout може відправити кімнату на `vision`.
- **Файли:** `litellm/lane_roles.py` (рядок `vision`, `AFTER_LEGACY`, нове поле жорсткого фільтра
  модальності в `BASE`), `litellm/modelplan/eligibility.py` (фільтр: модальність невідома → відмова),
  `policy/providers.example.yaml` (закоментований приклад `tiers: vision`), `docs/tiers.md`, тест
  `tests/vision-lane-admits-only-image-models.py`.
- **Конфлікт імені (S1-02):** на деяких хостах уже є група `vision`, яку оператор написав вручну. Крок
  мусить: (а) у planner — відмовлятися писати lane, якщо в конфігу вже є група з таким іменем, яку не писав
  planner, з реченням-поясненням (перевірити, чи `model-plan` уже має таке правило); (б) у `docs/tiers.md` —
  інструкцію оператору: прибрати/перейменувати власну групу перед `tiers: vision`; (в) оновити
  `litellm/llm-verify:37`, якщо список має відповідати lanes.
- **Тест:** модель без `image` або з невідомими модальностями не потрапляє; legacy-policy з
  `paid_fallback_only` без `paid_tiers` дає lane `paid` за таблицею, не `any`; без `tiers: vision` lane-група
  не створюється; літеральні `POOLS` незмінні.
- **Стан:** зроблено 2026-11-18: `ROLES["vision"]` (loop, tools, `paid: tail`, `rooms: False`, `client: no`, `external`, `prefer_vision`, нове поле `needs_image`; у `AFTER_LEGACY`; `vision-free` виводиться само); `eligibility.lane_pool`/`denied` — лише рядки з `image` у `input_modalities`, невідомі модальності відхиляються; `preview.foreign_group` — planner не пише lane `vision`, якщо в конфігу є група з цим іменем без штампа planner (`model_info.client`), група лишається недоторканою (попередження в запуску й notify); міграція в `docs/tiers.md`; закоментований приклад у `providers.example.yaml`; тест `vision-lane-admits-only-image-models.py`. `llm-verify:37` без змін (питає ім'я `vision`; з lane чи з групою оператора — відповідь коректна). `tests/interactive-lane.py`: перевірку «жоден інший ship-role не має rooms/prefer_vision» виключено `vision`.

### P4-4 — Engine/двері: `has_images` → `vision`
- **Залежить від:** P4-1, P2-7.
- **Файли:** `litellm/task_analysis.py` (context-ключ, `required_capabilities`), `litellm/task_assessment_http.py`
  (дозволити ключ), `docs/contract.md` §1b, `tests/task-analysis-engine.py`, `tests/task-assessment-http.py`.
- **Тест:** `has_images: true` → етапи implementer/planner мають `vision` у `required_capabilities`; без
  ключа — документ без змін; `schema_version` лишається `1.1` (additive).
- **Стан:** зроблено 2026-11-18: `context.has_images` (bool) у `task_analysis.py` (етапи implementer/planner/architect + сигнал `images_attached`), двері пропускають лише bool (не-bool → 400), `contract.md` §1b; тести `task-analysis-engine.py` (27), `task-assessment-http.py`.

## Трек E — точність аналізатора задач

Підстава — [06-assessment-eval-2026-11-18.md](06-assessment-eval-2026-11-18.md). Усі кроки — у
`litellm/task_analysis.py` і `tests/task-analysis-engine.py`; `schema_version`/`policy_version` не змінюються
(змінюються значення, не форма). **Sync:** studio читає complexity/risk як докази scout — I8-нотатка в
commit і рядок у [04-studio-sync.md](04-studio-sync.md).

### E-0 — Офлайн-бенчмарк брифів
- **Файли:** новий `tests/task-analysis-benchmark.py`.
- **Зміна:** 20–30 **синтетичних** брифів (EN і UK пари; без приватних задач) з очікуваними діапазонами:
  малий фікс → direct, 1 етап; задача на 6+ файлів → scope ≥ 3; дослідження → без implementer;
  auth/permissions → risk ≥ 4; «author»/«design review» у безпечному контексті → risk < 4; UK-переклад →
  та сама стратегія. Спершу тест фіксує поточні помилки як очікувані провали (позначені), кожен крок E-1…E-6
  перемикає свої випадки на «має проходити».
- **Приймання:** бенчмарк запускається офлайн, без моделі, < 5 с.
- **Стан:** зроблено 2026-11-18: синтетичний бенчмарк `tests/task-analysis-benchmark.py` із діапазонами очікувань, позначені випадки кроків і UK-пари.

### E-1 — Scope з тексту брифу (AE-01)
- **Зміна:** рахувати унікальні шляхи файлів у тексті (токени виду `dir/name.ext`) і пункти `files:` з
  front matter, якщо їх немає в `context.affected_files`; виводити scope за тими самими порогами, що й для
  `affected_files` (`task_analysis.py:455`). Явний `context.affected_files` має пріоритет.
- **Тест:** бриф із 7 шляхами → scope ≥ 3; бриф без шляхів → як раніше.
- **Стан:** зроблено 2026-11-18: scope береться з шляхів у тексті брифу й `files:` front matter; явний `context.affected_files` має пріоритет.

### E-2 — Роль єдиного етапу за типом задачі (AE-02)
- **Зміна:** у гілці `strategy == "direct" or decomposition == "none"` (`task_analysis.py:988`) обирати роль
  і lane за `task_type`: дослідження → `researcher`, планування → `planner`, рев'ю → `reviewer`, інакше
  `implementer`.
- **Тест:** read-only дослідження → один етап без implementer; малий фікс → implementer як раніше.
- **Стан:** зроблено 2026-11-18: єдиний етап отримує роль за типом задачі (дослідження, планування, рев'ю), інакше implementer.

### E-3 — Межі слів у словниках (AE-03)
- **Зміна:** `_present` (`task_analysis.py:359-360`) — збіг по межах слова (regex з `(?<![a-z])…(?![a-z])`,
  фрази — як є); додати `permission`, `privilege`, `sandbox` у ризикові слова. Перевірити кожен словник:
  експеримент показав 5 змін на 36 задачах (3 виправлення, 1 регрес) — регрес закрити окремим словом.
- **Тест:** «plugin author» → не auth; «permissions of the API key» → risk ≥ 4; «design» в 1-год фіксі → не planning.
- **Стан:** зроблено 2026-11-18: словники збігаються по межах слів із простими закінченнями; додано `permission`, `privilege`, `sandbox`, виправлено `design` у малому фіксі.

### E-4 — Ознака неанглійського тексту (AE-04)
- **Зміна:** `non_english_text` (`task_analysis.py:497`) — лише коли частка нелатинських **літер** серед
  усіх літер > 10%; типографські символи (`—`, `×`, `→`) не рахуються.
- **Тест:** англійський бриф із `—` і `→` → без ознаки; український → з ознакою.
- **Стан:** зроблено 2026-11-18: `non_english_text` лише коли нелатинських літер понад 10%; символи та пунктуація не рахуються.

### E-5 — Неангломовні задачі йдуть у модель у режимі `auto` (AE-05)
- **Зміна:** у `auto` викликати модель, якщо `confidence < 0.55` **або** є `non_english_text`
  (`task_analysis.py:858`). Евристичний режим не змінюється (нуль викликів моделі).
- **Тест:** UK-бриф з confidence 0.55 у `auto` → модель викликається (stub); `heuristic` → ні.
- **Стан:** зроблено 2026-11-18: у `auto` модель викликається й при `non_english_text`; евристичний режим без змін.

### E-6 — Розмір у complexity (AE-06)
- **Зміна:** додати до complexity внесок розміру: кількість файлів (з E-1), кількість acceptance-пунктів,
  явні оцінки обсягу в брифі; обмежити внесок +1…+2, щоб тип задачі лишався головним.
- **Тест:** бенчмарк E-0: задача на 7 файлів і 6 acceptance-пунктів → complexity ≥ 4 і не `direct`;
  малий фікс → без змін.
- **Стан:** зроблено 2026-11-18: розмір (файли, acceptance-пункти, слова обсягу) додає до complexity не більше +2; механічні масові зміни без внеску файлів.

### E-7 … E-12 — регреси, знайдені на новій пачці (06 §8)
- **E-7 (першим):** детермінований тип задачі — рівні лічильники розв'язує фіксований пріоритет типів, не
  порядок `set` (`task_analysis.py:586`). Тест: той самий бриф під кількома `PYTHONHASHSEED` дає той самий
  документ; бенчмарк запускати під ≥ 3 seed.
- **E-8:** безпекові слова за основами (`o?auth\w*`, `crypt\w*`, `tls\d*`, `mtls`) і відсутні слова
  (`login`, `api key`, `2fa`, `otp`, `sso`, `saml`, `bcrypt`, `rbac`, `cors`, `sanitize`); `hotfix` — налагодження.
- **E-9:** роль за типом лише коли в брифі немає дієслова реалізації (implement/build/fix/add/migrate/replace…),
  інакше implementer.
- **E-10:** не рахувати шляхи з fenced-блоків і traceback, абсолютні системні (`/usr`, `/var`, `/etc`, `/opt`,
  `site-packages`), заглушки з `...`, назви фреймворків `X.js`, файл із `check:`; дедуплікація за basename.
- **E-11:** бали розміру лише за фразами змін (`major refactor`, `large change`…), поріг пунктів acceptance
  перевірити на обох вибірках; прибрати «all the» з масових змін.
- **E-12:** `token` поруч із LLM/model/design/usage — не безпека; `migration` у дослідженні — не ризик даних.
- **Перевірка:** обидві вибірки (перша і holdout) під кількома seed; метрики з 06 не гірші за поточні.
- **Стан E-7:** зроблено 2026-11-18: `TYPE_PRIORITY` розв'язує рівні лічильники типів; бенчмарк перезапускає себе під `PYTHONHASHSEED` 0–3 і падає за будь-якої різниці JSON.
- **Стан E-8:** зроблено 2026-11-18: `SECURITY_STEMS` (`o?auth`, `authn/authz`, `reauth*`, `crypt*` без cryptocurrency, `tls*`, `mtls`) і слова `login`, `api key`, `2fa`, `otp`, `sso`, `saml`, `bcrypt`, `rbac`, `cors`, `sanitize`; `hotfix` — налагодження.
- **Стан E-9:** зроблено 2026-11-18: сигнал `implementation_verb` (без маркерів «findings only», «no code changes») лишає одному етапу роль implementer незалежно від типу.
- **Стан E-10:** зроблено 2026-11-18: `named_files` пропускає fenced-блоки, traceback і лог-рядки, системні шляхи, `...`, `X.js`, `example.*`, файл із `check:` і зводить шлях до хвоста іншого шляху.
- **Стан E-11:** зроблено 2026-11-18: `SIZE_WORDS` — лише фрази змін; поріг acceptance 5 → 6 пунктів (на обох вибірках 5 коротких пунктів — часто 2-годинна задача); «all the» прибрано з `MULTI_FILE_WORDS`.
- **Стан E-12:** зроблено 2026-11-18: `token` не є безпекою поруч (±40 символів) із llm/model/prompt/context/usage/design; `migration`/`migrate` у дослідженні чи spike без дієслова реалізації не дає ризику даних.

### E-13 … E-17 — третя пачка (06 §10); останній словниковий раунд
- **E-13:** `token`, `login`, `sandbox` — безпекові лише разом з auth/секрет-контекстом у тому ж реченні
  (`password`, `credential`, `secret`, `auth*`, `session`, `permission`, `leak`, `expos*`…); без нього — ні.
- **E-14:** прибрати `spec` з PLAN_WORDS; імена файлів `*.spec.*`/`*.test.*` не дають жодного типу.
- **E-15:** дієслово реалізації діє на всі стратегії: якщо бриф просить змінити код, у плані має бути
  implementer; `architect` — цілим словом.
- **E-16:** типові слова для `mixed` рахувати лише в заголовку й першому абзаці, не в acceptance і не в
  «Out of scope».
- **E-17:** не рахувати власний файл задачі (у каталозі задач `TASKS/`), `readme.md`/`claude.md`/`agents.md`,
  бібліотеки `*.js` з відомими іменами; той самий basename під різними префіксами — один файл.
- **Перевірка:** усі три вибірки + **свіжа четверта** пачка (жодна з трьох), під ≥ 2 seed. Якщо метрика на
  четвертій не краща за поточну — відкотити словникову частину кроку. Після E-17 словники не розширювати;
  наступне покращення — розмір від викликача (E-18).
- **Стан E-13:** зроблено 2026-11-18: `token`, `login`, `sandbox` лише з auth/секрет-словом у тому ж реченні (`AUTH_CONTEXT_RE`; `token` поруч із LLM/design і далі виключено); решта безпекових слів без змін.
- **Стан E-14:** зроблено 2026-11-18: `spec` прибрано з `PLAN_WORDS`; тип читається з тексту без імен `*.spec.*`/`*.test.*`.
- **Стан E-15:** зроблено 2026-11-18: `decide_stages` додає етап `implementation` (implementer) до будь-якої стратегії без нього, коли є `implementation_verb`; `architect` — ціле слово (`ARCHITECT_WORDS`).
- **Стан E-16:** зроблено 2026-11-18: `mixed` лише за ≥ 3 типами у заголовку й першому абзаці (`mixed_head`: без front matter, `Out of scope`, `Notes`, `Boundaries`); інакше тип із голови.
- **Стан E-17:** зроблено 2026-11-18: `named_files` не рахує файл задачі з каталогу `TASKS/`, `readme.md`/`claude.md`/`agents.md`, імена бібліотек `*.js` (розширений `FRAMEWORK_JS`); той самий basename під різними префіксами — один файл (крім типових `index`, `main`…); front matter `files:` проходить ту саму перевірку.
- **Підсумок четвертої пачки (E-13…E-17):** одноразовий замір на 38 нових задачах (holdout4), `1ad273b` → після кроків: Spearman complexity 0.03 → 0.13, scope 0.06 → 0.06, `mixed` 13 → 6, premium виправдані/хибні 2/2 → 2/1, хибний risk ≥ 4 через `token` 1 → 0. Сирі результати: `assess-eval/holdout4/` (локально). Далі словники не розширювати (E-18).

### E-18 — розмір задачі від викликача (замість словників)
- **Плагін:** перед Assessment порахувати шляхи файлів, що існують у workspace, з брифу і передати
  `context.affected_files` (лише число; без вмісту) — тоді спрацьовують надійні пороги рушія.
- **Studio:** передавати `affected_files`/`changed_lines` зі свого `size_log` (рядок у 04-studio-sync).
- **Тест:** plugin — бриф із трьома реальними шляхами → у запиті `affected_files: 3`; неіснуючі шляхи не
  рахуються.
- **Стан:** зроблено 2026-11-18 (плагін): `countAffectedFiles` (`assessment.js`) рахує різні відносні шляхи з брифу, що існують у workspace (≤ 200 токенів; абсолютні, `..` і symlink поза коренем ігноруються), і `start` передає лише `context.affected_files` числом (пропуск при 0); `sanitizeContext` приймає лише ціле 0..100000, імена не передаються. Тести в `tests/test-assessment.js`.

## Трек P6 — паритет плагіна зі studio (порівняння 2026-11-18)

Порівняння логіки плагіна й studio (детальна таблиця — у репозиторії studio,
дослідження за 2026-11-18 «orchestration parity plugin vs studio»). Різниця за задумом: у плагіні окремі
платні моделі й згода, у studio лише lanes і автоматичний ladder із бюджетом. Прогалини плагіна:

### P6-1 — Незалежність рев'ю за фактично обслуженою моделлю
- **Зміна:** після кожної дитини зберігати `info.providerID`/`info.modelID` (і, якщо шлюз віддає, фактичний
  deployment) у `stage.servedModel`; незалежність рецензента рахувати за обслуженими моделями авторів, коли вони
  відомі, і за сім'ями карток лише як запасний варіант; невідоме = не незалежне для `strict`.
- **Тест:** автор і рецензент через різні lanes, але обслужені тією самою моделлю → `heads` бачить збіг.
- **Стан P6-1:** зроблено 2026-11-18: після кожної дитини `stage.servedModel = {providerID, modelID}` з `info` (1.x `providerID/modelID`, 2.x `model:{providerID,id}`; null, якщо немає). Для lane шлюзу `modelID` — псевдонім lane, а не deployment, тому обслужена модель береться лише для прямих маршрутів (`stage.routeDirect`) і лише коли обидва боки (автор і запланований рецензент) конкретні; інакше — сім'ї карток, як раніше. `strict`: невідоме = не незалежне. Тест `tests/test-p6.js`.

### P6-2 — Хвости логів тестів зберігаються
- **Зміна:** `_testLogs` (≤ 4 KiB на запис) — частина запису запуску (run-store v2, без bump: нове поле етапу),
  тож після `recover` handoff має ті самі логи.
- **Тест:** recover після tester → handoff ревізії містить хвіст і exit code.
- **Стан P6-2:** зроблено 2026-11-18: `stage._testLogs` перейменовано на `stage.testLogs` (без підкреслення, тож `safeValue` його зберігає); хвіст ≤ 4096 байт, ≤ 16 записів, команда ≤ 1000 символів. Тест: після `recover` handoff містить хвіст і exit code.

### P6-3 — Облік вартості та опційна стеля в доларах
- **Зміна:** сумувати `info.cost` повідомлень дочірніх сесій (якщо OpenCode віддає) у `run.costUsd` і в добовому
  лічильнику (поруч із сесіями); невідома вартість = невідома, не нуль. Опційні `limits.maxRunCostUsd`,
  `limits.maxDailyCostUsd` (за замовчуванням вимкнені); при перевищенні — етап `blocked`, як для ліміту сесій;
  при невідомій вартості платної сесії і ввімкненій стелі — fail-closed (без нових платних запусків).
- **Тест:** дві платні сесії з відомою вартістю перевищують стелю → третя не стартує; невідома вартість при
  ввімкненій стелі → не стартує.
- **Стан P6-3:** зроблено 2026-11-18: `run.costUsd`/`stage.costUsd` — сума `cost` усіх assistant-повідомлень дитини (з `session.messages`; адаптер 2.x тепер передає `cost`/модель); невідоме — `costUnknown: true` (+ `run.paidCostUnknown` для платних), не 0. Добова вартість і кількість невідомих — у спільному `paid-dispatches.json` під тим самим замком (`addDailyCost`, `dailyCostToday`). Ліміти `maxRunCostUsd`/`maxDailyCostUsd` (за замовчуванням 0 = вимкнено, число 0..100000): перед кожним платним запуском (`_reservePaidDispatch`, і в `_paidLimitProblem`) відома вартість ≥ стелі або невідома вартість попереднього платного сеансу при ввімкненій стелі → етап `blocked`. Безкоштовні запуски не обмежуються. Вартість показано в `_report`. Обмеження: паралельні платні сеанси, що ще виконуються, у вартість не входять до завершення.
  Рев’ю-виправлення (M2): вартість платної сесії без завершеної відповіді (timeout/помилка/cancel), перервана (`recover`) чи скасована з неперевіреним створенням — невідома, не 0 (`_markPaidCostUnknown`, `paidCostUnknown`); тести в `tests/test-p6.js`.

### P6-4 … P6-6 — пізніше
- **P6-4 (зроблено, 02 §12):** при `context_overflow` без більшої lane — один раз стиснути handoff перед `blocked`.
- **P6-5 (зроблено, 02 §12):** поділ етапу (recut), коли він провалив усі дозволені band (аналог split у studio).
- **P6-6:** режим Assessment `auto` — лише за явним ключем конфігу з попередженням у GUI.

## Трек P7 — економія: модель за складністю етапу і контекст без повторного пошуку

Ті самі правила, за якими розподіляється робота між субагентами: дешевша модель для механічної роботи,
точний контекст замість повторного дослідження. У studio є аналог (`dispatch.py`, коміт `e1e86e17`:
`minor`, ≤ 1 год, ≤ 3 файли → легкий профіль; `major/critical`, > 4 год, > 10 файлів → повний).

### P7-1 — Handoff несе план і координати
- **Зміна:** `_handoff` передає наступним етапам, крім summary/scope/acceptance/changed, також `steps` планувальника
  (≤ 12), `evidence` попередніх етапів (≤ 12: `ref` + `observation` ≤ 120 символів) і невирішені findings
  warning/critical (≤ 6), у межах `HANDOFF_MAX_CHARS` (окремий бюджет, як для логів тестів), і рядок
  «починай із цих посилань, не скануй репозиторій заново».
- **Тест:** implementer після planner отримує steps і refs; бюджет не перевищено.
- **Стан:** зроблено 2026-11-18: `_refsBlock` у `runner.js` — окремий блок до 4000 символів (`HANDOFF_REFS_MAX_CHARS`) лише з пройдених залежностей етапу (транзитивно `depends_on`): steps планувальника/архітектора (≤ 12 × 200), evidence (≤ 12, observation ≤ 120), findings warning/critical (≤ 6 × 160) і рядок «Start from these references…». Понад бюджет спершу відкидаються evidence, потім steps, потім findings, найстаріші першими. Етап без залежностей блоку не має. Тести в `tests/test-gates.js`.

### P7-2 — Lane за складністю етапу в межах band
- **Зміна:** у `stageCandidates` (лише порядок кандидатів того самого band, band не змінюється):
  легкий етап (complexity ≤ 1, scope ≤ 1, risk ≤ 2, роль implementer/reporter/tester) → спершу найлегша
  придатна lane (наприклад `fast-free`, якщо проходить поріг ролі, інакше `code-free`); важкий (complexity ≥ 4
  або risk ≥ 4) → спершу сильніша (`strong-free` для implementer, `reasoning-free` для planner/reviewer);
  інакше — як зараз. Таблиця — у конфігу (`generation.difficultyLanes`), дефолт — ця. Причина вибору — у діагностиці.
- **Тест:** легкий/важкий/звичайний етап — порядок кандидатів; band ніколи не змінюється; без карток варіантів — як раніше.
- **Стан:** зроблено: `routes.js` (`stageDifficulty`, `DEFAULT_DIFFICULTY_LANES`, `stageCandidates(..., {analysis, difficultyLanes})`),
  валідація `generation.difficultyLanes` у `contracts.js`, `runner.js` `_selectLane` бере `run.analysis` стадії.
  `source` кандидата — `difficulty:light|heavy`. Легким етап вважається лише коли відомі всі три числа, тож
  `run.analysis` має нести `scope` (зараз зберігає лише risk/complexity — потрібна правка виклику оцінки).

### P7-3 — пізніше
- Повторне використання результатів explore/scout між запусками того самого HEAD (кеш із fingerprint).

---

## Трек P8 — покращення за двома незалежними оцінками (2026-11-18)

Зведено з власних ідей і двох оцінок Fable (одна пропонувала незалежно, друга оцінювала запропоноване).

| # | Що | Де | Розмір |
|---|---|---|---|
| P8-1 | Табличні сценарії рішень оркестратора на наявному fake-клієнті: результати етапів → очікувана послідовність (band, lane, стан); сценарії з product-todo P3 | plugin `tests/` | M |
| P8-2 | Локальний журнал етапів (append-only JSONL поза деревом): lane, band, спроби, результат, вартість, input/output/cache токени (невідоме ≠ 0), прогноз Assessment; лише числа й імена lanes | plugin `run-store.js`, `runner.js` | S |
| P8-3 | `/fl-run --dry`: етапи, ролі, кандидати lane, band, точки згоди, ліміти — без викликів моделей і без доларової оцінки | plugin `runner.js`, `index.js`, `default-config.js` | S |
| P8-4 | Toast при переході в `awaiting_escalation` (V1/V2, якщо API є) | plugin | S |
| P8-5 | Без модельного рев'ю для тривіальних змін (direct, risk ≤ 2, малий diff, тести exit 0), консервативний поріг у конфігу | plugin `runner.js` `_withVerification` | S |
| P8-6 | Одна класифікація складності етапу: Assessment віддає `stage.difficulty` (light/normal/heavy, additive); P7-2 і studio читають її | core `task_analysis.py`, plugin `routes.js`, studio | M |
| P8-7 | Reasoning effort за складністю етапу (варіант моделі з `laneVariants`) — після P8-2 | plugin | M |

Стан P8-2 (2026-11-18): зроблено - `RunStore.appendJournal` пише `journal-YYYY-MM.jsonl` у базовій теці стану (поза деревом проєкту, ротація за місяцем UTC, сумарний ліміт 20 МБ з видаленням найстаршого місяця, один `O_APPEND`-запис на рядок, збій не валить запуск і логується один раз). Рядок на завершену спробу (також ревізійну дитину): ts, хеш workspace, runId, stageId, role, band, lane, attempt, outcome, qualityFailures (у band до спроби), costUsd або null+costUnknown, tokens input/output/cacheRead/cacheWrite (невідоме = null), durationMs, assessment, difficulty. Лише числа й імена lanes. Тести `tests/test-p8.js`.

Стан P8-3 (2026-11-18): зроблено - `--dry` (у будь-якому порядку з `--write`) розбирає `parseEnvelope`; після одного Assessment і admission `_dryReport` показує етапи в порядку залежностей, кандидатів lane по band із джерелом і перевіркою admission, точки згоди, ліміти; без дочірніх сесій, без запиту/nonce/toast, без запису run на диск, без доларової оцінки. Тести `tests/test-p8.js`.

Стан P8-4 (2026-11-18): зроблено - залежність `notify` у `RunManager`; V1 (`index.js`) викликає `client.tui.showToast`; V2 server (`v2.js`) використовує `ctx.tui.showToast`/`ctx.toast.show`, лише якщо хост їх дає (у документованому server-контексті V2 toast API немає - тоді без сповіщення). Один toast на відкритий запит згоди (`awaiting_escalation`) і на premium checkpoint (`awaiting_premium`): run, етап, from→to, `/fl-resume <runId> approve <nonce>` або Settings. Відсутній/збійний API не блокує. Тести `tests/test-p8.js`.

Стан P8-6 (2026-11-18): готово в core - `recommendation.stages[].difficulty` (light/normal/heavy, additive; версії без змін), правило в `task_analysis.py` (`DIFFICULTY_*`) і `docs/contract.md` §1b; тести engine №28 і benchmark `fixed_by: "P8-6"`. Прийняття в plugin (P7-2, `routes.js`) і studio - окремі кроки.

Стан P8-6 -> P7-2 plugin (2026-11-18): зроблено - `stageDifficulty`/`stageCandidates` беруть `stage.difficulty` (light/heavy/normal) з Assessment; локальне правило з `run.analysis` лише коли поля нема (або значення невідоме); light/heavy потребують ролі в таблиці `generation.difficultyLanes`, `normal` = без lane за складністю. Тести `tests/test-routes.js`. Studio - окремий крок.

Стан P8-5 (2026-11-18): зроблено - `generation.trivialReview` `{skip: true, maxChangedFiles: 2, maxChangedLines: 30}` (валідація в `contracts.js`). Лише reviewer пропускається (`_trivialReviewReason` у `runner.js`), коли: strategy `direct`, risk <= 2, кожен пишучий етап light, нативний diff <= ліміти (рядки відомі лише якщо кожен запис diff має additions/deletions, інакше не пропускаємо), команди `verification` плану є і кожна має нативний exit 0 (з 2026-11-19, раніше `testCommands`); без ревізій, збоїв, повторних спроб, warning/critical findings і unverified. Без налаштованих тестів не пропускаємо. Звіт: `review skipped: trivial change (...)`. Тести `tests/test-scenarios.js` (15a-15k).

Стан P8-7 (2026-11-18): зроблено - `generation.variantByDifficulty` `{light, normal, heavy}`; пріоритет: явний `laneVariants[lane]` > `variantByDifficulty` > типовий; застосовується лише якщо каталог хоста перелічує варіант для моделі lane (`modelVariants` з `resolveModelRoutes`, direct і gateway lanes). Вибраний варіант у `stage.variant` і в рядку журналу (`variant`, null якщо нема). Тести `tests/test-scenarios.js` (16a-16f), `tests/test-p8.js`, `tests/test-contracts.js`.

Стан «Платні моделі» (2026-11-19): зроблено - одне налаштування `generation.escalation.mode` = `never` / `ask` / `auto` (`manual` лишається для сумісності); `never` = `policy: free_only` (одне правило `paidAllowed(config)` у `contracts.js`, шлюз `_requestBand` у `runner.js`). GUI: вибір «Платні моделі», `free_only` прибрано з політики (показується як Ніколи + free_first, зберігається як `mode: never`). Тести `tests/test-contracts.js`, `tests/test-run-manager.js`, `tests/test-scenarios.js` (8e-8h), `tests/test-gui-profile.js`.

Пізніше: «хто обслужив» від core для gateway lanes; виміряна якість маршрутів (studio `routerating`); калібрування
аналізатора на фактах з P8-2; доступність lanes у картці; перша ревізія в сесії автора; таблиця «критерій → доказ»;
порівняння з baseline (5–6 задач × 3 повтори, спершу free).

Відкинуто: спільна політика порогів у guard.json (пороги різні за задумом; core не знає про run); аварійний вимикач у
core (прямі моделі йдуть повз core; для `-paid` рубіж — бюджет платного ключа, P3-4); запис результатів плагіна в
`outcome_rank` (плагін не бачить обслуженої моделі gateway lane).

Спрощення: прибрати режим `manual` і `awaiting_premium` після P8-1; винести band-каскад із `runner.js` в окремий
модуль; `basis` звести до measured/declared/unknown; словникові раунди аналізатора зупинено (E-17 — останній).

---

## Трек P5 — відкладено

- **P5-1** Адаптація до переповнення контексту в plugin (шлюз має `context_window_fallbacks`; робити лише
  якщо S-1/практика покаже потребу).
- **P5-2** Український словник евристики Assessment (після E-0…E-5, якщо бенчмарк покаже потребу).
- **P5-3** Валютний бюджет у plugin (зараз межа — бюджет платного ключа LiteLLM і ліміти провайдерів).

Стан «Звичайне повідомлення і агенти плагіна» (2026-11-19): зроблено - повідомлення агентові `fl-coordinator` без envelope запускає run (типово write; `--read`/`--dry`/`--write` на початку; `/fl-run` без змін, `--read` no-op); згоди лише через `/fl-resume`-envelope або GUI RPC; активний run відхиляє нове повідомлення. Плагін сам задає `fl-*` агентів і команди на кожному старті (V1 `config`-хук, V2 `ctx.agent.transform` для наявних агентів), зберігаючи лише model/temperature/top_p; install більше не пише agent/command у конфіг. Тести `tests/test-run-manager.js`, `tests/test-managed-config.js`.

Стан «Питання з відповідями» (2026-11-19): зроблено - стан `awaiting_answer` (питання Assessment `missing_information` і planner `StageResult.questions`, `limits.maxQuestionRounds` = 2), `op="answer"` читає відповіді з завершеної tool-part `question` поточної сесії (`state.metadata.answers`, запасно текст виводу) або звичайного повідомлення; `questions.mode` ask/recommended (припущення в handoff, у блоці рев'юера й у звіті); `generation.stageSkills` (allow після deny, до native-заборон; GUI-секції). Не перевірено на справжньому хості: фактична форма tool-part `question` у 2.3.2 (`metadata.answers`), поведінка `question` для primary-агента `fl-coordinator`, наявність частин поточного повідомлення в `session.context` під час виклику tool.

Стан «Два платні стовпці, Старт, Ліміти, onPaidUnavailable» (2026-11-19): зроблено - Settings: «Підписка»/«Баланс» на роль (`roleRoutes.included/.priced`, band визначає стовпець), міграція `roleModels.premium` при Save, «Старт» (`roleBands`), секція «Ліміти» (4 значення), `generation.escalation.onPaidUnavailable` (wait | next_band: недоступна підписка → баланс через звичайний шлюз; free → платний ніколи); тести в test-scenarios 17a-g, test-gui-profile, test-model-routes, test-contracts. Див. 02 §2а.

Стан «onFreeUnavailable» (2026-11-19): зроблено - `generation.escalation.onFreeUnavailable` (wait | subscription: усі free недоступні → інший free-маршрут, короткий Retry-After (`FREE_SHORT_RETRY_AFTER_MS` = 20 с) чекається, інакше free → included через звичайний шлюз; у priced напряму ніколи), GUI «Коли безкоштовні недоступні» (EN+UK), валідація в contracts.js; тести test-scenarios 18a-l, test-contracts, test-gui-profile. Див. 02 §2а.

Стан «Облік кешу промптів» (2026-11-19): зроблено - сума токенів/cost по етапу (`stage.usage`, журнал: `tokens.reasoning`, `cache.{share,savedUsd}`), частка кешу й оцінка економії за цінами каталогу моделей (`lanePrices` з `resolveModelRoutes`; V2 `cost.cache.read`, V1 `cost.cache_read`), рядок «cache N% (… of … input), saved ≈ $…» на етап і підсумок у звіті; V2-адаптер передає `tokens` повідомлення. Тести в `tests/test-p8.js`. Не перевірено на справжньому хості: чи `session.context` 2.3.2 повертає `tokens` у assistant-повідомленнях.

Стан «Рівні складності платних маршрутів і деталізація плану» (2026-11-19): зроблено - `roleRoutes[role][band]` = один маршрут або `{default, heavy?}` (валідація в `contracts.js`, `light` відхиляється; `direct-route-<band>-<role>-heavy` у `model-routes.js`; вибір і запасний порядок у `routes.js` `tierDifficulty`/`stageCandidates`); GUI «Звичайні/Складні задачі» у платних стовпцях; `generation.planDetailByDifficulty` і інструкція деталізації плану (normal/heavy) у handoff planner/architect (`planDetailInstruction`). Облік ліміту підписки (a68d830) прибрано окремим комітом (у OpenCode своя статистика). Тести `tests/test-tiers.js`. Не перевірено на справжньому хості: GUI з двома select-ами в колонці.

Стан «P0: безпека налаштувань, режим model, Старт-fallback» (2026-11-19): зроблено - (1) суворіші налаштування діють на живий менеджер до наступного запуску (`applyRestrictive`, `liveSettings`; test-restrictive); (2) `assessment.mode` = `model` за замовчуванням, запис у звичайному повідомленні лише при `task.writes === true` або `--write`, питання класифікації → `awaiting_answer` → `context.classification`, `CLASSIFIER_UNAVAILABLE` → чіткий звіт, `context.project` (`project-facts.js`; test-classification); (3) платний Старт, що неможливий, падає на free із причиною, reviewer позначається «not independently reviewed»; (4) ліміти сесій рахують `included`+`priced`, USD-стелі лише `priced`, підказки GUI EN+UK; (5) координатор на free lane (`plan-free`), перевірка в run, відмова при Never; (6) V2 відсутній `fl-*` агент = `AGENTS_MISSING`, `/fl-run` і `/fl-resume` як V2-команди (test-v2-agents); (7) повторний короткий Retry-After на тому самому free = «free unavailable»; (8) видалено `policy`, `manual`, premium checkpoint (міграція `normalizeLegacyConfig`); тести переписані (`tests/legacy-policy.js` лише переводить старі сценарії на «Старт платно»); (9) документи 00/02/05. Лишилось: контракт верифікації та спрощення таблиці маршрутів (окремі агенти).

Стан «Верифікація за планом» (2026-11-19): зроблено - поле `verification` у StageResult planner/implementer (`contracts.js`), підказки `discoverTestHints` (`project-facts.js`), tester виконує команди плану з нативним exit 0 на кожну, `verification.none` пропускає tester із записаною причиною (reviewer обов'язковий, пропуск тривіального рев'ю недоступний), перевірка самообраних тестів рев'юером, `testCommands` = точний allowlist лише для tester, write implementer без native `question`, `vision` для прямих моделей з каталогу. Тести `tests/test-verification.js`, test-scenarios V1a-e. Не перевірено на справжньому хості: чи справжні моделі стабільно повертають `verification` (поле не обов'язкове для валідації), форма `modalities` у каталозі 2.3.2, зіставлення bash allow-шаблону з точною командою. Див. 02 §11.

Стан «Одна таблиця маршрутів, одна складність» (2026-11-19): зроблено - `roleRoutes[role].free` - впорядкований список (lane або пряма модель), `included`/`priced` - маршрут або `{default, heavy?}`; старі `roleLanes`/`roleModels`/`paidRoleLanes`/`providerBands`/`coordinatorLane`/`smallLane`/`laneVariants`/`variantByDifficulty`/`difficultyLanes` мігрують одноразово (`route-migration.js`, ідемпотентно; `roleAlternates` лишаються запасними маршрутами band) і під час роботи не читаються; складність - лише `stage.difficulty` від аналізатора (відсутня = normal), видалено `DEFAULT_DIFFICULTY_LANES`, `stageDifficulty`, локальні запасні правила `tierDifficulty`; технічний збій пробує наступний маршрут того ж band; Settings: редактор впорядкованого списку безкоштовних маршрутів, рядки лише для шести ролей аналізатора, довідка EN+UK; звіти й причини відмов називають `provider/model` і справжню причину по кожному маршруту. Правило - 00 §5, форма й порядок - 02 §2. Тести `tests/test-route-migration.js`, test-routes, test-gui-profile, test-scenarios 11-12c/16a-f. Не перевірено на справжньому хості: GUI-редактор списку у справжньому Desktop 2.3.2, міграція реальних файлів користувача, чи каталог хоста перелічує варіанти для gateway-lane (без цього variant lane-маршруту ігнорується). Незавершені in-flight run із збереженою згодою після оновлення відхиляються (змінився склад `executionConfig`).

Стан «Виправлення передрелізного огляду» (2026-11-19): зроблено - (1) відповіді на питання класифікації читаються лише зі слів користувача (мітка, далі EN+UK текст із запереченням), `recommended` ніколи не відповідь, нечитабельне/суперечливе перепитується; питання класифікації не припускаються навіть у `recommended`; 400 дверей на класифікацію - теж перепитування; (2) відповіді `question` лише з викликів після відкриття раунду + маркер раунду; (3) клієнтський таймаут `model` 35 с (менший `timeoutMs` піднімається, лог один раз); (4) gate tester і пропуск рев'ю - одне правило `commandCovers`; (5) пропуск тривіального рев'ю лише з верифікації planner-а; (6) V2: прапорці `synthetic`/`ignored`, пропуск host-повідомлень як батьківського envelope, `/fl-run`/`/fl-resume` відмовляють, якщо агент чату не `fl-coordinator`; (7) посилення налаштувань не робить run, що чекає, нерозв'язним, `applyRestrictive` знімає `subscription`/`next_band`; (8) міграція маршрутів логує `dropped: ...`; (9) core: `context.classification` лише в `model`, поганий `classifier` override - 400. Тести: test-classification, test-questions, test-gates, test-verification, test-scenarios (15l-o, V1f), test-restrictive, test-v2-adapter, test-v2-agents, test-route-migration, test-assessment, `tests/task-analysis-model-mode.py`. Не перевірено на справжньому хості: чи 2.x повертає `state.time`/`metadata` у tool-part `question` і `session.get().agent` (без них діє маркер раунду, а агент вважається невідомим і `/fl-run` не блокується), що 2.x позначає як host-повідомлення в `user`-типі (враховано типи `synthetic`/`system`/`compaction` і `metadata.synthetic|ignored|system|compaction`). Пропуск рев'ю тривіальної зміни тепер потребує stage planner-а з `verification`.

Стан «GUI маршрутів і якісний fallback по списку free» (2026-11-19): зроблено - (1) вибір моделі в таблиці маршрутів іде через пошуковий вибір хоста (`ctx.dialogs.select`, назви `провайдер / назва (id)`), кнопка `ctx.ui.Button` показує поточний вибір або плейсхолдер, `×` очищає; короткі списки (Старт, reasoning) - `ctx.ui.Select` з явним варіантом замість порожнього значення; нативних `<select>` не лишилось; (2) рядки free-списку однорядкові однакової висоти; (3) список free/платних lane будується за ефективним band картки (раніше фільтр за `priceClass` снапшота ховав lane); (4) 2 провали якості на free-маршруті ведуть до наступного маршруту списку, стеля `limits.maxFreeRoutesPerStage` (3), потім наступний band; журнал/звіт називають маршрут і причину; тести `route quality` у `tests/test-run-manager.js`.

Стан «Навички-діалоги в етапах» (2026-11-19): зроблено - питання етапу будь-якої ролі (`questions`/`status: needs_input`) і відповіді користувача йдуть у ту саму дочірню сесію (запасний шлях - новий child, лише коли сесії немає), `limits.maxSkillQuestionRounds` (6) на етап із навичками, вичерпання в `ask` блокує без припущень, правило діалогу в handoff етапу з навичками, GUI: чипи й пошуковий вибір навичок зі списку OpenCode. Тести `tests/test-questions.js` (продовження в тій самій сесії, запасний шлях, ліміти раундів, текст handoff, валідація). Живий прогін (2026-11-19, OpenCode 2.3.2, `opencode-cli run --standalone`, planner зі `stageSkills=["brainstorming"]`): planner викликав `skill` `brainstorming`, повернув `needs_input` з питаннями, координатор їх показав (інструмент `question` у неінтерактивному `run` дає помилку - користувач відповідає звичайним повідомленням у тій самій CLI-сесії), відповідь прийшла наступним user-повідомленням у ТУ САМУ дочірню сесію (`FL DIALOG CONTINUATION`), далі StageResult `pass`. Обидва прогони - по одному раунду питань (другий із 3 питаннями); 3 раунди підряд на живій моделі не отримано (модель закрила дизайн за один раунд), багатораундовість перевірена лише тестами.

Стан «Розвідники, eval, чистка» (2026-11-20): зроблено - (1) паралельні read-only розвідники перед planning-етапом (лише коли у запуску є planner або два й більше етапів; для запуску з одного етапу їх немає) (`research.js`, `generation.researchers`, див. 02 §12), тести `tests/test-run-manager.js` (4b) і `test-contracts.js`; (2) набір оцінювання `eval/` (02 §13), тести `tests/test-eval.js`; (3) GUI: знайдені команди тестів як пропозиція з кліком «+ додати» (`gui-profile.js` `testCommandOffers`/`addTestCommand`, `v2.js` `effective.testHints`), старі копії плагіна в `C:	emp` і `.bak-simplify` видалено (конфіг OpenCode вказує на `~/.config/opencode/fl-orchestrate`), класифікатор моделі: бриф «Додай у util.js функції multiply і divide ...» на живих воротах (127.0.0.1:4100, mode model) 16 з 16 разів `change/writes/light/high` без питань (з контекстом проєкту й без) - не відтворено, промпт ядра не змінювався (виправлення 9444c82 від 2026-11-19 уже в промпті).
