# Етап 2 — Implementation Report: OpenCode Adaptive Orchestration + free-llm

Стан: **завершено в межах доступних MUST-вимог** (2026-11-16). Core-частина (Assessment HTTP
route) перевірена на двох платформах (WSL + Windows). OpenCode-частина (конфіг, plugin,
skills, commands) реалізована субагентом і **незалежно верифікована** (живе завантаження
OpenCode 1.19.5, конфіг-diff, 184 офлайн-тести повторним прогінням, live e2e blocked-path).
Деталі OpenCode-частини — `02b-subagent-report.md`. Чесно незавершено: live managed
happy-path (`assessment: available` → `completed`) — потребує запущеного assessment-сервісу
і capability-snapshot (розділи 14–15).

## 1. Що реалізовано (core-частина)

Окремий Assessment HTTP route `POST /v1/task-assessment` у core free-llm (стандартний модуль
`task_assessment_http.py` + лаунчер `task-assessment-http` + systemd unit), поверх існуючого
Task Analysis Engine (`task_analysis.analyze`) без дублювання логіки:

- **Auth**: Bearer-токен з явним `assessment:invoke`. Fail-closed: без налаштованого токена —
  503, двері не відкриваються. Відмова (401/403/503) — **одна відповідь і завершення запиту**:
  рушій аналізу після відмови не викликається, і не викликається двічі. Порівняння токенів —
  `hmac.compare_digest` (constant-time).
- **Транспорт**: `Content-Type: application/json` (інакше 415), byte-bound 16 KiB request /
  128 KiB response, перевірка LIMIT **до** читання тіла (413), `Connection: close` на ранніх
  відмовах — обривів keep-alive немає.
- **Спільний ліміт одночасних аналізів** (`max_inflight`, за замовчуванням 4): понад ліміт —
  **429 RATE_LIMITED без постановки в чергу** (non-blocking acquire). Слот тримається до
  завершення **воркера**: після 504 аналіз може продовжуватися, слот звільняється у `finally`
  воркера рівно один раз.
- **Deadline сервера коротший за клієнтський** (heuristic 5 c / auto 30 c): перевищення —
  504 DEADLINE_EXCEEDED, запит завершується, worker доживає своє.
- **Stable error codes** у JSON `{"error": {"code","message","request_id"}}`: INVALID_REQUEST,
  RECURSION_REFUSED, UNAUTHENTICATED, FORBIDDEN, PAYLOAD_TOO_LARGE, UNSUPPORTED_MEDIA_TYPE,
  RATE_LIMITED, ASSESSMENT_UNAVAILABLE, DEADLINE_EXCEEDED. Без сирих upstream-тіл у message.
- **Recurse-захист**: завдання, що називає endpoint (`/v1/task-assessment` + маркери рушія),
  відхиляється 400 RECURSION_REFUSED **до** виклику рушія.
- **Інтеграційні межі** суворіші за межі рушія: task ≤ 8000 символів, repository_summary ≤ 500,
  constraints ≤ 12 × 200; невідомі поля context відкидаються.
- **Схема відповіді** `schema_version`/`policy_version` = **1.1** (документ рушія: analysis,
  recommendation{strategy, stages}, findings, missing_information, metadata, limitations,
  explanations). Fallback моделі — це 200 з `metadata.fallback_used`, не помилка.

## 2. Які компоненти повторно використано

- `litellm/task_analysis.py` — рушій (heuristic/auto/llm, validation, recursion guard, schema
  1.1): **без змін** (ported file не чіпався; двері додають лише інтеграційні межі).
- `lib/env.py` — читання налаштувань (environment → hooks.env → default; порожнє = unset).
- Конфігурація free-llm (provider, lanes) в OpenCode — існуюча, не дублюється (див. розділ 5).

## 3. Файли створено/змінено (core)

| Файл | Статус | Роль |
|---|---|---|
| `litellm/task_assessment_http.py` | створено | HTTP-двері (handler, Door, AssessmentServer, main) |
| `litellm/task-assessment-http` | створено | лаунчер (755) |
| `litellm/task-assessment-http.service` | створено | systemd unit (opt-in, loopback, без enable) |
| `install/manifest.tsv` | змінено | +3 рядки: модуль (644), лаунчер (755), unit (644, no-enable) |
| `tests/task-assessment-http.py` | створено | 39 checkів: auth/contract/bounds (підставний рушій + реальний heuristic) |
| `tests/task-assessment-inflight.py` | створено | 11 checkів: 504 → 429 (worker зайнятий) → успіх → слоти звільнені |
| `litellm/task-assessment` | **pre-existing, untracked** | попередній варіант дверей (не мій); не має manifest row — окремий технічний борг, не блокує етап |

OpenCode-сторона (субагент, верифіковано мною):

| Файл | Статус |
|---|---|
| `%USERPROFILE%\.config\opencode\plugins\fl-orchestrate\` (`index.js`, `contracts.js`, `assessment.js`, `runner.js`, `package.json`) | створено |
| `...\fl-orchestrate\tests\` (6 файлів, 184 перевірки) | створено |
| `%USERPROFILE%\.config\opencode\skills\fl-{assessment-handoff,planning,implementation,review}\SKILL.md` | створено |
| `%USERPROFILE%\.config\opencode\capability-snapshot.example.json` | створено (шаблон) |
| `%USERPROFILE%\.config\opencode\opencode.jsonc` | змінено: +`plugin`, +`agent` (4), +`command` (2); URL assessment → `http://127.0.0.1:4100/v1/task-assessment`; усе інше біт-в-біт |

## 4. Конфігурації змінено (core)

- `install/manifest.tsv` — 3 рядки (див. розділ 3). Іншого конфіга core не чіпано.
- Токен assessment на хості: `FREE_LLM_ASSESSMENT_TOKEN` (environment) або
  `FREE_LLM_ASSESSMENT_TOKEN_FILE` (шлях до файлу) — **щой не задано, двері fail-closed (503)**.

## 5. Як підключено free-llm

- Gateway `http://<gateway-host>:4000` (OpenAI-сумісний) — **без змін**, healthy, 54 моделі;
  Assessment route — окремий процес, НЕ monkey-patch роутера проксі (spec забороняє).
- Assessment-сервіс — той самий рушій, що й proxy-callback `task-analysis`, отже **не дублює**
  server-side scoring/Task Analyzer/Policy Engine.
- **Рішення про розгортання (нове, перевірене)**: сервіс працює на **Windows** (Python 3.14.3),
  запущений з WSL-mounted файлів core:
  `python ./litellm/task_assessment_http.py --host 127.0.0.1 --port 4100`
  токен — з environment/файлу. OpenCode (Windows) досягає `http://127.0.0.1:4100` без NAT-проблем
  (Windows→WSL NAT односторонній). WSL + systemd unit залишаються варіантом для WSL-хостів.
  URL для плагіна — конфіг-значення `FL_ASSESSMENT_URL` (fallback при недоступності — див. розділ 11).

## 6. Які agents працюють (перевірено живим `opencode serve` + `GET /agent`)

| Агент | Mode | Модель | Permissions (ключові) | Роль |
|---|---|---|---|---|
| `fl-coordinator` | primary | free-llm/plan, steps 6 | **тільки** `fl_orchestrate`; `task`/`write`/`edit`/`bash`/`webfetch`/`websearch` — deny | один виклик інструмента, звіт verbatim |
| `fl-planner` | subagent | free-llm/plan | read-only (`edit`/`bash` deny) | план за skill `fl-planning` |
| `fl-implementer` | subagent | free-llm/code, steps 12 | `edit` лише коли сесія дозволяє; `bash` deny | реалізація за skill `fl-implementation` |
| `fl-reviewer` | subagent | free-llm/review | read-only, `bash: ask` | незалежний review за skill `fl-review` |

Усі на free-llm lanes (premium НЕ задіяно); read-only агенти не мають write-інструментів.

## 7. Які skills доступні (перевірено: у system prompt агента, перелік отримано від самої моделі)

- `fl-assessment-handoff` — спільний формат handoff (metadata, basis, blockers, premium-запит)
- `fl-planning` — selective reading + схема плану (goal, evidence, scope, dependencies, stages)
- `fl-implementation` — безпечний refactoring, перевірки з exit code
- `fl-review` — 4 окремі перевірки, verdict тільки з evidence
- Існуючі `verify-change` / `debug-failure` — **повторно використані**, не дубльовані

Формат OpenCode: короткий description у frontmatter, тіло завантажується агентом за потреби (progressive disclosure).

## 8. Які commands доступні (перевірено живим `GET /command`)

- `/fl-run` (агент `fl-coordinator`) — envelope `[FL-ORCHESTRATE v1, op=run, args]`, без shell-expansion
- `/fl-resume` (агент `fl-coordinator`) — `op=resume, runId`
- Конфліктів імен не було (перевірено проти наявного списку команд)

## 9. Як працює plugin `fl_orchestrate` (plain ESM JS, `~/.config/opencode/plugins/fl-orchestrate/`)

- `index.js` — default-export `{ server }`, один інструмент `fl_orchestrate` (ops `start`/`resume`),
  scope-чек (тільки `fl-coordinator`), `serverAuthHeaders()`, dispose.
- `contracts.js` — валідація envelope/конфіга, capability snapshot (свіжість ≤ 24 h, floor:
  `toolCall`/`contextTokens≥8192`/`outputTokens≥2048`), `extractFinalJson` (один parse, без
  LLM-repair), ліміти.
- `assessment.js` — HTTP-клієнт до Assessment door: ліміти (task ≤ 8000, body ≤ 16 KiB); надмірний complete brief
  відхиляється (`PAYLOAD_TOO_LARGE`) до надсилання, а якщо body не вміщується — опускається довільний
  context (`contextOmitted`), а не обрізається задача; single-flight, TTL-кеш 300 c, деградація `ASSESSMENT_UNAVAILABLE`
  (без LLM-замінника — чесний блок).
- `runner.js` — RunManager: run-записи `${workspaceIdentity}|${sessionID}|${rootMessageID}`,
  DAG stage-ів, ≤ 2 read-only паралельних stage, **один managed writer** (немає одночасного
  запису в одні файли), quality gates, technical fallback (≤ 1 підтверджена free-альтернатива
  на stage), premium — **тільки структурований handoff** + стан `awaiting_premium`
  (dispatch premium заборонено), cancel → abort дітей, sweep завершених (30 хв).
- Стратегії workflow (direct, plan_execute, research_synthesis, implement_validate,
  review_escalate, adaptive) — вибір за assessment-документом, без додаткових LLM-викликів
  для тривіальних задач (heuristic → direct).

**Верифікація (моя, 2026-11-16):** плагін завантажується живим OpenCode 1.19.5
(`opencode serve` у scratch-каталозі): інструмент `fl_orchestrate` реєструється, 4 агенти з
коректними моделями і permissions, команди `/fl-run`/`/fl-resume` реєструються; конфіг —
additive-only (diff проти `.bak-phase2`: додано лише `plugin`/`agent`/`command`, усе інше
біт-в-біт). Живий `POST /fl-run` (звіт субагента): один виклик інструмента → чесний
`blocked`-звіт (`ASSESSMENT_UNAVAILABLE`), без dispatch і записів.

## 10. Як налаштувати premium

- Політика `free_first` за замовчуванням (конфіг плагіна `policy`); доступні: `free_only`,
  `free_first`, `balanced`, `quality_first`.
- Premium — **ніколи** не диспетчеризується плагіном: тільки структурований handoff-блок
  (запит з обґрунтуванням) + стан `awaiting_premium`; повернення через `/fl-resume <runId>`
  з результатом від користувача. Limits: `maxPremiumCheckpoints: 2`, `maxReassessments: 1`.
- На free-llm gateway premium-моделей немає, тому live premium-перехід не тестувався
  (офлайн-тести premium-шляху проходять); credentials premium не зберігаються в плагіні.

## 11. Як працює fallback

- **Assessment-сервіс недоступний/timeout** → плагін не блокує задачу: деградація за spec
  (консервативний workflow без assessment) + діагностика у звіт (деталі — розділ 9,
  `02b-subagent-report.md`).
- **Model failure в `auto`-reжимі** → один класифікатор-виклик, при невдачі — heuristic reading
  + `metadata.fallback_used=true` + limitations (200, не помилка).
- **504/429 з сервера** → клієнтська реакція за stable code (429 — повтор зі збільшеною
  затримкою, обмежено; 504 — деградація, без нескінченних повторів).
- **Technical fallback моделі** (lane/model) — логіка плагіна (`runner.js`): ≤ 1 підтверджена
  free-альтернатива з `roleAlternates` на stage (§9), без premium.

## 12. Як запустити tests (core)

```bash
# в WSL (або на Windows — перевірено на обох):
cd <repo>
python3 tests/task-assessment-http.py        # 39 checkів, loopback, офлайн
python3 tests/task-assessment-inflight.py    # 11 checkів, 504->429->успіх
python3 tests/task-analysis-engine.py        # рушій (без змін)
python3 tests/task-analysis-callback-row.py  # callback row
bash tests/smoke-install.sh                  # manifest-rows (див. розділ 13)
bash tests/private-refs.sh                   # ratchet приватних посилань
```

Тести офлайн, loopback, без `/etc/litellm`, без мережі, без модельних викликів; підставний
рушій ін'єктується в `AssessmentServer(analyzer=...)`, тестовий токен — лише в пам'яті.

## 13. Результати перевірок (фактичні, 2026-11-16)

| Перевірка | WSL (Py 3.10) | Windows (Py 3.14) |
|---|---|---|
| `tests/task-assessment-http.py` | 39/39 passed | 39/39 passed |
| `tests/task-assessment-inflight.py` | 11/11 passed | 11/11 passed |
| `tests/task-analysis-engine.py` | passed | (не чіпано) |
| `tests/task-analysis-callback-row.py` | passed | (не чіпано) |
| `task-assessment-http --check` | OK (conf resolved, auth fail-closed) | — |
| рушій heuristic з WSL-mounted файлів | — | OK (v1.1 doc, llm_used=false) |
| **live-розгортання на Windows** (окремий процес, 127.0.0.1:4100, curl) | — | OK: 200+валідний v1.1 doc / 403 FORBIDDEN (один раз) / 401; зупинка чиста |
| `tests/smoke-install.sh` | 79 fail — **усі pre-existing/середовищні** (A/B зі stash: мої рядки дають 0 нових fail і виправляють 3 «no manifest row») | — |
| `tests/private-refs.sh` | fail — **у git-worktrees** `.claude/worktrees/*` (pre-existing); мої файли чисті | — |
| key-shape / secret leak | нові файли без secret-форм; токен лише в пам'яті тестів | — |
| Plugin офлайн-тести (`tests/test-*.js`, 6 файлів, 184 перевірки) | — | **184/184 passed** (мій повторний прогін, всі `exit=0`) |
| Plugin live-завантаження (`opencode serve` + `GET /agent`,`/experimental/tool/ids`,`/command`) | — | **OK**: 4 агенти (`fl-*`) з моделями+permissions, інструмент `fl_orchestrate`, команди `/fl-run`,`/fl-resume`; конфіг additive-only (diff проти backup) |
| Конфлікт hooks / секретів у plugin | — | **немає**: один інструмент, scope-чек `fl-coordinator`; secret-форми лише у test-fixtures (самоперевірка санітайзера) |

Пояснення pre-existing fail: Python цього середовища не має `os.getuid` (проверено
`hasattr(os,'getuid')` → False), тому `lib/filestore.py` та частина інструментів падають у
cyclic tests — це не пов'язано із змінами етапу (A/B-порівняння smoke-install із/без моїх рядків).

## 14. Відомі обмеження

1. **`litellm/task-assessment`** (pre-existing untracked, 16.6 KiB) — попередній варіант дверей
   без manifest row; блокує `smoke-install` ще до мого етапу. Консолідація з
   `task_assessment_http.py` — окремий завдання для core.
2. **Windows→WSL NAT** односторонній: WSL-варіант розгортання недостижний з Windows без
   port-forward/mirrored mode; тому обране Windows-розгортання (розділ 5).
3. Assessment-сервіс на Windows потребує запущеного WSL (файли core на mount).
4. `auto`/`llm`-режими в реальному виклику потребують налаштованого класифікатора на хості;
   офлайн-тести покривають heuristic + fallback-логіку.
5. OpenCode-тести — офлайн (184) + live e2e **blocked-path** (assessment недоступний → чесний
   `blocked`-звіт). Live **managed happy-path** (`assessment available` → `completed`) не
   верифіковано: потребує запущеного assessment-сервісу + capability-snapshot (див. п. 14.4–14.5).
6. **Capability snapshot** — лише `.example`-шаблон; без виміряного `capability-snapshot.json`
   managed dispatch блокується `CAPABILITY_SNAPSHOT_MISSING` (by design). Генератор snapshot
   з gateway — за межами етапу (оператор наповнює вручну або окремою інструментацією core).

## 15. Відхилення від специфікації

- Сервіс на Windows замість лише systemd/WSL — операційне рішення під платформу користувача;
  контракт, схема, коди — без змін. Unit залишився в tree для WSL-хостів.
- Lane/alternate-мапінг у конфізі — вибір оператора (OpenCode не бачить
  `providers-registry.json` gateway); фактичні можливості — з capability snapshot, не з мапінгів.
- Premium — структурований handoff (не live-перехід), бо на free-llm gateway немає
  premium-моделей, а dispatch premium заборонено спецією.
- Схеми конфіга OpenCode: latest-схема і встановлена 1.19.5 відрізняються; ключі
  `plugin`/`agent`/`command` валідовано по встановленому binary + SDK-типах + живим завантаженням.
- Живий smoke створив тестову сесію у scratch-каталозі (не в репозиторії) і один виклик
  `free-llm/plan` (координатор); жодних записів у core-репо, жодного commit.

## 16. Відновлення конфігурації

> Ядро: видалити 3 рядки з `install/manifest.tsv` (task_assessment_http.py /
> task-assessment-http / .service) та файли `litellm/task_assessment_http.py`,
> `litellm/task-assessment-http`, `litellm/task-assessment-http.service` — core повертається
> до стану перед етапом (рушій і callback залишаються).
> OpenCode: backup `opencode.jsonc.bak-phase2` (Windows) і `opencode.json.bak-phase2` (WSL) —
> відновити `cp` + перезапуск OpenCode. Деталі розділу B — після звіту субагента.
