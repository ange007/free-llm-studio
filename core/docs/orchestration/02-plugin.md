# Оркестрація агентів — сторона плагіна `fl-orchestrate`

Каталог: `agent-tools/opencode/fl-orchestrate/`. Загальна логіка — [00-architecture.md](00-architecture.md),
кроки — [05-implementation-steps.md](05-implementation-steps.md) (ID у квадратних дужках).

Плагін не змінює free-llm. Він читає картки lanes і документ Assessment, обирає band і маршрут для кожного
етапу, веде каскад, просить згоду і перевіряє результат фактичними діями OpenCode.

## 1. Поточний стан (2026-11-19)

| Що | Де | Як працює |
|---|---|---|
| Вхід | `runner.js` `_checkScopeAsync`, `contracts.js` `parsePlainMessage` | (1) **звичайне повідомлення** агентові `fl-coordinator` без envelope = `op=start`; текст користувача - завдання; режим запису визначає Assessment (`task.writes`) або прапорець `--write`; прапорці лише на початку: `--read`, `--dry` (лише план), `--write`, `--direct` (без оцінювання й плану: рівно один етап - `researcher` у читанні, `implementer` з `--write`; без питань класифікації, planner-а й розвідників; лінія за звичайним вибором маршруту ролі, band і згода без змін; після implementer-а tester і reviewer додаються як завжди; у звіті `strategy: direct (forced, no assessment)`). Агент повідомлення: `info.agent` повідомлення користувача (V1 і V2 через адаптер), інакше `info.agent`/`info.mode` відповіді; не визначено - `OUT_OF_SCOPE`. (2) `/fl-run` - лише читання, `--write` для запису. (3) `/fl-resume <run> approve\|deny <nonce>` - лише envelope. Звичайне повідомлення **ніколи** не дає resume/згоду/відмову/nonce. Якщо у сесії є активний run - відмова «a run is active: /fl-resume <id> or wait» |
| Агенти й команди | `default-config.js` `applyManagedAgentsV2`, `v2.js` | плагін володіє `fl-*` агентами і командами (`MANAGED_AGENTS`/`MANAGED_COMMANDS`). Типова модель координатора - гарантовано безкоштовна lane (`plan-free`). Лише V2 (шлях V1 `server`/`config` видалено): агенти правляться через `ctx.agent.transform` (лише наявні в реєстрі; відсутній - `AGENTS_MISSING`), команди V2 реєструються через `ctx.command.transform` |
| Ролі → агенти | `roles.js` `ROLE_AGENTS` (реекспорт з `runner.js`) | scout/explorer → `explore`; planner/architect/researcher/analyst/reporter → `fl-planner`; implementer → `fl-implementer`; reviewer/tester/debugger → `fl-reviewer`. Аналізатор на практиці видає шість ролей: researcher, planner, implementer, debugger, tester, reviewer |
| Права (bash) | `default-config.js`, `runner.js` `rulesetFor` | редагує лише implementer у `--write`; без `--write` implementer тихо стає planner. **bash:** `fl-planner` - deny; `fl-reviewer` - `ask`; implementer - нативні правила без додаткового allow і з забороненим native `question`; **allow лише tester**, і лише по одному правилу на точну команду з `testCommands` (без `*`/`?`), команди плану поза списком - `ask`; native-заборони лишаються останніми (§11.5) |
| Автоетапи | `runner.js` `_completeWritePlan` | write-run додає незалежного reviewer; **tester - за `verification` плану** (§11): команди плану виконуються з нативним exit 0, `verification.none` пропускає tester із записаною причиною, без плану і без команд tester шукає перевірки або повертає `noTestsReason` |
| Вибір маршруту | `routes.js` `normalizeRoutes`/`stageCandidates`, `runner.js` `_selectLane` | одна таблиця `roleRoutes[role]` (див. §2); порядок кандидатів у band - розділ «Нормалізація»; поріг `CAP_FLOOR` = tools, context ≥ 8192, output ≥ 2048; `required_capabilities` ⊆ `capabilities` |
| Admission | `_admitAll`, `_startBand`, `_laneProblem` | **Старт** ролі (`roleBands` без `free` = платно), не `policy` і не `model_tier`; платний Старт, що неможливий, падає на free з записаною причиною (`startFallback`); відмова admission називає справжню причину по кожному маршруту (контекст нижче мінімуму, lane не в snapshot, не зареєстрована...) |
| Повтори | `_runStageInner`, `runner.js` | до `maxStageAttempts` (2); при технічному збої - **наступний маршрут того ж band** (одразу інший запис списку, далі запасні `roleAlternates`) лише на спробі 1, не для writer/tester; однаковий збій двічі → стоп |
| Ескалація | `_nextBand` → `_requestBand` | лише вичерпання маршрутів band за якістю (2 невдачі на маршрут, наступний маршрут того ж band, стеля `limits.maxFreeRoutesPerStage`=3) і два opt-in «недоступно» (`onFreeUnavailable`, `onPaidUnavailable`); платне - через `escalation.mode` (`never`/`ask`/`auto`); premium checkpoint видалено |
| Resume | `resume`, `runner.js` | `/fl-resume <run> approve\|deny <nonce>` для згоди на платний перехід і продовження після пауз |
| Ліміти | `contracts.js` `LIMITS_DEFAULT` | parallelReadStages 2, maxStages 8, maxStageAttempts 2, maxQualityRevisions 1, maxReassessments 1, maxPaidDispatches 4, maxPaidDispatchesPerDay 8, maxChildSessionsPerRun 30 (§12), maxQuestionRounds 2, USD-стелі 0 (вимкнено), runTimeoutMs 20 хв, stageTimeoutMs 5 хв |
| Snapshot | `capabilities.js` | `GET <assessment origin>/v1/task-capabilities`, кеш `~/.config/opencode/capability-snapshot.json`, перевірка раз на 5 хв, протермінування 24 год |
| Доступ ключа | `gateway-lanes.js` | `GET <provider baseURL>/models` з generation-ключем |
| Прямі моделі | `model-routes.js` | маршрут-модель у `roleRoutes` (будь-який band; `free` - зі списку): lane `direct-route-<band>-<role>` (`-heavy` для heavy-тиру, `-<n>` для n-го запису free-списку); free - нульова ціна в каталозі OpenCode; band картки - ключ колонки. Звіти й причини відмов показують `provider/model`, не внутрішній аліас |
| Ліміти в OpenCode | `v2.js`, `gateway-lanes.js` | `limit` пишеться лише для lanes, яких **ще немає** в `provider.models` (AUD-04); реєструються lane-маршрути з `roleRoutes` |
| Модулі runner | `runner.js`, `paid-policy.js`, `handoffs.js`, `questions.js`, `verification.js`, `roles.js` | `runner.js` - автомат `RunManager`; `paid-policy.js` - гроші й ліміти лише для оркестрованих run (вибір band, згода `escalation.mode` never/ask/auto, ліміти платних сесій і USD-стелі, лічильники за день, облік вартості й кешу; чисті функції, без глобального перехоплення); `handoffs.js` - тексти передач дочірнім етапам (`DIALOG_SKILL_RULE`, `stageContractRule`, блоки логів/посилань/навичок, `_handoff`); `questions.js` - раунди питань і відповідей; `verification.js` - перевірка за планом, `commandCovers`; `roles.js` - таблиці ролей; `guards.js` - захисти якості (§12). Методи `handoffs/questions/verification/guards` підключаються до `RunManager.prototype` |
| Вхід плагіна | `index.js`, `v2.js` | `index.js` - лише модуль V2 `{ id, setup }` (`Plugin.define(V2Plugin)`); уся логіка - у `v2.js` |
| Сховище run | `run-store.js` | `VERSION = 2` (читає 1 і 2); `safeValue` викидає секретні ключі |
| GUI | `gui.tsx`, `gui-profile.js` | «Платні моделі», на роль: впорядкований **список** безкоштовних маршрутів (lane або пряма модель; додати/прибрати/вгору/вниз), Старт, «Підписка» і «Баланс» (+ «Складні задачі»); рядки лише для шести ролей аналізатора (інші - лише якщо вже мають маршрути, з приміткою); ліміти; довідка (EN+UK) викладає правило з 00 §5 |

## 2. Конфігурація маршрутів

Ключі генерації додаються в **обидві** allowlist: `GENERATION_KEYS` (`contracts.js`) і профіль GUI (`settings.js`), з
валідацією в `validateConfig`. Невідомі ключі - помилка (fail-closed). Старі ключі маршрутизації (`roleLanes`,
`paidRoleLanes`, `roleModels`, `providerBands`, `coordinatorLane`, `smallLane`, `laneVariants`, `variantByDifficulty`,
`difficultyLanes`) **приймаються** як вхід міграції, але не читаються під час роботи.

```js
generation: {
  roleBands: {               // які band дозволені ролі; за замовчуванням усі три; без "free" = Старт «Одразу платна»
    implementer: ["free", "included", "priced"],
  },
  roleRoutes: {              // ОДНА таблиця маршрутів на роль
    implementer: {
      free: [{ lane: "code-free" }, { providerID: "<p>", modelID: "<free-m>", variant: "low" }],   // впорядкований СПИСОК
      included: { providerID: "<p>", modelID: "<m>", variant: "high" },                            // маршрут...
      priced: { default: { lane: "plan-paid" }, heavy: { providerID: "<p>", modelID: "<big>" } },  // ...або { default, heavy? }
    },
  },
  roleAlternates: { implementer: ["agent"] },   // запасні маршрути того ж band для технічних збоїв
  escalation: {
    mode: "ask",             // never | ask | auto (manual видалено: мігрує в ask)
    independence: "heads",   // context | heads | strict
    strictRiskAtLeast: 4,    // strict лише для етапів із risk >= цього
    onFreeUnavailable: "wait",   // wait | subscription
    onPaidUnavailable: "wait",   // wait | next_band
  },
},
limits: {
  maxPaidDispatchesPerDay: 8,  // спільний ліміт усіх runs за добу (у сесіях), 0 = платне вимкнено
}
```

**Нормалізація.** Одна чиста функція `normalizeRoutes(config, { cards })` читає **лише** `roleRoutes` (і `roleAlternates`) і дає
`{role: {free: [...], included: [...], priced: [...], alternates: [...], tiers}}`. Порядок кандидатів для етапу в band
(`stageCandidates`):

1. маршрути band: `free` - список за порядком; `included`/`priced` - запис колонки з тиром за `stage.difficulty` (heavy: `heavy`, потім `default`;
   інакше `default`, потім `heavy` як запасний; відсутня складність = normal);
2. `recommended_lane` від core - лише коли в ролі **немає жодного** маршруту в цьому band (free і застарілий «premium»), перекладена на
   варіант (`code` → `code-free`, якщо картка `code-free` існує; інакше база, лише якщо її `band == "free"`);
3. `roleAlternates`;
4. capability-пошук по картках того самого band [P2-7] (лише коли названі кандидати не пройшли вимоги).

У free band кожна базова lane, чия картка не free, а картка `<lane>-free` існує, замінюється на варіант (`+free_variant`).
Складність **не** змінює порядок free band: таблиць «легка/складна lane» (`DEFAULT_DIFFICULTY_LANES`, `difficultyLanes`) та
локального правила складності з `analysis` більше немає; без `stage.difficulty` етап - normal. Runner читає **лише** результат
нормалізації. Звіти називають маршрут `provider/model` (`runner.js` `_routeName`). Збережений профіль користувача не
переписується, поки користувач сам не натисне Save.

**Міграція.** `route-migration.js` `migrateLegacyRoutes` (чиста, ідемпотентна) викликається завантажувачем конфігу
(`normalizeLegacyConfig` у `mergeSettingsProfile`) і сторінкою Settings; відповідність ключів - 00 §5 п.4. `paidRoleLanes` потребує
карток lane, щоб обрати колонку, тому лишається «в очікуванні» до `normalizeRoutes` / відповіді RPC `get`, де картки відомі.
`providerBands` приймається й ігнорується з одноразовою приміткою. Тести: `tests/test-route-migration.js`.

## 2а. Settings: два платні стовпці, Старт, Ліміти, `onPaidUnavailable`

- **Два платні стовпці на роль.** Замість одного «premium model»: «Підписка» (`roleRoutes[role].included`) і
  «Баланс» (`roleRoutes[role].priced`). Кожен — пряма модель OpenCode (будь-який провайдер, плюс «Reasoning»-варіант)
  або lane шлюзу. **Стовпець визначає band**: для прямого маршруту band береться з ключа (`model-routes.js` кладе його в
  картку lane `direct-route-<band>-<role>`). Порожній стовпець видаляє маршрут (`null` у профілі).
- **Безкоштовні маршрути - впорядкований список.** Рядок ролі в GUI: список записів (lane шлюзу з band `free` або безкоштовна
  пряма модель, для моделі - «Reasoning»), кнопки «Вгору», «Вниз», «Прибрати» і вибір «Додати безкоштовний маршрут». Пишеться
  весь список `roleRoutes[role].free`, лише коли він змінився; спорожнений список пишеться як `[]` (явно порожній, щоб
  застарілий маршрут з опцій проєкту не повернувся).
- **Рівні складності платного маршруту.** `roleRoutes[role][band]` — або один маршрут (для всіх задач, як раніше),
  або `{ default, heavy? }` (`default` обов'язковий; кожен елемент — модель або `{lane}`). Складний етап
  (`stage.difficulty` = heavy від Assessment; відсутня складність = normal, локального правила з `analysis` немає) бере
  `heavy`, інші етапи (легкі теж) — `default`; другий маршрут лишається запасним у тому ж band після обраного (технічний збій →
  перехід у межах band). Рівня `light` для платних маршрутів немає (валідація його відхиляє); безкоштовний band складності не
  знає - там порядок списку. `model-routes.js` реєструє `direct-route-<band>-<role>-heavy`.
  GUI: у кожному платному стовпці «Звичайні задачі» (= `default`) і необов'язковий «Складні задачі» (порожнє = модель
  для звичайних); лише «Звичайні» зберігаються як одиночний маршрут (сумісність).
- **Рівень деталізації плану.** Handoff planner/architect отримує інструкцію за складністю етапу: звичайний — кроки й
  критерії прийняття, уражені файли й тести; складний — ще ризики, розглянуті альтернативи й порядок відкоту (у
  наявних полях `StageResult`, схема не змінена). Легкого тексту немає: ці ролі не бувають light.
  `generation.planDetailByDifficulty: false` вимикає (типово true).
- **Міграція.** Старі ключі переходять у `roleRoutes` одноразово при завантаженні конфігу (00 §5 п.4); профіль GUI при Save
  записується вже без них. GUI показує ефективні (мігровані) значення, тож «Підписка»/«Баланс» і список безкоштовних
  відображають і колишні `roleModels`/`paidRoleLanes`/`roleLanes`. Ролі, яких аналізатор не видає (architect, analyst, scout,
  reporter), у GUI з'являються лише коли для них уже є маршрути.
- **«Старт» на роль.** «Спершу безкоштовні» (`roleBands` немає або містить `free`) / «Одразу платна»
  (`["included","priced"]`; збережений `["included"]` теж показується так). Пишеться `["included","priced"]` лише
  якщо користувач щось змінив у цій ролі; повернення до «Спершу безкоштовні» прибирає роль із `roleBands`.
- **Секція «Ліміти».** Платних сесій на запуск (ціле 0..8) і на добу (0..100): `0` вимикає платні моделі. USD на запуск
  і на добу (0..100000): `0` = без обмеження. Валідація збігається з `validateConfig`; пишуться лише змінені значення.
- **`generation.escalation.onPaidUnavailable`** `"wait"` (типово) | `"next_band"`; GUI: «Коли підписка недоступна:
  Чекати / Перейти на баланс». Лише коли ПОТОЧНИЙ band — `included` і етап впав із класом `unavailable` (429, квота,
  збій провайдера), а наступний дозволений band (`priced`) має допустимий маршрут: етап переходить туди через
  звичайний шлюз (`escalation.mode`: auto — одразу, ask — запит згоди, never як завжди; ліміти й стелі
  діють). Причина «subscription unavailable → balance» — у diagnostics, помилках етапу й запиті згоди. З `free` у
  платний band — ніколи. З `wait` поведінка без змін. Профіль GUI замінює `escalation` і `roleBands` цілим
  (`settings.js`), тому Save переносить ефективні ключі поруч зі зміненим.
- **`generation.escalation.onFreeUnavailable`** `"wait"` (типово) | `"subscription"`; GUI: «Коли безкоштовні недоступні:
  Чекати / Перейти на підписку». Лише коли ПОТОЧНИЙ band — `free`, етап впав із класом `unavailable` (не якість, не
  переповнення контексту, не auth), роль дозволяє `included` і для неї є маршрут `included` (тир за складністю етапу).
  Спершу інший допустимий free-маршрут (alternate) — підписку не палимо, поки є free-ємність; якщо кожен free-маршрут
  віддав Retry-After коротший за `FREE_SHORT_RETRY_AFTER_MS` (20 с, `runner.js`), етап чекає. Інакше — перехід у
  `included` через звичайний шлюз (`_nextBand(..., "included")` → `_requestBand`: auto — одразу, ask — запит згоди
  з причиною «free lanes unavailable → subscription», never/ліміти/стелі/нема маршруту — стара поведінка). У `priced`
  напряму — ніколи; з `included` далі діє `onPaidUnavailable`. Тести: test-scenarios 18a-l, test-contracts, test-gui-profile.

## 3. Band маршруту

`laneBand(card)` [P1-2]:
- є `card.band` → його значення;
- немає (старий сервер): `priceClass` `free` → `free`; `premium` → `priced` (консервативно); інше → не
  придатна.
- `mixed`, `unknown` → не придатна для **жодного** band.

Пряма модель: band - це ключ колонки `roleRoutes` (`free` / `included` / `priced`); для `free` додатково нульова ціна в каталозі OpenCode.

## 4. Admission і каскад [P1-5]

Одна таблиця пріоритету — [00-architecture.md](00-architecture.md) §5. Псевдокод:

```
startBand(stage):
  if "free" in roleBands[role] (or roleBands absent): return free       // Старт «Спершу безкоштовні»
  paid = (roleBands[role] ∩ {included, priced}) якщо escalation.mode != never, інакше ∅
  if paid is empty: return free + fallback("paid models never / role allows no paid band")
  return first(paid)                                                    // Старт «Одразу платна»; далі enterBand

enterBand(stage, band):
  if band != "free" and not stage.approvedBands.includes(band):
      switch escalation.mode:
        ask    -> openEscalation(stage, band); return WAIT          // §5; ліміт резервується лише після згоди
        never  -> blocked(stage); return NO_ROUTE                   // paidAllowed(config) = false; сюди не доходить
        auto   -> pass
  if band != "free" and not reservePaid(run):                       // maxPaidDispatches + maxPaidDispatchesPerDay
      blocked(stage, "paid limit"); return NO_ROUTE
  route = firstAdmissible(normalizeRoutes[role][band], stage)        // CAP_FLOOR, capabilities, доступ ключа
  if not route: return NO_ROUTE

runStage(stage):
  band = startBand(stage)
  loop:
    r = enterBand(stage, band)
    if r is WAIT: return                                   // чекаємо згоди
    if r is NO_ROUTE: blocked("no route in band"); return  // НЕ переходимо в дорожчий band
    outcome = dispatch(stage, route)
    classify(outcome):                       // класи з SPIKE P1-1
      technical      -> наступний маршрут того ж band (один раз на етап); інакше blocked
      unavailable    -> чекати в межах deadline (Retry-After) або blocked; НІКОЛИ не наступний band
      auth           -> blocked (без повторів)
      context_overflow -> route того ж band із більшим contextTokens (якщо є), інакше blocked
      invalid_output -> qualityFailures[band]++
      quality_fail   -> qualityFailures[band]++
      pass           -> done
    if qualityFailures[band] == 1: одна ревізія в тому ж band
    if qualityFailures[band] >= 2: band = nextBand(allowed, band) or blocked("bands exhausted")
```

Уточнення:
- **Відсутність маршруту в band не є причиною перейти в дорожчий band.** Лише провал якості.
- **Провали якості — на маршрут** (`_nextQualityRoute`): після 2 провалів маршруту етап бере наступний допустимий маршрут ТОГО Ж band (`stage.routesTried[band]`, лічильник `qualityFailures[band]` скидається), поки спробовано менше `limits.maxFreeRoutesPerStage` (за замовчуванням 3, 1..8); далі — наступний band через звичайний шлюз. `stage.routeFailures` і `run.diagnostics` називають маршрут, що провалився, причину і чому етап пішов вгору.
- **Провал рев'ю = провал автора** (NEW-11): critical finding рев'юера → ревізія implementer у його band,
  далі рев'ю повторюється на новому diff. Лічильники `qualityFailures` — на етап.
- **Ескалація writer** (AUD-27): нова спроба в дорожчому band — це ревізія на поточному дереві; prompt
  містить фактичний diff, findings і дозвіл переписати змінені файли. Перед нею — звірка diff і
  підтверджена зупинка попередньої дитини (наявна логіка `_unconfirmed`).
- Технічна помилка writer, як і зараз, не повторюється автоматично.

### Класи помилок дочірньої сесії (SPIKE P1-1)

Джерело: типи `AssistantMessage.error` у `@opencode-ai/sdk` 1.18.35 (`dist/gen/types.gen.d.ts` — V1,
`dist/v2/gen/types.gen.d.ts` — V2) і `@opencode/schema` (`dist/v1/session.d.ts`) для Desktop 2.3.
Функція: `classifyChildError(error)` у `errors.js`; у runner її буде підключено в P1-5 (`runner.js` тут не змінюється).

| Помилка OpenCode | V1 | V2 | Клас |
|---|---|---|---|
| `MessageAbortedError` | так | так | `aborted` |
| `ProviderAuthError` | так | так | `auth` |
| `APIError`, `statusCode` 401/403 | так | так | `auth` |
| `APIError`, `statusCode` 429/503/529 або слова rate limit / quota / usage limit | так | так | `unavailable` |
| `ContextOverflowError` | немає | так | `context_overflow` |
| `APIError` зі словами `context_length_exceeded`, `maximum context length`, `ContextWindowExceeded` у `message`/`responseBody` | так | так | `context_overflow` |
| `MessageOutputLengthError` | так | так | `output_limit` |
| `APIError` 5xx (крім 503/529), `UnknownError`, `StructuredOutputError`, `ContentFilterError`, невідоме/порожнє | так | так (останні два лише V2) | `technical` |

Що SDK не розрізняють:
- **429 і квота.** Окремого типу немає: обидва — `APIError` зі `statusCode` 429 (або 402) і текстом у
  `message`/`responseBody`. Обидва йдуть у `unavailable`; відрізнити «зачекати» від «квота вичерпана» можна
  лише за словами або `responseHeaders` (`retry-after`).
- **Переповнення контексту у V1** не має власної помилки: це `APIError` (зазвичай 400/413), тому
  розпізнається лише за словами. У V2 є `ContextOverflowError`, але провайдерські обгортки можуть віддати і
  звичайний `APIError`, тож слова перевіряються й там.
- **Мережеві збої/збої провайдера без відповіді** не мають окремого імені: `APIError` без `statusCode` або
  `UnknownError` → `technical`.
- `MessageOutputLengthError` має порожній `data`: ні ліміт, ні обсяг невідомі.
- Порядок правил: abort → імена (`ProviderAuthError`, `ContextOverflowError`, `MessageOutputLengthError`) →
  401/403 → 429/503/529 і слова rate/quota → слова context → `technical`.

## 5. Стан `awaiting_escalation` [P1-6]

| Аспект | Правило |
|---|---|
| Вхід | `openEscalation(stage, band)`: `stage.escalation = {nonce, fromBand, toBand, reason, route, openedAt}`, `run.state = "awaiting_escalation"` |
| Годинник run | пауза: `run.pausedMs += now - openedAt` при виході; перевірка deadline = `now - startedAt - pausedMs > runTimeoutMs` (зараз `runner.js:788` без паузи — NEW-04) |
| Writer-lock | звільняється (`_releaseWriter`, `runner.js:1493`) лише коли дитина підтверджено зупинена; новий стан додати поруч з `awaiting_premium` |
| Recover | `recover` (`runner.js:524`) обробляє стан як `awaiting_premium`: run чекає, нічого не запускає |
| Згода | лише (а) envelope повідомлення користувача `/fl-resume <runId> approve <nonce>` / `deny <nonce>` (`parseEnvelope`, `runner.js:573-586`) або (б) GUI RPC. **Ніколи** з аргументів tool, якими керує LLM-координатор (NEW-05) |
| Nonce | одне погодження = один перехід (stage + band); повторне/чуже — відмова |
| Після approve | перевзяти writer-lock, звірити diff і workspace fingerprint, оновити snapshot карток (NEW-13), перевірити ліміти, запустити |
| Deny | етап `blocked` з причиною «користувач відмовив»; залежні етапи не стартують; незалежні free-етапи продовжуються |
| GUI | картка запиту: етап, роль, причина, з якого в який band, маршрут/модель, кнопки «Дозволити»/«Відмовити» |

## 5а. Стан `awaiting_answer`: питання з відповідями, `questions.mode`, `generation.stageSkills`

- **Стан.** `awaiting_answer` — нетермінальний, годинник на паузі (як `awaiting_escalation`), recover і /fl-resume його знають.
  Run несе `questions: [{id, question, header (<=30), options: [{label, description}], recommended, source}]`
  (`source`: `assessment` | `planner`), `questionRounds`, `answers`, `answeredCalls` (усе в `RUN_FIELDS`).
- **Звідки питання.** (1) Assessment `missing_information` з `blocking: true` (раніше термінальний `blocked`; `--dry` і
  документ без придатних питань лишаються `blocked`). Необов'язкові `options`/`recommended` беруться з документа.
  (2) Planner: необов'язковий `StageResult.questions` (та сама форма, валідація в `validateStageResult`); етап
  повертається в `pending` і після відповідей виконується знову з відповідями в handoff.
- **Ліміт.** `limits.maxQuestionRounds` (типово 2 на run). Далі й у режимі `recommended` питань немає: береться
  рекомендований варіант як припущення; без варіантів — «proceed with the task as written; most conservative reading».
- **Звіт.** Для `awaiting_answer` містить рядок `AWAITING_ANSWER` і JSON `questions` для native-інструмента `question`
  (рекомендований варіант першим, з « (Recommended)»). Координатор викликає `question` один раз, потім
  `fl_orchestrate` з `op="answer"` і `runId`. Дозволи `question` для координатора: `tools.question: true` (V1),
  allow-правило (V2).
- **`op="answer"`.** Відповіді **не** беруться з аргументів tool. Плагін читає завершену tool-part `question` у
  поточній сесії (`part.tool === "question"`, `state.status === "completed"`, `state.input.questions` має збігатися з
  відкритими; відповіді — `state.metadata.answers` (`string[][]`, за порядком питань), запасно — розбір тексту
  `state.content`/`state.output`). Використаний `callID` не береться вдруге. Приймається лише виклик, створений **після** відкриття поточного раунду (`run.roundOpenedAt`, час tool-part/повідомлення; без часу потрібен маркер `[fl <id>.<раунд>]`, який звіт дописує до тексту кожного питання): однакові питання з попереднього run чи раунду ігноруються. Відхилене питання (`status: "error"`)
  = немає відповіді: run лишається в `awaiting_answer`, звіт каже відповісти звичайним повідомленням.
- **Питання класифікації (`task.needs_input`).** Їх **ніколи не припускають** — навіть у `questions.mode: recommended` (`recommended` лише підказка і ніколи не відповідь користувача). Кожне поле (`kind`, `writes`, `difficulty`) читається з власної відповіді: точна мітка варіанта, далі вільний текст (EN+UK, заперечення: «нічого не міняй», `read only` → `writes:false`). Нечитабельне не вгадується: run лишається `awaiting_answer` і перепитує лише ці питання (до 3 перепитувань); пара `kind`/`writes` перевіряється локально, суперечність перепитується з назвою конфлікту (так само 400 дверей на класифікацію). Прочитані значення лежать у `run.classificationPartial`.
- **Запасний шлях.** Звичайне повідомлення користувача, поки run у `awaiting_answer`, — і є відповідь (вільний текст для
  всіх відкритих питань; `/fl-run` у цей час — `RUN_CONFLICT`). Відповідь **ніколи** не схвалює і не відхиляє платне:
  «approve <nonce>» у відповіді — лише текст (згода — тільки `/fl-resume … approve|deny <nonce>` або GUI).
- **`questions.mode`** `ask` (типово) | `recommended`. У `recommended` run не чекає: кожне питання отримує рекомендований
  варіант (джерело `assumption`), відповіді користувача мають джерело `user`. Handoff implementer/planner:
  «Confirmed by the user:» і «Assumptions (not confirmed by the user):»; reviewer отримує блок «These assumptions were taken
  without the user…» (припущення можна оскаржувати знахідкою), відповіді користувача лишаються вимогами. Звіт run
  перелічує припущення. GUI: вибір «Питання: Питати мене / Брати рекомендований варіант», пишеться лише коли змінено.
- **`generation.stageSkills`** `{ <роль>: [skill, ...] }` (ролі з `ALLOWED.roles`, імена `^[a-z0-9][a-z0-9:_-]{0,63}$`,
  типово `{}`). `rulesetFor`: `skill` deny, далі allow для кожної навички ролі, далі native-заборони (вони перемагають).
  Handoff: «Load these skills first, and no others: …» замість «Skill loading is disabled…». GUI: секція «Навички для
  етапів» (planner, implementer, reviewer, tester), пишеться лише коли змінено.

### Навички-діалоги в етапах (2026-11-19)

Етап будь-якої ролі, що повертає `StageResult.questions` (або `status: "needs_input"`, лише разом із питаннями),
переводить run у `awaiting_answer`. Після відповідей (інструмент `question` або звичайне повідомлення) плагін шле їх
**наступним user-повідомленням у ту саму дочірню сесію** (`session.prompt` на `stage.dialog.childID`; V2-адаптер має
`session.get` для перевірки, що сесія є) і далі чекає StageResult як звичайно. Старий шлях (новий child, відповіді в
handoff) лишився запасним, лише коли хост каже 404/not found для child. Токени/вартість продовження не рахуються двічі
(`stage.messagesSeen`); платне продовження резервується як звичайна платна відправка. Відповіді нічого платного не
схвалюють, беруться з tool-part, не з аргументів моделі.

- Раунди: `limits.maxQuestionRounds` (2, на run) для етапів без навичок; для ролі з `stageSkills` - окремо на етап,
  `limits.maxSkillQuestionRounds` (6, 0..12). Вичерпано в `questions.mode: ask` - етап/ run `blocked` з ясним звітом,
  нічого не припускається (виняток: старий planner зі статусом `pass` + питання без навичок - припущення, як раніше).
  У `recommended` рекомендовані варіанти йдуть у ту саму сесію як припущення. Остання відповідь каже моделі, що раунд
  останній.
- Handoff етапу з навичками додає правило: «You cannot talk to the user directly in this stage…» (питання в
  `StageResult.questions`, 2-4 варіанти, один recommended, `needs_input`, не більше 3 питань на раунд). Погодження
  дизайну - теж питання з варіантами («Yes» / «Change: …»). Валідація: `questions` обмежені й перевіряються для всіх
  ролей; `needs_input` без питань відхиляється; поля плану/`changedPaths` для `needs_input` ще не потрібні.
- GUI («Навички для етапів»): чипи вибраних навичок (×), кнопка «+ додати навичку» → пошуковий `ctx.dialogs.select`
  зі списку, який дає сам OpenCode (`client.skill.list`: id = назва теки, опис із SKILL.md); вільний id дозволений, а
  невідомий хосту позначається попередженням. Імпорту з плагінів Claude Code немає: щоб користуватись будь-якою
  навичкою, покладіть її теку в одну з тек навичок OpenCode (`~/.config/opencode/skills`, `~/.claude/skills`,
  `~/.agents/skills`, `.opencode/skills` проєкту тощо).

## 6. Сховище run v2 [P1-4]

- `VERSION = 2`. `load()` приймає 1 і 2: v1 мігрується в пам'яті (band етапу: `priceClass free` → `free`,
  `premium` → `priced`; нових лічильників немає → 0). Запис — завжди v2.
- `safeValue` (`run-store.js:29`): замість підрядка `token` — точні імена секретів (`token`, `apiKey`,
  `api_key`, `authorization`, `password`, `secret`, `accessToken`, `refreshToken`, `bearer`), щоб
  `contextTokens`/`outputTokens` зберігалися.
- `RUN_FIELDS` (`run-store.js:12-16`) — додати `pausedMs` і нові поля етапу.

## 7. Реєстрація lanes в OpenCode [P2-9]

- Реєструвати **лише lanes з карток** (не public names), доступні ключу: для `-free`/`-paid` варіантів і
  базових lanes з `band == free`.
- Для кожної: `limit.context = contextTokens` (гарантований мінімум), `limit.output = outputTokens`,
  `tool_call`, `modalities.input` з `image`, якщо `vision`, `reasoning`, якщо `advanced_reasoning`.
- Lane вже оголошена в `provider.models` без `limit` → дописати `limit`; **явні значення користувача не
  перетирати**. Lane з лімітами нижче `CAP_FLOOR` не реєструвати для managed (NEW-15).
- Однаково в V1 (`index.js` hook `config`) і V2 (`v2.js` editor).

## 8. Незалежність рев'ю [P2-8]

- На dispatch кожного етапу зберігати `stage.routeFamilies` (з `card.families`; для прямої моделі —
  нормалізований `modelID`: нижній регістр, без префікса провайдера, без суфіксів `:free`/`-free`).
- `heads`: `families[0]` рецензента ≠ `families[0]` будь-якого автора run → інакше інша free lane →
  інакше рев'ю як є + `unverified: ["same_model_fresh_context"]`.
- `strict` (етапи з risk ≥ `strictRiskAtLeast`): перетин усіх сімей порожній → інакше інша lane →
  наступний band через `escalation.mode` → `blocked`.
- Невідомі сім'ї → `unverified`, не блок (крім `strict`).

## 9. Інше

- **Хвіст логів [P1-8]:** у handoff від tester — команда, exit code, останні ≤ 4 KiB виводу нативного
  shell tool, посилання на повний вивід.
- **Правила для агентів [P1-9]:** короткі vendor-neutral правила band/ескалації — у prompts агентів
  `default-config.js`, не в корінному `AGENTS.md`.
- **Text-only етапи [P2-10]:** окремий поріг для ролей без tools (reporter, підсумки): `toolCall` не
  вимагається, тож `fast-free` стає допустимою.
- **GUI [P0-1, P1-6, P2-12]:** політики маршрутизації немає (видалена 2026-11-19); «Платні моделі» записується лише якщо користувач його змінив;
  налаштування escalation; список lanes із band, контекстом/виводом, vision, сім'ями й basis.
- **Облік кешу промптів:** на кожен етап рахуються input/output/reasoning/cache read/write токени й cost з
  assistant-повідомлень child-сесії (`stage.usage`, поле `cache` у журналі); частка кешу = cacheRead / (input +
  cacheRead); економія в USD — лише коли каталог моделей знає ціни input і cache read (інакше «n/a»); звіт run має
  рядок на етап і підсумок, без даних — «no usage data».

## 10. Правила безпеки P0 (2026-11-19, після огляду Opus + Fable)

1. **Суворіші налаштування діють одразу.** `RunManager.applyRestrictive(latest)`: «Платні моделі» вужчі (auto → ask → never), нижчі
   `maxPaidDispatches` / `maxPaidDispatchesPerDay`, увімкнені/нижчі USD-стелі, вужчі платні `roleBands` — застосовуються до
   живого менеджера до наступного дочірнього запуску: V2 `save` штовхає їх у менеджер, а `liveSettings` (V1 і V2) перечитує
   профіль перед платним резервуванням, згодою й допуском. М'якші зміни — з наступного run (`pendingConfig`). Запущені діти
   не переривалися; примітка йде в діагностику активних run.
2. **Режим оцінки і звичайне повідомлення.** `assessment.mode` типово `model` (`ALLOWED.assessmentModes`: heuristic | auto | model).
   Звичайне повідомлення: запис лише при `task.writes === true` або `--write`; `/fl-run` без змін. `503 CLASSIFIER_UNAVAILABLE` →
   чітка зупинка без евристики. Питання класифікації (`task.needs_input`: вид / чи змінювати файли / складність) ідуть через
   `awaiting_answer`; відповіді → `context.classification` (`classificationFromAnswers`), повторний виклик дверей
   (`runner.js` `_reassess`, ліміт `maxReassessments`). Плейсхолдер `await-classification` не виконується. `context.project` —
   `project-facts.js`.
3. **Платний Старт не тупик.** Старт «Одразу платна», якщо платне неможливе (Never, ліміти/стелі, немає маршруту, підписка
   недоступна), → free-маршрут ролі з причиною у звіті; reviewer — «not independently reviewed (paid reviewer unavailable:
   <причина>)». Текст називає справжню причину.
4. **Семантика лімітів.** `included` і `priced` рахуються в сесійних лімітах; USD-стелі лише для `priced`. Підказки GUI (EN+UK) оновлено.
5. **Координатор лише на безкоштовній lane.** Типово `<providerId>/plan-free` (інакше перша free-картка з tool calls, `defaultCoordinatorLane`);
   під час запуску перевіряється модель координатора: не free → ПОПЕРЕДЖЕННЯ у звіті; при Never → відмова `COORDINATOR_NOT_FREE`.
6. **V2: агенти й команди.** Відсутній `fl-*` агент у реєстрі 2.x (плагін не може його створити без моделі) — чітка помилка
   `AGENTS_MISSING` (лог + результат інструмента, run не стартує) з готовим фрагментом для `opencode.jsonc`. `/fl-run` і
   `/fl-resume` реєструються через `ctx.command.transform` (`execute` підставляє `{{args}}` у шаблон і шле його в сесію); сесійним
   агентом має бути `fl-coordinator` (API 2.x не дозволяє команді вибрати агента).
7. **Короткий Retry-After.** Після одного короткого очікування повторне «unavailable» на тому самому free-маршруті рахується як
   «free unavailable» і йде за `onFreeUnavailable` (інший free → підписка, якщо ввімкнено), а не вічним очікуванням.
8. **Видалено `policy` і `manual`.** Міграція при завантаженні (`normalizeLegacyConfig`): `policy: free_only` → `escalation.mode: never`,
   інші значення — ігнор з одноразовою приміткою; `mode: manual` → `ask`; `limits.maxPremiumCheckpoints` відкинуто. Premium checkpoint
   (`awaiting_premium`, StageResult через `/fl-resume`) прибрано; `/fl-resume approve|deny` і продовження лишились. `premium_required` /
   `premium_preferred` з Assessment платне не стартують. Збережений старий run у `awaiting_premium` закривається як `blocked`.

## 11. Верифікація за планом (2026-11-19)

1. **Поле `verification`** у StageResult planner (і implementer, якщо planner-а немає або він його не дав):
   `{ commands: [{command, purpose}], testsToAdd: [відносні шляхи], none?: {reason} }` (`contracts.js` `validateVerification`:
   до 8 команд, до 12 тестів, команда в один рядок ≤ 512 символів, шляхи лише відносні, `none` виключає `commands`, без `none`
   потрібна хоча б одна команда). Поле необов'язкове для валідації; його відсутність = «план нічого не сказав».
2. **Підказки.** `project-facts.js` `discoverTestHints`: `package.json` scripts (`test`, `test:*`, `lint`; менеджер за lock-файлом),
   pytest/tox, `Makefile` `test*`/`check*`, `go test ./...`, `cargo test`. Лише підказки в handoff planner/implementer; рішення за
   моделлю, на core нічого не йде. Правило власника: тести пишуться, коли це можливо; `none` лише з реальною причиною.
3. **Хід run.** Implementer пише/оновлює `testsToAdd` разом зі змінами. Tester запускає команди плану (можна й додаткові); gate вимагає
   нативний exit 0 для КОЖНОЇ команди плану (точна команда плану; далі лише кінцеві перенаправлення `2>&1`, `> файл`, `>> файл`: без `|`, `;`, `&&`, `||` і зайвих аргументів - `commandCovers`, одне правило для gate tester і пропуску рев'ю). `verification.none` → етап
   tester **пропускається** із записаною причиною (рядок звіту `tests skipped: ...`), run не падає, reviewer обов'язковий, а його
   handoff просить оцінити причину; пропуск рев'ю тривіальної зміни недоступний. Tester, якого assessment не задав, додається для
   write-run і бере команди з плану під час виконання; якщо ні assessment, ні план нічого не сказали, він шукає й запускає або
   повертає `status: pass`, `tests: []`, `noTestsReason` (ніколи не fail лише через «тестів нема»; запис у `unverified`).
4. **Анти-самосертифікація.** Якщо тести назвав сам implementer (прямий run), reviewer перевіряє, що вони справді перевіряють зміну.
5. **`testCommands` — точний allowlist.** Для tester у `rulesetFor` додається по одному allow-правилу `bash` на кожну команду
   (без `*`/`?`), до native-заборон, що лишаються останніми. Команди плану поза списком — «ask». Ніхто, крім tester, allow не отримує;
   write implementer: bash без додаткового allow, native `question` заборонено (питання йдуть через координатора).
   Пропуск рев'ю тривіальної зміни спирається на команди **planner-а** (не самообрані команди implementer-а) з нативним exit 0, а не на `testCommands`.
   GUI (2026-11-20): сторінка налаштувань показує поточні `testCommands` і знайдені в проєкті команди (`discoverTestHints`: package.json, pytest, Makefile, go.mod, Cargo.toml) як **пропозиції** з кнопкою «+ додати» (один клік додає й зберігає); нічого не вмикається саме. У профіль (`fl-orchestrate-settings.json`) пишеться повний увімкнений список (список профілю замінює список з опцій плагіна), лише те, що користувач додав.
6. **Vision.** `model-routes.js` `acceptsImageInput`: якщо каталог хоста каже, що модель приймає зображення (`capabilities.input.image`,
   `modalities.input` чи `capabilities.input` зі значенням `image`), lane прямої моделі отримує `vision`. Картки шлюзових lane без змін.

## 12. Захисти якості (2026-11-20)

Модуль `guards.js` (методи на `RunManager.prototype`, як `handoffs.js`). Усе безкоштовне й обмежене; жодного shell у плагіні: команди виконує tester, захист читає його нативні результати.

| Що | Налаштування (типово) | Як працює |
|---|---|---|
| **Захист від зациклення** | `limits.maxChildSessionsPerRun` (30, 1..200) | Підпис спроби = статус + хеш `changedPaths` + команда й хвіст виводу, що впали (тривалості й часові мітки маскуються). Два однакові підписи поспіль → не повторювати так само: `_qualityFailure` / `_reviseLoop` вважають бюджет band вичерпаним і йдуть звичайним каскадом (наступний маршрут band, далі наступний band через шлюз), а без нього етап `blocked` зі звітом «no progress: two consecutive attempts…». Загальна стеля дочірніх сесій на run (спроби, ревізії, critic, recut): далі нічого не запускається, етап `blocked` («child session cap reached»). Лічильник `run.childSessions` зберігається |
| **Pre-check перед reviewer** | `lintCommands` (немає), `generation.preChecks` (true) | Tester іде до reviewer і є pre-check. Набір: команди плану, що точно входять до `testCommands` (`commandCovers`), плюс `lintCommands` (точні команди, ті самі правила безпеки; tester отримує allow-правило на кожну, а gate вимагає для них нативний exit 0). Команда з набору впала → етап implementer-а повертається на ревізію з командою й хвостом виводу (`_failAuthor`), tester запускається знову, **reviewer не викликається**, поки pre-check падає. Ті самі збій і зміни двічі, або понад `maxQualityRevisions+1` повернень → етап tester `failed`. Правило вузьких тестів не змінюється: нічого ширшого за план і lint не додається. `verification.none` пропускає tester разом із lint |
| **Критик плану** | `generation.planCritic: {enabled: true, minStages: 0}` | Лише для складних задач (`difficulty` heavy у етапу чи в Assessment) або коли в плані ≥ `minStages` етапів (0 = лише heavy); для light/normal вимкнено. Після проходження planner-а один read-only child ролі reviewer (не етап плану, free band, інша сім'я моделей за картками, інакше будь-який інший free-маршрут; без маршруту - пропуск із записом) перевіряє пропущені кроки, порядок, неперевірні acceptance, розповзання scope й невідповідні тести. Знахідки warning/critical повертаються planner-у **один раз**; невдала ревізія лишає початковий план |
| **Стиснення handoff (P6-4)** | `generation.compressHandoff` (true) | `context_overflow` без більшого маршруту в band: один повтор на тому ж маршруті з handoff, що тримає план (steps), посилання, останній збій і хвіст останнього падіння, без старого наративу завершених етапів. Повторне переповнення → `blocked` |
| **Recut (P6-5)** | `generation.recutStages` (true) | Write-етап, що вичерпав усі дозволені band (`bands exhausted`), planner-ом (read-only child, free) ділиться **один раз** на 2..3 менші етапи з окремими файлами (`steps`: `файли :: що робить`, без перетину, у межах scope плану). Файли неподільні, поділ невалідний, не вистачає маршруту чи ліміту `maxStages` → етап `blocked` як раніше. Підетапи (`recutOf`) стартують у free band, ідуть ланцюжком, залежні етапи чекають на всі; рекат recut-етапу заборонено (глибина 1, як у rig). Запис у `run.recuts`, причина в діагностиці. Тривіальне пропущене рев'ю для run із recut недоступне |
| **Дослідники-розвідники (`research.js`)** | `generation.researchers: {enabled: true, max: 2}` (max 0..3, 0 = вимкнено) | Перед першою спробою етапу planner/architect/researcher/analyst до `max` read-only children **паралельно** (free band, лінії `fast-free` -> `code-free` -> `fast` -> `code` за картками, інакше маршрути ролі `researcher`; без маршруту - пропуск із записом). Кожен має одне вузьке питання (кути: `locate` - файли й символи, `tests` - тести й команди, `callers` - хто використовує) і підказки шляхів із тексту задачі. Інструменти як у planner без запису: `rulesetFor` забороняє shell, edit, execute, subagent. Не є етапами плану; рахуються в `maxChildSessionsPerRun` (одна сесія лишається planner-у), у журналі й обліку як будь-який child. Стисла знахідка (summary 300, до 6 файлів і 6 тез на розвідника) іде блоком `research findings` (до 3000 знаків, найдовший втрачає останні рядки) у handoff planner-а як підказка, а refs (до 4) - у блок посилань implementer-а. Застосовується, коли Assessment не `light` (без класифікації - лише для heavy-етапу) **і** у запуску є етап `planner` або два й більше етапів; запуск з одним етапом (одне дослідження, `--direct`) розвідників не має; збій розвідника етап не валить |


## 13. Набір оцінювання (eval/, 2026-11-20)

`eval/` - 8 типових брифів (research, plan, small-change, multi-file, debug, review, український, неоднозначний) із крихітними репо-фікстурами (`eval/fixtures/calc`, `lib`) і очікуваними властивостями (`eval/briefs.js`): класифікація (kind/writes), етапи (є/немає ролей), жодного платного використання, тести виконано (tester із exit 0), review виконано, змінені файли в межах scope, мова відповіді, ліміти child-сесій і часу. `node eval/run.js --offline` перевіряє очікування за записаними run records (`eval/recorded/<id>.json`, форма `{brief, recordedAt, run}`; записи 8 брифів на початку синтетичні, живий запис замінює файл через `--save-records eval/recorded`). `node eval/run.js --live --only <id>` запускає бриф на живому OpenCode (`opencode-cli run --standalone --print-logs --agent fl-coordinator --format json --auto`, write-бриф з `--write`) з тимчасової копії фікстури (git init), з обмеженням часу на бриф (`--seconds`) і загальним (`--total-seconds`), читає run record із каталогу стану плагіна (`FL_EVAL_STATE_ROOT` перевизначає), порівнює хеші файлів фікстури до й після, друкує scorecard і хешує конфіг OpenCode до й після (конфіг не пишеться). Запускати на тій самій ОС, що й OpenCode. Тести `tests/test-eval.js`.

## 14. Встановлення: готовий пакет (2026-11-22)

Плагін - готовий пакет, його ніхто не збирає на місці встановлення. `npm run build` дає `dist/index.js` (серверний вхід, один ESM-файл з вбудованим власним кодом; `@opencode/plugin` і `effect` лишаються зовнішніми, бо хост OpenCode підставляє власні екземпляри, тому `@opencode/plugin` - peerDependency) і `dist/gui-experimental.cjs` (GUI, один CommonJS-файл, зібраний пресетом SDK `@opencode/plugin/gui/vite`). `package.json`: `main` і `exports` ведуть у `dist/`, `files` = `dist`, `README.md`, `prepack` будує, `npm run pack` робить `fl-orchestrate-<версія>.tgz`; `private: true` лишається до публічного релізу.

- **Зараз:** `npm run pack`, далі tgz розпакувати й вказати теку як локальний шлях плагіна, або `npm run build` + `node sync-local.js` (копіює лише `dist/`, `package.json`, `README.md`; нічого не збирає й не ставить на цілі). `node setup.js install` і `link-opencode.ps1` будують пакет у checkout і лінкують його.
- **Пізніше** (публічний реліз free-llm, публікація в npm): `opencode plugin add @<scope>/fl-orchestrate` або `"plugin": ["@<scope>/fl-orchestrate@^0.2"]`, OpenCode оновлює сам.

Тести імпортують вихідні модулі напряму; `tests/test-package.js` збирає пакет у тимчасовій копії (тож `npm test` не потребує попередньої збірки) і перевіряє бандл, GUI, список `npm pack` і exports.
