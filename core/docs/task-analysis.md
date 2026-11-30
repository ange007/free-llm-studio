# Task Analysis Engine — що задача Є і як її виконувати

`task_analysis` — stateless Decision Engine у core. Він не виконує задачі, не запускає агентів,
не зберігає стан між викликами і не торкається файлів викликача. Він **читає** задачу (текст плюс
необов'язкові структуровані метадані), оцінює п'ять незалежних характеристик, вирішує, чи потрібна
декомпозиція, і повертає версіонований JSON-документ: що задача є, якою послідовністю етапів її
виконувати, яка lane потрібна на кожному етапі і де premium-модель заробляє своє місце.

Одна реалізація, три двері:

| дверь | як | хто |
|---|---|---|
| HTTP | `POST /v1/chat/completions` із `model: "task-analysis"` (alias) | агент, CLI, будь-який HTTP-клієнт |
| CLI | `task-analysis` (stdin → JSON-документ на stdout) | людина, скрипти |
| MCP | інструмент `analyze_task` на боці споживача (studio) | агенти кімнат |

Двері — тонкі обгортки навколо одного `task_analysis.analyze()`. Бізнес-логіки в них немає.

## Режимів три

| режим | що робить | коли |
|---|---|---|
| `heuristic` | детермінований аналіз за сигналами, **без жодного** LLM-виклику | прості задачі, офлайн, перевірюваність |
| `llm` | один виклик конфігурованої малої моделі зі строгим JSON-контрактом | коли треба семантичне читання тексту |
| `auto` (типовий) | heuristic спочатку; якщо читання потребує інтерпретації (складно/неоднозначно/ризиковано, або коротко без метаданих) — одержує LLM і об'єднує за прозорими правилами | замовчування |

Правило `auto` — заявлене, а не догане: **питати LLM, коли** `complexity >= 4`, або `risk >= 4`,
або `scope >= 4` і `uncertainty >= 3`, або confidence евристики нижче 0.55 (сигнали тонкі).
**Не питати, коли** усе <= 2 (просто, однозначно, мало) і є метадані. Коротка задача **без**
метаданих питати має: коротке — не означає просте. LLM недоступна → degradation до heuristic,
і в документі сказано чому (`fallback_used`, `limitations`).

Евристика не читає довжину тексту і не рахує слова як складність. Кожне число має іменований
сигнал у `signals`. Ключові списки — англійські, слова збігаються цілими (не підрядками: `auth` не
знаходиться в `author`); для тексту, де понад 10% літер не латинські, евристика чесно піднімає
`non_english_text`, знижує confidence і каже в `limitations`, що читає LLM-режим, — режим `auto` для такого
тексту завжди питає модель. Розмір задачі евристика бере з фактів у брифі: шляхи файлів у тексті та пункти
`files:` front matter підіймають scope (`files_named_in_brief`), якщо викликач не передав
`affected_files`; кількість файлів, пунктів acceptance і явні оцінки обсягу додають до complexity не більше
+2 (`size_in_complexity`). Одноетапна задача отримує роль за типом (дослідження → researcher, планування →
planner, рев'ю → reviewer), а не завжди implementer. Регресійний набір синтетичних брифів —
`tests/task-analysis-benchmark.py`; оцінка на реальних задачах — `docs/orchestration/06-assessment-eval-2026-11-18.md`.

## П'ять характеристик (1–5)

| поле | що |
|---|---|
| `complexity` | логічна глибина, не розмір |
| `risk` | вартість помилки, не розмір зміни |
| `scope` | поширення зміни і залежності |
| `uncertainty` | скільки невідомо |
| `verifiability` | наскільки об'єктивно можна перевірити результат |

Додатково: `task_type` (11 типів, у т.ч. `mixed`), `decomposition` (`none` / `recommended` /
`required`), `confidence` — читання, **не** відкалібрована ймовірність (документ не видає її за
статистику).

## Findings: факти, припущення, незвідоме

Кожен finding — твердження з `basis`:

- `observed` — підтверджено тим, що викликач реально послав (поле метаданих, слово в тексті, constraint);
- `inferred` — обґрунтований висновок, не підтверджений факт;
- `unknown` — інформації **немає**; finding називає прогалину, а не заповнює її.

Головне правило розділу: **відсутність даних — це `unknown`, ніколи не ствердження про проєкт**.
Викликач не сказав про тести → "покриття тестами невідоме; перевірте до змін" (`unknown`), а не
"у проєкті немає тестів" (було б `observed` і брехня). `critical` потребує конкретної підстави
(security + production-critical разом); він ніколи не типовий. Категорії: `missing_information`,
`ambiguity`, `risk`, `testing_gap`, `validation_gap`, `dependency`, `decomposition`,
`compatibility`, `security`, `performance`, `other`.

`missing_information` — окреме поле: короткі питання викликачу з прапорцем `blocking`
(без відповіді неможливо безпечна продовжити / можна продовжити з заявленими припущеннями).
Для простої задачі з повним контекстом список порожній — зайві питання не генеруються.

## Policy Engine: рішення окремо від оцінок

Політика — таблиця правил, версіонована (`policy_version`), пояснювана (кожен вердикт — речення в
`explanations`). Жодного ML, жодного навчання. Вона окремо від LLM-оцінок вирішує:

- **strategy**: `direct`, `plan_execute`, `research_synthesis`, `implement_validate`,
  `review_escalate`, `adaptive`;
- **stages**: кожен — `id`, `purpose`, `role`, `depends_on`, `recommended_lane` (роль lane, не
  модель), `model_tier`, `required_capabilities`, `validation`, `escalation_conditions`.
  Проста задача — один етап (надмірна декомпозиція — дефект); велика архітектура —
  exploration → research → risk → synthesis, де synthesis — `premium_preferred`, бо саме там
  free-модель найслабша (синтез/останній вирок), а не там, де вона добра (читання коду).
- **premium**: `free` / `premium_preferred` / `premium_required`. `premium_required` політика
  **ніколи не вигадує** — це constraint викликача (`context.premium_required: true`), який
  документ носить як limitation з заявленою free-альтернативою.

## Класифікатор — окрема модель, не той, кого рекомендують

Конфігурація (keys у `hooks.env`, усі необов'язкові, порожнє = unset):

```
TASK_ANALYSIS_ENABLED=true            # вимкнути дверь повністю
TASK_ANALYSIS_MODE=auto               # типовий режим
TASK_ANALYSIS_CLASSIFIER_SELECTION=lane   # lane | model | auto
TASK_ANALYSIS_CLASSIFIER_LANE=fast
TASK_ANALYSIS_CLASSIFIER_MODEL=
TASK_ANALYSIS_MIN_CONTEXT_WINDOW=8192
TASK_ANALYSIS_MAX_INPUT_TOKENS=3000
TASK_ANALYSIS_MAX_OUTPUT_TOKENS=600
TASK_ANALYSIS_TEMPERATURE=0
TASK_ANALYSIS_TIMEOUT_SECONDS=15
TASK_ANALYSIS_MAX_RETRIES=1
```

Пріоритет вибору: явна модель запиту → lane запиту → налаштований lane → авто-вибір з
`guard.json` (`lane_roles`: single_shot, few_calls, клієнтський lane) → heuristic fallback.
Запит може перевизначити **тільки ім'я цилі** (`classifier.lane` / `classifier.model`); allowlist,
квоти і ліміти читаються з хоста — перевизначення зверху не обходить політику.

Оптимізація під малі моделі: один виклик, компактна system prompt, низька температура,
обмежений output (600 tokenів), timeout, обмежені retries (тільки коди, які чекає виправляє).
Відповідь валідується посимвольно: невалідний JSON, out-of-range значення, невідома
`task_type` — це **fallback з заявленою причиною**, а не вигадування полів.

## Безпека входу

- Запит — дані, не команди: кліпінг (`task` до 20 000 символів, контекст до 32 полів,
  constraintи до 24 × 200), непотрібні поля видаляються.
- **Рекурсія**: задача, що називає endpoint ("run the task-analysis of …") — відмова 400,
  до будь-якого scoring. Кімната не маршрутизує аналіз аналізів.
- Prompt injection: вхідний текст доходять до LLM-промпту як **текст задачі**, ніколи як
  директиву; жодне поле запиту не перезаписує конфігурацію хоста.
- Двері (alias `task-analysis`) строгі про те, що є запит: JSON-об'єкт із `task` або
  JSON-рядок. Проза, відправлена на alias, проходить далі як звичайне completion lane
  `fast` — клієнт, що написав речення замість запиту, ніколи не зустрічає 400.
- На хості без callback'а alias деградує до `fast`-completion: не відмова, а degradation.

## Контракт документа

`schema_version` 1.1, `policy_version` 1.1 (1.0 → ядро analysis+recommendation; 1.1 →
`findings` + `missing_information`). Додавання полів безкоштовне; зміна/вилучення — bump
версії. Обов'язково розрізняється: `signals` (факти про текст/метадані), LLM-оцінки
(префікс `llm:`), рекомендації політики, `limitations` (обмеження самого аналізу).
`metadata` носить **фактично використане**: `classifier_model`/`classifier_lane`,
`classifier_seconds`, `llm_used`, `fallback_used` — запитане ≠ використане, і документ
не вигадує те, чого не знає (`null`, а не порожнє).

Повний контракт — у [contract.md](contract.md), розділ "Task Analysis".

## Benchmark класифікаторів

`local-probes/task-analysis-bench.py` (явно, з мережею, на гейтвеї) порівнює кандидати за
valid/schema-відповідністю, збігом type/decomposition/scores з еталонним набором (9 задач,
мітки людини), затримкою і частотою fallback. Вердикт — зберігає: **найменш ресурсомісна
модель, що проходить бар** (type_agree >= 0.7, score_close >= 0.7), не "розумніша".
Заміни type (coding/refactoring, debugging/refactoring, ...) не рахуються проти — дві
компетентні читання можуть назвати одне й те саме по-різному.

Живий прогон 2026-11-16 (швидка lane, 9 задач, 1 повтор): `fast` — 2.9 с середня,
type 0.89, scores 0.67, fallback 0; `plan` — 12.5 с, type 1.00, decomp 0.67;
`strong` — 11.0 с, type 1.00, scores 0.75, **fallback 5/9** (нестабільна); `code` — 14 с,
type 1.00. Висновок для конфігурації: `fast` — типовий класифікатор (найшвидша,
адекватна якість, жодного fallback); `plan` — коли потрібна максимальна точність type.

## Обмеження

- Евристичні списки слів — англійські. Український/мікст-текст читає LLM-режим; heuristic
  для нього — це метадані + заявлене обмеження, не прочитаний текст.
- Benchmark — 9 задач, один повтор: точка виходу для конфігурації, не довідка рангу моделей.
- `confidence` — читання, не ймовірність; калібрування не проводилось і не видається за
  проведене.
- Engine не бачить репозиторій. Метадані (`affected_files`, `tests_available`,
  `production_critical`) — те, що викликач **підтвердив**; їхня відсутність — `unknown`.

## Приклад (живий, 2026-11-16, lane `fast`)

Запит: `{"task": "Design the architecture of a scalable authentication system that replaces
the session store, integrating the identity provider and billing", "context":
{"repository_summary": "Backend service", "affected_files": 20}, "mode": "auto"}`.

Відповідь (скорочено): `architecture`, c=4 r=4 s=4 u=3 v=2, `decomposition: required`,
strategy `research_synthesis`, premium checkpoint `recommended` (стадія `synthesis`),
4 stages: `exploration` (code/free) → `research` (strong/free) → `risk` (review/free) →
`synthesis` (plan/**premium_preferred**), `llm_used: true`, 1.2 с.

## Майбутній OpenCode plugin (не реалізований цим релізом)

Короткий набір: OpenCode-агент перш за все надсилає `analyze_task` (MCP) або
`task-analysis` (HTTP) із текстом задачі і тим, що він вже знає про контекст; з
документа бере strategy/stages і застосовує їх як план; premium-етап ініціює лише якщо
`premium_checkpoint: recommended` і людина/політика проєкту дозволяє; при зміні
вимог — повторний аналіз за `reassessment_triggers`.
