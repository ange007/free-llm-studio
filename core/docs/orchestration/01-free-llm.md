# Оркестрація агентів — сторона free-llm core

Що core має дати оркестрації, що вже є і що змінюється. Загальна логіка — [00-architecture.md](00-architecture.md),
кроки — [05-implementation-steps.md](05-implementation-steps.md) (ID кроків у квадратних дужках).

Правила core, яких кожна зміна мусить дотримуватися (`AGENTS.md`): жодних імен провайдерів/моделей у коді
(різниця провайдерів — поле реєстру); пороги — ключі policy або `hooks.env`; `config.yaml`/`providers.yaml`
пише лише `gateway_store`, склад lanes визначає лише `model-plan`; кожен новий файл — рядок у
`install/manifest.tsv`; кожна зміна — офлайн-тест `python3 tests/<name>.py`; додати поле в контракт —
безкоштовно, змінити/прибрати — bump `version` і запис у `docs/contract.md`.

## 1. Lanes сьогодні

Джерело правди — таблиця `ROLES` у `litellm/lane_roles.py:104-134` (поля пояснено в її docstring і
[../tiers.md](../tiers.md)). Lane-група з'являється в конфігу, коли її називає policy `tiers:`
(`modelplan/candidates.py:65`, `modelplan/limits.py:265`); роль нової lane можна задати в policy `roles:`
(`lane_roles.table()`, рядки 247-256).

| Lane | Форма | Tools | Платне (`paid`) | Клієнт (`client`) | Ключ workstation | Примітки |
|---|---|---|---|---|---|---|
| `code` | loop | так | `tail` (лише після всіх free) | agent | так | найшвидший серед близьких за рейтингом |
| `plan` | loop | так | `any` (будь-де) | no | так | може бути НЕ безкоштовною, якщо рахунок має платні моделі |
| `review` | loop | так | `tail` | no | так | рейтинг `overall`; `apart_from: strong` |
| `reasoning` | loop | так | `tail` | think | так | найсильніший серед близьких |
| `strong` | loop | так | `no` | agent | так | агентний рейтинг; `apart_from: code` |
| `fast` | single_shot | — | `no` | quick | так | `request_tokens: 6000` |
| `bulk` | single_shot | — | `no` | no | так | `request_tokens: 6000` |
| `interactive` | loop | так | `no` | agent | ні | для IDE, `rooms: False`, `prefer_vision` |
| `plan-paid` | decisive | — | `any`, `paid_by_design` | no | ні | платний резерв studio |
| `lead` | decisive | — | `any` | no | ні | gate за alias ключа (`lead_gate.py`) |
| `last-chance` | decisive | — | `any`, `paid_by_design` | no | ні | PAYG-черга, gate за alias ключа (`last_chance_gate.py`) |
| `review-static`, `arbiter` | decisive | ні | `tail` | no | ні | одноразові виклики |
| `condense` | single_shot | — | `no` | no | ні | — |

Aliases: `lane` (його переводить `model-guard` на останню робочу lane), `task-analysis`.
Ключ workstation — список `MODELS` у `litellm/workstation-key:34` + public names (`workstation-key:83-97`).

**Важливо про «безкоштовність».** `paid: no` не гарантує, що lane безкоштовна:
- policy `roles:` або старі ключі `paid_tiers`/`paid_fallback_only` можуть змінити `paid` для lane;
- фільтр `paid: no` (`eligibility.py:390-395`) відсікає лише рядки **платних акаунтів**
  (`modelplan/quota.py:329-333`: акаунт у `paid_accounts` І клас вище free). Рядок не-платного акаунта з
  класом `unknown` чи `priced` фільтр пропускає;
- склад lanes і ціни провайдерів змінюються між записами плану.

Тому band — властивість **поточного графа lane** (обчислюється на кожен запис плану), а не імені.

## 2. Що вже публікується

| Канал | Вміст | Хто читає |
|---|---|---|
| `GET /v1/models` (LiteLLM) | плоский список lanes, aliases і public names, дозволених ключу | усі клієнти |
| `GET /v1/task-capabilities` (двері `task-assessment-http`, :4100, assessment-токен) | на lane: `priceClass` (`free`/`premium`/`mixed`/`unknown`), `toolCall`, `contextTokens`, `outputTokens` (мінімум по fallback-графу, 0 = невідомо), `capabilities` (`advanced_reasoning`), `deploymentCount`, `fallbackGroupCount` (`litellm/task_capabilities.py`, `docs/contract.md` §1c) | лише plugin |
| guard.json `lane_roles` | роль кожної lane, пули (`POOLS` + похідні `client`, `loop`, `paid`…) | studio, plugin не читає |
| `/model/info`, `/model_group/info` (LiteLLM) | per-deployment / per-group, без fallback-графа | studio-панель |

## 3. Що змінюється

### 3.1 Варіанти lanes для зовнішніх агентів [P3-2, P3-3]

- **`<lane>-free`** для кожної lane, яку викликають зовнішні клієнти: `code, review, reasoning, plan,
  strong, fast, bulk`. Створюється **автоматично** `lane_roles` (похідний рядок таблиці), стабільне ім'я
  на кожному шлюзі. Варіант = роль бази + **суворий free-фільтр** (новий прапорець ролі, наприклад
  `strict_free: True`: лише рядки з `price_class == "free"` незалежно від акаунта, `unknown` виключено) +
  `rooms: False`. `apart_from` бази перекладено на варіанти без розширення (`review-free` ⟂ `strong`).
  Tier-специфікацію (`want`, `request_tokens`, `min_quality`) варіант копіює з бази. Opt-out — policy.
- **`<lane>-paid`** — новий режим `paid: "only"` (лише не-free рядки). Створюється лише за opt-in policy.
  Наявні `plan-paid`, `lead`, `last-chance` **не перейменовуються** і не перезаписуються: явний рядок
  `ROLES` має пріоритет над похідним варіантом.
- Базова `<lane>` без суфікса — mixed, без змін. Studio й кімнати працюють на ній.

Чому studio не зачепить: фільтр імен studio `^[a-z][a-z0-9]{1,20}$` (`ladder.py:120`) не пропускає
дефіс, тож scout ніколи не маршрутизує на варіант; літеральні `POOLS` не змінюються. `model-guard` пробує
лише `code, review, reasoning, plan` (`model-guard:101`) — варіанти не подвоюють проби.

### 3.2 Ключі [P3-1, P3-4]

- Новий прапорець ролі (наприклад `external: True`) для lanes, які бачать зовнішні клієнти. `workstation-key`
  будує свій список із `lane_roles`: aliases (`lane`, `agent`) + `<lane>-free` для кожної external lane +
  базові external lanes на перехідний період + public names. Закриває розбіжність `MODELS` ↔
  `client_lanes()` (AUD-18) без втрати `plan`/`review`/`bulk`.
- **Платний клієнтський ключ** (opt-in): окремий alias (наприклад `client-paid`), бюджет LiteLLM (справжня
  межа в грошах), доступ лише до `-paid` варіантів. `-paid` lanes охороняє fail-closed gate за alias ключа,
  за зразком `lead_gate.py`. Unit/timer, якщо потрібні, — `enable=no` у manifest.

### 3.3 Картки lanes [P2-1 … P2-6, P2-11]

Обчислює **planner** під час запису плану (там відомий порядок ланцюга, `written_order`) і публікує в
guard.json поруч із `lane_roles` (поле `lane_cards`, additive, guard.json лишається v1). Двері лише
віддають готове; якщо `lane_cards` немає — будують як зараз (сумісність). Один обчислювач — функції
`litellm/task_capabilities.py`, розширені.

Форма відповіді `GET /v1/task-capabilities` лишається `schemaVersion: 1`; нові поля **лише додаються**
(plugin відкидає будь-яку іншу `schemaVersion`, `contracts.js:389`):

```json
{
  "schemaVersion": 1,
  "gatewayOrigin": "free-llm-gateway",
  "generatedAt": "2026-11-18T10:00:00+00:00",
  "lanes": {
    "code-free": {
      "priceClass": "free",
      "band": "free",
      "variantOf": "code",
      "toolCall": true,
      "contextTokens": 131072,
      "headContextTokens": 262144,
      "outputTokens": 8192,
      "limitsComplete": true,
      "capabilities": ["advanced_reasoning"],
      "families": ["<family-of-head>", "<family-2>"],
      "basis": {"toolCall": "measured", "contextTokens": "declared", "outputTokens": "declared",
                "vision": "unknown", "advanced_reasoning": "declared"},
      "checkedAt": "2026-11-18T09:55:00+00:00",
      "deploymentCount": 6,
      "fallbackGroupCount": 3
    }
  },
  "publicModels": [
    {"id": "<account>:<model>", "band": "free", "contextTokens": 131072, "toolCall": true,
     "basis": {"toolCall": "measured", "contextTokens": "declared"}}
  ]
}
```

Правила полів:
- `band`: `free` — усі класи free; `included` — усі included; `priced` — усі ∈ {included, priced} і є
  priced; `mixed` — free разом із платними; `unknown` — є невідомий клас або граф неповний. `mixed` і
  `unknown` **не є ціллю жодного band** у plugin. `priceClass` лишається як був (старі клієнти).
- `contextTokens`/`outputTokens` — гарантований мінімум по графу (як зараз); `headContextTokens` — головна
  модель; `limitsComplete: false` пояснює, чому `contextTokens = 0`.
- `families` — сім'ї (ті самі ваги, `identity`/`lane_served.family`) у порядку ланцюга, без повторів,
  головна перша.
- `basis` — найслабше джерело по всьому графу lane. Порядок від найслабшого до найсильнішого:
  `unknown` < `declared` < `configured` < `inherited` < `measured_direct` < `measured`.
  Джерела: bench через шлюз (`bench-big.json` `tools_ok`), `tools_ok_direct`, успадковані значення
  (`<field>_inherited_from`, `capability_carry.py:15-22`), каталог провайдера, `model_info` deployment.
- `vision` з'являється в `capabilities`, лише коли **кожна** модель графа заявляє `image` в
  `input_modalities` (перетин, `capability_carry.py:22, 45`).
- `publicModels` — окремо від `lanes` (не `directModels`: це ім'я вже зайняте в plugin).
- Розмір відповіді: тест, що реалістичний документ < 128 KiB (межа обох боків, NEW-10).

**Доступ** [P2-11]: окрім assessment-токена, GET приймає **generation-ключ** клієнта. Двері перевіряють
його loopback-запитом `GET /v1/models` до LiteLLM із цим ключем і віддають картки лише lanes, доступних
ключу (за винятком gated `lead`/`last-chance`). Лише GET (POST Assessment — тільки assessment-токен).
Негативний кеш, семафор, обмежений LRU за HMAC ключа із сіллю процесу; ключ не логується.

### 3.4 Lane `vision` (opt-in) [P4-2, P4-3]

- Рядок `vision` у `ROLES`: loop, tools, `paid: tail`, `rooms: False`, `client: "no"`, у `AFTER_LEGACY`
  (щоб legacy-policy не дала їй `paid: any`, NEW-02), нове поле жорсткого фільтра модальності (unknown →
  deny) поверх `prefer_vision` (останнє вже знімає name-відсікання `-vision`/`-image`, `eligibility.py:27`).
- Lane-група існує лише якщо оператор додасть `tiers: vision` у policy. Сам рядок `ROLES` усе одно
  з'явиться в guard.json `lane_roles` — studio про це знає з 04.
- `-free` варіант `vision-free` — за тим самим правилом 3.1.

### 3.5 Довгий контекст

Окремої lane не додаємо. Етап, якому потрібен великий контекст, обирає lane за `contextTokens`. Якщо
live-інвентаризація (S-1) покаже, що жодна lane не вміщує потрібне, — додати lane лише через policy
(`tiers: <name>: {request_tokens: N}` + `roles:`), без коду.

### 3.6 Task Assessment

- Двері: лише `task-assessment-http` (:4100). Дубль `litellm/task-assessment` (:4087) прибрати [P0-2].
- Engine не змінює набір ролей і не рекомендує нових lanes (`_free_lane_for`, `task_analysis.py:963-973`):
  переклад `code` → `code-free`, пошук lane за capability — робота plugin.
- Нове, additive: context-ключ `has_images` → етапи, що читають зображення, отримують
  `required_capabilities: ["vision"]` [P4-4]. Plugin уже приймає будь-який рядок capability
  (`contracts.js:425`), тож порядок: спершу plugin уміє знайти lane з `vision` (P2-7) і передати зображення
  (P4-1), потім engine починає видавати.

## 4. Покриття сценаріїв

Див. [03-audit-2026-11-18.md](03-audit-2026-11-18.md) §3. Коротко: не вистачає лише `vision`; довгий
контекст і `plan` як free — залежать від live-цифр (S-1); `plan-free` закриває другу проблему.
