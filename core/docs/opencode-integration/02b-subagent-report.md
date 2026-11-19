# 02b — Stage 2 (OpenCode Adaptive Orchestration): звіт під-агента

Дата: 2026-11-16. Виконано за брифом `fl-stage2-opencode-brief.md` та специфікацією
`docs/opencode-integration/01-architecture-and-spec.md`.

Коротко: плагін `fl_orchestrate` (plain ESM JS) реалізовано, глобальний конфіг OpenCode
оновлено (plugin + 4 агенти + 2 команди), створено погоджений з spec §10 набір із 4 skills
(`fl-assessment-handoff`, `fl-planning`, `fl-implementation`, `fl-review`) — усі виявлені
живим сервером і перелічені агентом у system prompt, офлайн-тести (6 файлів, 184 перевірки)
— усі зелені, **живий end-to-end на OpenCode 1.19.5 пройшов**: `/fl-run` → агент
`fl-coordinator` → інструмент `fl_orchestrate` → чесний `blocked`-звіт (assessment
недоступний). Managed happy-path (dispatch) live **не верифіковано** — див.
«Обмеження».

## 1. Аудит середовища (факт)

| Позиція | Факт |
|---|---|
| OpenCode | 1.19.5 (npm `opencode-ai` → `opencode-windows-x64-baseline/bin/opencode.exe`) |
| Глобальний конфіг | `C:\Users\sluggard.DESKTOP-2SI02EV\.config\opencode\opencode.jsonc` (JSONC, існував; provider `free-llm` з key-файлом `~/.config/free-llm/opencode.key` вже підключено) |
| SDK | `@opencode-ai/sdk` 1.18.35 + `@opencode-ai/plugin` у `C:\Users\sluggard.DESKTOP-2SI02EV\.config\opencode\node_modules` (вже встановлені; встановлювати не доводилось) |
| Контракт завантаження плагіна | перевірено **з встановленого binary 1.19.5**: плагін має `default export { server(input, options) }`; конфіг-запис — `["<path>", {options}]`. (Latest-схема opencode.ai/config.json відрізняється від встановленої версії — джерелом правди взято binary.) |
| SDK-контракти | legacy `session.message` → `path {id, messageID}, query {directory}`; v2 `session.create/prompt/abort/diff` — підтверджено в `dist/gen` та `dist/v2` SDK |
| Assessment-door | `POST http://<gateway-host>:4100/v1/task-assessment` → 000 (no route); `:4000/v1/task-assessment` → 404. Токен (`FL_ASSESSMENT_TOKEN`) в середовищі не встановлено. |
| Git | репозиторій free-llm чистий до звіту; **жодних commit не створювало** (за вимогою) |

## 2. Файли (абсолютні шляхи)

Створено (плагін, plain ESM JS):

- `C:\Users\sluggard.DESKTOP-2SI02EV\.config\opencode\plugins\fl-orchestrate\index.js` — точка входу: `ID = "fl-orchestrate"`, default-export `{ server }`, валідація конфіга, один інструмент `fl_orchestrate` (ops `start`/`resume`), `serverAuthHeaders()` (дзеркалить `OPENCODE_SERVER_PASSWORD`), `dispose`.
- `...\fl-orchestrate\runner.js` — RunManager: run-записи `${workspaceIdentity}|${sessionID}|${rootMessageID}`; DAG stage-ів; ≤ `parallelReadStages` read-only паралельних stage; один managed writer; quality gate; technical fallback (≤ 1 підтверджена free-альтернатива на stage); premium — лише структурований handoff і стан `awaiting_premium`, dispatch premium НІКОЛИ; cancel → abort дітей; sweep завершених записів (30 хв).
- `...\fl-orchestrate\contracts.js` — envelope (start/resume), валідація конфіга, capability snapshot (свіжість, floor: `toolCall`/`contextTokens≥8192`/`outputTokens≥2048`), stage-result, `extractFinalJson` (один parse без LLM-repair), ліміти.
- `...\fl-orchestrate\assessment.js` — HTTP-клієнт до Task Assessment: ліміти (task ≤ 8000 симв., body ≤ 16 KiB + `taskTruncated`), single-flight, TTL-кеш, деградація `ASSESSMENT_UNAVAILABLE` (без LLM-замінника — лише чесний блок).
- `...\fl-orchestrate\package.json` — `type: module`, main `index.js`.

Створено (тести, офлайн; fail → non-zero exit):

- `...\fl-orchestrate\tests\test-contracts.js` — 43 перевірки
- `...\fl-orchestrate\tests\test-ruleset.js` — 28 (роли → агенти, capability floor)
- `...\fl-orchestrate\tests\test-gates.js` — 19
- `...\fl-orchestrate\tests\test-assessment.js` — 29 (fake fetch, single-flight, TTL, 16 KiB truncation)
- `...\fl-orchestrate\tests\test-run-manager.js` — 37 (DAG, parallel read stages, gate-fail → revision, fallback ≤1, premium checkpoint → resume, cancel)
- `...\fl-orchestrate\tests\test-offline-smoke.js` — 28 (завантаження плагіна проти **реальних** `@opencode-ai/plugin`+`sdk`, реєстрація інструмента, out-of-scope refusal, JSONC-валідність реального `opencode.jsonc`, наявність plugin-entry/агентів/команд)

Створено (skills, формат OpenCode, `~/.config/opencode/skills/<name>/SKILL.md` —
погоджений набір з spec §10; наявні `verify-change` і `debug-failure` перевірено на
сумісність і **використані повторно**, не дубльовані):

- `C:\Users\sluggard.DESKTOP-2SI02EV\.config\opencode\skills\fl-assessment-handoff\SKILL.md` — спільний формат: metadata, `basis`, `blockers`, premium-запит; правила (без basis → `unverified`, read-only → `blocked`, преміум — структурований запит, не імітація)
- `C:\Users\sluggard.DESKTOP-2SI02EV\.config\opencode\skills\fl-planning\SKILL.md` — selective reading (доповнення до нативного `explore`) + схема плану: goal, evidence, scope, dependencies, stages з acceptance
- `C:\Users\sluggard.DESKTOP-2SI02EV\.config\opencode\skills\fl-implementation\SKILL.md` — безпечний refactoring (мінімальний diff, збереження контрактів), перевірки з exit code, діагностика (повторне використання `debug-failure`)
- `C:\Users\sluggard.DESKTOP-2SI02EV\.config\opencode\skills\fl-review\SKILL.md` — незалежний review: 4 окремі перевірки (регресії, security, контракти, тести), verdict тільки з evidence

Progressive disclosure: короткі descriptions у frontmatter, тіло завантажується агентом
за потреби через native `skill`; skill описує інструкції, а не дублює відповідальність
плагіна (HTTP/schema/meжі — у плагіні).

Створено (конфіг-компаніон):

- `C:\Users\sluggard.DESKTOP-2SI02EV\.config\opencode\capability-snapshot.example.json` — **шаблон** capability snapshot (порожні значення). Реальний `capability-snapshot.json` має згенерувати оператор із ВІМІРЯНИХ даних gateway; без валідного snapshot managed dispatch заблоковано (чесний блок, by design).

Змінено:

- `C:\Users\sluggard.DESKTOP-2SI02EV\.config\opencode\opencode.jsonc` — додано секції `plugin`, `agent`, `command` (нижче). Жодних існуючих ключів не змінено.

Створено (ціль звіту):

- `\\wsl.localhost\Ubuntu-24.04\home\ange007\Domains\free-llm\docs\opencode-integration\02b-subagent-report.md` (цей файл)

Видалено: тимчасові debug-скрипти `tests\dbg-trunc.mjs`, `tests\dbg-run.mjs` (під час діагностики; тест-світ чистий).

## 3. Що змінено в конфізі (`opencode.jsonc`)

Додано (кінці файлу, існуючий вміст незмінний):

1. **`plugin`** — запис `["C:\\...\\plugins\\fl-orchestrate\\index.js", {…}]` з опціями:
   - `schemaVersion: 1`, `enabled: true`, `policy: "free_first"`;
   - `assessment`: `url` (placeholder `http://<gateway-host>:4100/v1/task-assessment`, перевизначається `FL_ASSESSMENT_URL`), `tokenEnv: "FL_ASSESSMENT_TOKEN"`, `mode: "heuristic"`, `timeoutMs: 8000`, `cacheTtlSec: 300`;
   - `generation`: `providerId: "free-llm"`, `lanes` (9 lane → модель: `lane, plan, code, agent, bulk, review, strong, reasoning, fast` — plain model id), `roleAlternates` (planner/architect/researcher/analyst/reporter → `reasoning, strong`; implementer → `agent, bulk`; reviewer → `strong, review`; tester → `code, review`; debugger → `reasoning`), `capabilityMaxAgeSec: 86400`, `capabilitySnapshotFile: "~/.config/opencode/capability-snapshot.json"`;
   - `limits`: `parallelReadStages: 2`, `maxStages: 8`, `maxStageAttempts: 2`, `maxQualityRevisions: 1`, `maxReassessments: 1`, `maxPremiumCheckpoints: 2`, `runTimeoutMs: 1800000`, `stageTimeoutMs: 600000`.
2. **`agent`** — 4 агенти на free-llm моделях:
   - `fl-coordinator` (primary, `free-llm/plan`, `steps: 6`) — лише інструмент `fl_orchestrate`; все інше (`task`, `write`, `edit`, `bash`, `webfetch`, `websearch`) — deny; prompt: один виклик інструмента, жодних інших дій, звіт tool-а повертати без змін;
   - `fl-planner` (subagent, `free-llm/plan`) — read-only (edit/bash deny);
   - `fl-implementer` (subagent, `free-llm/code`, `steps: 12`) — edit лише коли сесія дозволяє; bash deny;
   - `fl-reviewer` (subagent, `free-llm/review`) — read-only, `bash: "ask"`.
   У prompts усіх 4 агентів додано вказівку завантажувати відповідний skill
   (`fl-assessment-handoff` — усім; `fl-planning`/`fl-implementation`/`fl-review` —
   відповідно), з формулюванням "if available", щоб відсутність skill не ламала stage.
3. **`command`**:
   - `fl-run` (agent `fl-coordinator`) — template зберігає envelope `[FL-ORCHESTRATE v1\nop=run\nargs={{args}}\n]` без shell-expansion і наказ: один виклик `fl_orchestrate` з `op="start"`, звіт без змін;
   - `fl-resume` (agent `fl-coordinator`) — envelope `op=resume\nrun={{args}}`; виклик з `op="resume"`, `runId` = перший токен.

## 4. ФАКТИЧНІ результати тестів

Офлайн-світ (останній повний прогін, 2026-11-16):

```text
$ cd .../fl-orchestrate/tests
$ for t in test-*.js; do node $t; done
test-contracts.js:   exit=0 ok=43 fail=0
test-ruleset.js:     exit=0 ok=28 fail=0
test-gates.js:       exit=0 ok=19 fail=0
test-assessment.js:  exit=0 ok=29 fail=0
test-run-manager.js: exit=0 ok=37 fail=0
test-offline-smoke.js: exit=0 ok=28 fail=0
Разом: 184 перевірки, 0 FAIL, всі exit=0
```

Жива перевірка (ізоляція: `opencode serve --port 4123 --hostname 127.0.0.1` у тимчасовому
каталозі, реальний глобальний конфіг, потім сервер зупинено):

```text
$ GET /agent
['build','compaction','explore','fl-coordinator','fl-implementer','fl-planner','fl-reviewer','general','plan','summary','title']
$ GET /experimental/tool/ids
[... "task","webfetch","todowrite","websearch","skill","apply_patch","fl_orchestrate"]   ← інструмент зареєстровано
$ GET /command
['init','review','fl-run','fl-resume', ...]                                              ← команди зареєстровано

$ POST /session/ses_e1accb17affe8Qh1KUJlYJ39Jq/command {"command":"fl-run","arguments":"check the free-llm documentation structure and summarize it"}
→ http=200; у повідомленнях сесії: tool call {"op":"start"} | status: completed
→ звіт, який повернув агент без змін (verbatim):

FL-ORCHESTRATE run fl-mwjhonpewg - state: blocked (assessment unavailable - managed run blocked; native free path available)
mode: read | strategy: n/a
assessment: unavailable (ASSESSMENT_UNAVAILABLE)

diagnostics:
  - assessment unavailable (ASSESSMENT_UNAVAILABLE): no assessment token available (tokenEnv/tokenFile not set)

Next: native manual path - use the free agents directly (explore, fl-planner, fl-implementer, fl-reviewer) or re-run /fl-run after the assessment endpoint is available.
```

Тобто фактично перевірено вживу: конфіг приймається, плагін завантажується, інструмент
реєструється, команда `/fl-run` зберігає envelope, координатор робить **саме один**
виклик інструмента (`{"op":"start"}`), tool сам відновлює envelope з user-повідомлення,
scope-чек проходить (тільки `fl-coordinator`), і за відсутності assessment-токена —
чесний `blocked`-звіт із diagnostics і вказівкою на нативний шлях. Без dispatch, без
premium, без записів у репозиторій.

Жива перевірка skills (той самий ізоляційний сервер, другий прогін): агент `fl-planner`
(фактична free-llm/plan модель через gateway) на запит «які skills у твоєму списку»
відповів повним переліком, де присутні **всі 4 нові**:

```text
capacity, cavecrew, caveman, ..., debug-failure, ..., find-skills, ...,
fl-assessment-handoff, fl-implementation, fl-planning, fl-review,
free-llm-helper, free-llm-long-task, ..., verify-change
```

Тобто skills виявляються OpenCode, потрапляють у system prompt і доступні managed
агентам через native `skill`.

## 5. Відомі обмеження та відхилення від специфікації

1. **Managed happy-path (assessment → plan → dispatch) live не верифіковано.** Assessment-door
   недоступна з цього хоста (4100 → no route; 4000 → 404 на маршруті) і `FL_ASSESSMENT_TOKEN`
   не встановлено, тож `/fl-run` зараз завжди завершується чесним `blocked`-звітом (це
   запроектована поведінка, не помилка). Як тільки endpoint + токен з'являться — той самий
   конфіг починає диспетчеризувати, змінювати код не треба.
2. **Capability snapshot відсутній** (надаведено лише `.example`-шаблон). Без валідного
   `capability-snapshot.json` (≤ 24 h, `gatewayOrigin` matching, виміряні ліміти) managed
   dispatch додатково блокується `CAPABILITY_SNAPSHOT_MISSING` — by design, щоб не гадати
   прокоти/можливості моделей.
3. **Live-перевірка `/fl-resume` не виконана** (потребує живого assessment, щоб створити
   run, якому є що резюмувати). Покрито офлайн-тестами (test-run-manager A/D, включно з
   premium checkpoint → `awaiting_premium` → resume з результатом від користувача).
   Стан run-ів зберігається **в пам'яті** процесу сервера: рестарт OpenCode втрачає активні
   run (відновлюється лише за допомогою `/fl-resume` для живого сервера).
4. **Premium** — реалізовано як структурований handoff-блок + стан `awaiting_premium`
   (офлайн-тести проходять); живий premium-міжмоделевий перехід не тестувався, бо на
   free-llm gateway немає premium-моделей, а dispatch premium заборонено спецією.
5. **Lane/alternate мапінг** у конфізі — вибір оператора (OpenCode не має доступу до
   `providers-registry.json` gateway); джерелом фактичних прокитів і можливостей слугує
   capability snapshot, а не ці мапінги.
6. **Схеми конфіга OpenCode**: latest-схема (opencode.ai/config.json) і встановлена
   1.19.5 відрізняються; ключі `plugin`/`agent`/`command` валідовано по встановленому
   binary + SDK-типах + живим завантаженням (п. 4).
7. **Секретів у ході не було** (лише назви змінних `FL_ASSESSMENT_TOKEN`/`FL_ASSESSMENT_URL`);
   ні ключів, ні токенів у створених файлах немає; git commit не створювався.
8. Живий smoke створив одну тестову сесію в **тимчасовому** каталозі scratch (не в
   репозиторії) і спожив один невеликий виклик `free-llm/plan` (координатор). Сервер
   після перевірки зупинено; жодних запущених процесів не лишилось.

## 6. Не готове (чесно)

- Managed run від `assessment: available` до `completed` — **не демонстровано вживу**
  (п. 5.1); код цього шляху існує і покритий офлайн-тестами, але «готовність» живого
  циклу заявляти не можна, поки assessment-door не опублікована.
- Генератор capability snapshot з gateway (окремий інструмент на стороні free-llm core) —
  за межами цього завдання; поки оператор наповнює snapshot вручну.
- Session-override поведінку нативного `explore` (заборони edit/bash/task у managed
  read-only сесіях) live не перевірено (spec §10: «перевірити smoke») — плагін створює
  child-сесії з явними permission-обмеженнями, але окремого live-smoke на цей аспект не
  було.

## 7. Відновлення конфіга

Backup перед змінами: `C:\Users\sluggard.DESKTOP-2SI02EV\.config\opencode\opencode.jsonc.bak-phase2`
(існував до робіт, не чіпався). Повне відкат:

1. `copy opencode.jsonc.bak-phase2 opencode.jsonc` (у каталозі `.config\opencode\`).
2. За бажанням видалити: `plugins\fl-orchestrate\` і `skills\fl-*.SKILL.md` (4 каталоги)
   та `capability-snapshot.example.json`.
3. Перезапустити OpenCode.

Жодних даних користувача не пошкоджено: додано лише нові секції/файли; жодного
користувацького ключа, agent, command чи MCP не перекривано.
