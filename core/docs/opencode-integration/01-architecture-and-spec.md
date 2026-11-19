# OpenCode Adaptive Orchestration
## Архітектурний аудит і специфікація

Оновлення від 17 листопада 2026 року. Правила premium-маршрутизації цього початкового аудиту замінює [контракт запуску платних моделей за рішенням аналізатора](05-analyzer-driven-paid-routing.md). Актуальна реалізація містить GUI OpenCode V2 з вибором провайдера, моделі та рівня міркування за роллю.

Дата аудиту — 16 листопада 2026 року. Цільовий хост — OpenCode CLI 1.19.5 на Windows. Доказова база — встановлені пакети, актуальна документація OpenCode V1, код і тести free-llm, знімок конфігурації шлюзу. У цьому документі «підтверджено» означає, що вдалося перевірити відповідний код, файл, тип або конфігурацію. Мережеві та поведінкові перевірки позначено окремо.

## 1. Резюме

**Рішення C — нативний OpenCode + компактний інтеграційний plugin.** OpenCode зберігає сесії, агенти, permissions, виконання інструментів і тестів. free-llm зберігає Task Assessment, профілі можливостей, scoring, політику та маршрутизацію конкретних моделей. Plugin викликає окремий HTTP API Task Assessment, перевіряє версійовану відповідь і виконує рекомендовані етапи через публічний Session API. Обсяг plugin обмежено одним керованим запуском, типізованими переходами і незалежною перевіркою. Studio не входить у цей шлях.

- **Генерація.** Наявний provider `free-llm` використовує `@ai-sdk/openai-compatible`. Чотири цільові lanes існують у конфігурації шлюзу. Для політик із забороною premium треба окремо довести, що дозволені alias і всі досяжні fallback залишаються в межах підтверджених безкоштовних deployments.
- **Task Assessment.** У core є рушій, CLI, HTTP-адаптер як функція і старий LiteLLM callback для alias. У checkout не знайдено зареєстрованого окремого HTTP route чи власного MCP tool. Для інтеграції потрібна підтримувана окрема HTTP-обгортка над наявним рушієм. До її готовності доступні нативні ручні сценарії.
- **Premium.** За замовчуванням `free_first`. Plugin не має premium credentials і не запускає premium-модель фоново. Для етапу, який виправдовує premium, користувач отримує короткий handoff і явно запускає обраний етап у нативній OpenCode-сесії з відповідним provider. Два checkpoint можуть бути доречними для складного завдання, а для простого достатньо одного нативного проходу через безкоштовну lane.

## 2. Поточне середовище

| Позиція | Спостереження |
| --- | --- |
| Хост | Windows NT 10.0.26300.0, PowerShell 7.6.9. Checkout лежить на UNC-доступному томі WSL `Ubuntu-24.04`. Виклик `wsl.exe` з аудиторського середовища повернув `E_ACCESSDENIED`. WSL runtime, shell і версію OpenCode у WSL не підтверджено. |
| OpenCode | Windows npm `opencode-ai` 1.19.5. Версія збігається з результатом запуску бінарника з `--version`. Локально встановлені `@opencode-ai/plugin` і `@opencode-ai/sdk` — 1.18.35. Різниця версій потребує окремого smoke на бінарнику 1.19.5. |
| Windows global config | `%USERPROFILE%/.config/opencode/opencode.jsonc`. Поруч є резервний `opencode.jsonc.bak` і службові файли npm та OpenCode. Дані OpenCode лежать у `%USERPROFILE%/.local/share/opencode`, кеш каталогу в `%USERPROFILE%/.cache/opencode/models.json`. У середовищі процесу не виявлено змінних `OPENCODE_*` і `XDG_*`. |
| WSL global config | `~/.config/opencode/opencode.json` користувача WSL, окремий файл від Windows. У видимому файлі є лише `mcp`, із локальним `rig-ops`. Відсутність процесу або бінарника у WSL за цим спостереженням не встановлена. |
| Project config | У корені checkout не знайдено `opencode.json`, `opencode.jsonc` чи каталогу `.opencode/`. OpenCode також може застосовувати інші рівні конфігурації, зокрема організаційний, project та inline overrides. Зафіксовані файли — інвентар, а не результат старту злитої конфігурації. [Правила конфігурації V1](https://opencode.ai/v1/docs/config/). |
| Providers | Windows config явно оголошує `free-llm`. `model=free-llm/lane`, `small_model=free-llm/fast`. У сховищі авторизації зафіксовано лише типи записів `github-copilot` (`oauth`) і `openai` (`api`). Кеш містить 36, 51 і 137 model IDs для `github-copilot`, `openai` та `opencode` відповідно. Запис у кеші або auth store не засвідчує активної підписки, квоти чи доступу до певної моделі. |
| Model IDs | У Windows config 45 IDs провайдера `free-llm`: `agent`, `bulk`, `code`, `fast`, `lane`, `plan`, `reasoning`, `review`, `strong` і 36 прямих IDs у форматі `<account>:<model>`. Повний локальний список наведено в додатку А. Мережевий запит `GET /v1/models` із ключем із наявного file reference заблоковано на рівні socket (`10013`) до отримання HTTP-відповіді. |
| Plugins | У перевірених global і project джерелах немає активних npm plugin entries чи локальних plugin-файлів. Наявність `node_modules/@opencode-ai/plugin` свідчить про встановлення API-пакета, а завантаження plugin підтверджується окремо. |
| Agents і commands | Custom `agent` та `command` у конфігурації Windows/WSL відсутні. Немає `agents/` і `commands/` у перевірених OpenCode-каталогах. У Windows і WSL є `~/.claude/commands/rig-scan.md`; реєстрацію цієї команди OpenCode не підтверджено. Нативні V1 ролі — `build`, `plan`, `explore`, `general`; `compaction`, `summary`, `title` — внутрішні. [Agents V1](https://opencode.ai/v1/docs/agents/). |
| Skills | Windows `~/.agents/skills`: `cavecrew`, `caveman`, `caveman-commit`, `caveman-compress`, `caveman-help`, `caveman-review`, `caveman-stats`, `debug-failure`, `find-skills`, `free-llm-helper`, `free-llm-long-task`, `frontend-design`, `ha-config`, `microsoft-foundry`, `ponytail`, `remote-host`, `verify-change`. У `~/.claude/skills` — `free-llm-long-task`, `ha-config`, `remote-host`, які дублюють назви. WSL `~/.agents/skills` — `find-skills`, `orchestration`; WSL `~/.claude/skills` — `ha-config`, `remote-host`. Це інвентар директорій. Виявлення конкретного `SKILL.md` залежить від валідного front matter, шляху, конфліктів назв і permissions. [Skills V1](https://opencode.ai/v1/docs/skills/). |
| MCP і permissions | Windows записує `proxmox`, `server`, `hass` як remote HTTP під `mcp.servers`, із headers. Для V1 `mcp` має бути прямим словником імен серверів. `servers` у такій формі не відповідає схемі і може блокувати startup config validation. Наявні правила `<server>_*` використовують `ask` і точкові allow/deny. Загальне посилення permissions та фактичний статус MCP не підтверджено. WSL config оголошує `rig-ops` у прямому словнику `mcp`. [MCP V1](https://opencode.ai/v1/docs/mcp-servers/) · [Permissions V1](https://opencode.ai/v1/docs/permissions/). |
| Контекст і cache | Явного `compaction` override, provider-специфічних cache settings і cache plugin у Windows config не знайдено. Для допоміжних запитів налаштовано `small_model`; фактичні cache hits, поведінку summary і compaction на цьому хості не вимірювали. |

Не запускали OpenCode із live-конфігурацією для інвентаризації, оскільки старт може ініціалізувати залежності та MCP. SDK і plugin кешу перевірено за деклараціями `dist/index.d.ts`, `dist/tool.d.ts`, `dist/gen/{sdk,types}.gen.d.ts` і `dist/v2/gen/{sdk,types}.gen.d.ts`. Реліз V1 та доступні індексовані фрагменти звірено з [v1.19.5](https://github.com/anomalyco/opencode/releases/tag/v1.19.5) і [дзеркалом архіву](https://fossies.org/linux/misc/opencode-1.19.5.tar.gz/). Окремі потрібні файли GitHub за тегом безпосередньо відкрити не вдалося. Для поведінки, яку типи не гарантують, нижче передбачено smoke з mock providers.

## 3. Можливості OpenCode V1 та SDK

`@opencode-ai/sdk/v2` у локально встановленому npm-пакеті 1.x надає типізовані клієнти для наявних маршрутів V1. Вибір цього імпорту не означає перехід на новий хост OpenCode V2 або використання його нових lifecycle hooks. Plugin V1 отримує legacy `PluginInput.client`. Для полів, яких немає в legacy типах, допускається публічний клієнт `@opencode-ai/sdk/v2/client` до того самого сервера. Перевірка має врахувати `serverUrl`, поточний `directory` і вимоги локального server auth. [SDK V1](https://opencode.ai/v1/docs/sdk/) · [Server V1](https://opencode.ai/v1/docs/server/) · [Plugins V1](https://opencode.ai/v1/docs/plugins/).

| Можливість | Публічний механізм V1 | Межа та рішення |
| --- | --- | --- |
| Lifecycle | `Plugin(input, options) -> Promise<Hooks>`, `config`, `event`, `dispose`, реєстрація `tool`. Декларації також містять `auth`, `provider`. | Локальні та npm plugins завантажуються шарами, hooks різних plugins виконуються послідовно. Для базового plugin потрібні `tool` і `dispose`. Не реєструвати provider або auth hook. |
| Приймання запиту | `chat.message`, `command.execute.before` типізовані. | У `chat.message` доступний mutable output message, але повторне визначення model/agent через нього не є доказаною гарантією. `command.execute.before` не засвідчує людську згоду. Автоматичне перехоплення кожного чату прибрано з маршруту. Користувач явно входить через `/fl-run`. |
| Agents і subagents | `agent` у config або Markdown, `mode`, `model`, `variant`, `steps`, `permission`; нативний `task`, `@agent`, `app.agents()`. | Нативне делегування залежить від вибору моделі й налаштувань агентів. Для керованих етапів plugin вибирає агента та запускає дочірню сесію. Права задаються явно. |
| Skills і commands | `skill` із `SKILL.md`; `commands/*.md`, `agent`, `model`, `subtask`, `$ARGUMENTS`; `app.skills()` і `command.list()`. | Markdown дає повторювані інструкції. Він не може гарантувати один assessment, правильність JSON чи ліміти. Не використовувати shell substitution або автоімпорт великих файлів у command. |
| MCP | `mcp.<name>` типу `local`/`remote`, `mcp.status()`, нативні tool permissions та підтримувані схеми auth V1. | MCP добре підходить для ручного виклику наявного tool. Окремий клієнт plugin потрібен для детермінованого HTTP assessment. Наявність MCP connector у runtime не автоматично дає стабільну SDK-операцію `tools/call` з цього plugin. |
| Model/provider | `provider.<id>.npm/options/models`, `enabled_providers`, `model`, `small_model`, `provider.list()`, `config.providers()`. | Для custom gateway alias реєструються явно. `provider.list()` підтверджує відомість OpenCode, `GET /v1/models` — видимість для конкретного ключа. Обидва джерела потрібні для preflight. |
| Session API | `session.create`, `children`, `message(s)`, `status`, `prompt`, `promptAsync`, `diff`, `abort` на маршрутах `/session`. Створення у типах `sdk/v2` приймає `parentID` і `permission`. | Для керованого запуску потрібні дочірні sessions і typed result. `prompt` повертає assistant info і parts. `promptAsync` повертає факт приймання, тому потрібні події та читання результату. У першій реалізації достатньо `prompt`. |
| Зміна моделі | `session.prompt({sessionID, model:{providerID, modelID}, agent, variant, parts})` у клієнті `sdk/v2`. | Модель обирається перед кожним етапом у новій дочірній сесії або в явній ручній сесії. Заміна provider під час stream або через `chat.params` не закладається. |
| Permissions і tool interception | `permission` на config/agent/session, `ToolContext.ask`, `permission.reply`, `tool.execute.before/after`, `tool.definition`, `permission.ask` у типах V1. | Хуки не є sandbox для trusted plugin. Дочірнім сесіям задати строгіші правила до prompt. Plugin ніколи не викликає `permission.reply` і не виконує shell/редагування від свого імені. |
| Паралельність | Нативний `task` і окремі sessions. Кілька SDK prompt у різних sessions можна координувати з клієнта. | Нативний запуск не гарантує порядок, межу fan-out чи унікальність записів. Власний ліміт потрібен для максимум двох незалежних read-only етапів. Будь-який запис, reviewer і тести запускаються за залежностями. |
| Cancellation | `ToolContext.abort`, HTTP abort signal, `session.abort`, `session.status`, події `session.idle`/`session.error`. | HTTP abort не вважається підтвердженою зупинкою серверної роботи. Plugin відстежує кожен child ID і явно викликає server abort; при невідомому стані блокує replay. |
| Відповідь і контекст | `format: {type:"json_schema", schema, retryCount}` у SDK, `compaction.auto/prune/reserved` у config, `session.summarize`; `experimental.session.compacting`, `experimental.chat.*.transform`, `experimental.provider.small_model` у локальних типах. | Schema output може спиратися на здатність моделі викликати інструменти. Plugin валідовує потрібні поля окремо. Базовий режим використовує короткі нові сесії й нативну compaction. Експериментальні hooks не потрібні. |

Джерела для конкретних параметрів — [Config](https://opencode.ai/v1/docs/config/), [Commands](https://opencode.ai/v1/docs/commands/), [Custom Tools](https://opencode.ai/v1/docs/custom-tools/), [Models](https://opencode.ai/v1/docs/models/), [Server](https://opencode.ai/v1/docs/server/), [Plugins](https://opencode.ai/v1/docs/plugins/) та локальні типи версії 1.18.35.


## 4. Порівняння готових рішень

Стан релізів перевірено 16 листопада 2026 року. Сумісність конкретної версії стороннього plugin з установленим бінарником 1.19.5 не тестували. Заявлений діапазон дає підставу для smoke, а не для зміни конфігурації.

| Рішення | Підтримка і сумісність | Рішення для цього впровадження |
| --- | --- | --- |
| Нативний OpenCode V1 | Встановлено 1.19.5. Нативні агенти, commands, permissions та Session API покривають локальне виконання. | Основний runtime. Нативний ручний маршрут достатній, коли людина керує етапами. |
| Oh My OpenCode / Oh My OpenAgent | `code-yeongyu/oh-my-openagent` v5.1.72, реліз 15.11.2026. У перевіреному installer source мінімум 1.4.0, але це не pin CI для даної версії. Свіжі релізи також розвивають Senpi. | Повноцінний агентний runtime зі своєю моделлю orchestration, ролями та пріоритетами моделей. Встановлення додає другий policy/fallback runtime і не прибирає потреби в інтеграції Assessment. [Релізи](https://github.com/code-yeongyu/oh-my-openagent/releases) · [Installer](https://github.com/code-yeongyu/oh-my-openagent/blob/dev/postinstall.mjs). |
| Oh My OpenCode Slim | Upstream `alvinunreal/oh-my-opencode-slim` v3.0.7, реліз 04.11.2026. Підтримку V1 декларує, для V2 описує окремий адаптер і відмінності щодо skills. Fork `3r3bu5/oh-my-openagent-slim` має власну конфігурацію і не є доказом сумісності upstream. | Менший framework із готовими specialist roles, board, presets і failover. Для користувача потребує зміни агентного набору й перетинається з gateway routing. [Релізи](https://github.com/alvinunreal/oh-my-opencode-slim/releases) · [Матриця хостів](https://github.com/alvinunreal/oh-my-opencode-slim/blob/master/docs/opencode-v2-compatibility.md). |
| OpenCode Swarm | `ZaxbyHub/opencode-swarm` v7.204.8, реліз 15.11.2026. Maintainer рекомендує OpenCode V1 від 1.18.29. 1.19.5 входить у заявлений діапазон. Окремі однойменні swarm-проєкти мають інші контракти. | Архітектор, SME, coding, QA, численні gates, run-state і обробка сесій. Для інтеграції, яку можна звести до невеликого набору дочірніх sessions, це більша поверхня підтримки. [Релізи](https://github.com/ZaxbyHub/opencode-swarm/releases) · [Host support](https://github.com/ZaxbyHub/opencode-swarm/blob/main/docs/installation.md). |
| Swarm Integration Kit | `sarimmohib/opencode-swarm-integration`. Опублікованих релізів не знайдено. Набір Markdown поверх нативного `task`, є `/team` і pins у front matter. Runtime smoke відсутній. | Найпростіший зразок ручного сценарію. Підхід до ролей корисний. Немає детермінованого виконання зовнішньої рекомендації чи централізованого обмеження викликів. [Репозиторій](https://github.com/sarimmohib/opencode-swarm-integration). |
| OpenCode Workflows | `zb-ss/opencode-workflows`. Описує workflow schemas, doctor, gates та режим паралельних subagent sessions через SDK. Точний сумісний реліз на 1.19.5 не підтверджено. | Найближчий до потрібного виконання за сценаріями. Публічний контракт приймання `free-llm` Assessment, жорсткої free-only межі та керованих premium checkpoint не підтверджено. Для їх додавання залишався б адаптер плюс сторонній workflow lifecycle. [Репозиторій](https://github.com/zb-ss/opencode-workflows) · [Workflow contract](https://github.com/zb-ss/opencode-workflows/blob/master/WORKFLOWS.md). |

«Частково» в таблиці означає опублікований механізм або можливість конфігурації, для якої не встановлено гарантію під вимоги цього проєкту.

| Критерій | Нативний | Oh My OpenAgent | Slim | Swarm | Integration Kit | Workflows |
| --- | --- | --- | --- | --- | --- | --- |
| Multi-agent execution | `task` / sessions | Вбудований orchestrator | Specialist agents | Architect + workers | Markdown + `task` | Workflow + SDK |
| Task planning | `plan`, command | Planner і categories | Orchestrator та presets | План і завдання | Planner prompt | Workflow phases |
| Parallel subagents | Можливий fan-out | Фонові agents | Background board | Є delegation; сценарій залежить від plugin | Інструкція в prompt | Документований swarm mode |
| Model routing | Model per agent/prompt | Categories + overrides | Presets і рольові моделі | Поля моделей для ролей | Pins per role | Конфігурація етапів; зовнішній resolver не доведено |
| Technical fallback | Retry хоста + gateway chain | Runtime fallback та preflight fallback | Runtime chains per agent | Частково, окрема recovery surface | Gateway | Частково, workflow recovery та gateway |
| Review / validation | Окремий agent і тести | Reviewer / QA ролі | Окремі specialist і workflow gates | Вбудовані QA / gates | Reviewer і tester зі словесним verdict | Gates і phases |
| Retry / escalation | Вручну або через SDK | Власні hooks і policy | Background failover | Власні recovery / gates | Prompt і ліміт review | Workflow recovery, без підтвердженого premium grant |
| Context optimization | Skills за потреби, compaction | Власна context injection/compaction | Board, summaries, skills | План, state, memory | Короткі handoff за prompt | Workflow state і handoff |
| Prompt caching | Provider-dependent | Provider-dependent, власні hooks можуть змінювати prefix | Provider-dependent, є telemetry | Provider-dependent | Provider-dependent | Provider-dependent |
| Перетини hooks | Мінімальні | Високі, model, background, context | Середні–високі, config/tool/fallback | Високі, lifecycle/gates | Мінімальні | Середні, workflow state/gates |
| Підтримка | Низька | Висока | Середня | Висока | Низька; підтримка upstream слабко підтверджена | Середня |
| Інтеграція з free-llm | Статичні lane IDs | Можна задати lane IDs; Assessment adapter лишається | Аналогічно, chains треба обмежити | Lane IDs можливі за конфігурацією; Assessment не доведено | Lane IDs у front matter | Lane IDs можливі; Assessment bridge не підтверджений |

Підтверджені приклади накладання відповідальності — [runtime fallback Oh My OpenAgent](https://github.com/code-yeongyu/oh-my-openagent/tree/dev/packages/omo-opencode/src/hooks/runtime-fallback), [Slim codemap](https://github.com/alvinunreal/oh-my-opencode-slim/blob/master/codemap.md), [Swarm commands](https://github.com/ZaxbyHub/opencode-swarm/blob/main/docs/commands.md), [Workflows swarm mode](https://github.com/zb-ss/opencode-workflows/blob/master/docs/swarm-mode.md).


## 5. Аудит free-llm

Core перевірено на `9a8e86251e2b` разом із наявними локальними матеріалами. Pin LiteLLM у [litellm.lock](../../litellm/litellm.lock) — 1.99.0. Версію запущеного процесу за знімком конфігурації встановити не можна.

| Функція | Реалізація та стан |
| --- | --- |
| OpenAI-compatible API | Готовий контракт `POST /v1/chat/completions`, `GET /v1/models`, Bearer virtual key. Окремо документовано Anthropic `POST /v1/messages`. `/health/readiness` використовується інсталятором для readiness. Жоден запит генерації на шлюз в аудиті не виконано. [Контракт](../contract.md) · [Інсталятор](../../install.sh). |
| Динамічні lanes | [lane_roles.py](../../litellm/lane_roles.py), [modelplan](../../litellm/modelplan/) і [tiers.md](../tiers.md) задають ролі, провайдери й порядок. Read-only знімок шлюзу підтвердив конфігурацію `code` (8 записів), `strong` (7), `plan` (11), `review` (9), а також `reasoning`, `fast`, `bulk`. Це кількість записів head і варіантів, без висновку про їхнє здоров'я або право ключа. Три записи групи `plan` мають paid-позначені імена. Сам знімок не показує, чи є вони досяжними з `plan`. |
| Model discovery та capabilities | [provider-discover](../../litellm/provider-discover), [model-catalog](../../litellm/model-catalog), [model-probe](../../litellm/model-probe), [model-guard](../../litellm/model-guard), [model-score](../../litellm/model-score) збирають каталог, оцінки та вимірюють здатність викликати tools. `/v1/models` відображає видимі імена. Core читає `/model/info` з адміністративним доступом, де є `model_info.price_class`, `public`, обмеження контексту тощо. Свіжий клієнтський HTTP capabilities контракт для всіх fallback alias не знайдено. [Джерела вимірювань](../models.md) · [Контракт guard/health](../contract.md). |
| Auth | [workstation-key](../../litellm/workstation-key) видає virtual key з allowlist lanes/alias і прямих deployment IDs, які planner позначив `price_class: free`. У коді defaults — 60 RPM, бюджет 2 USD/30d. Це обмежує доступ і витрати; саме по собі не доводить нульового тарифу для всіх досяжних fallback. `price_class` має значення `free`, `included`, `priced`, `unknown`. Master key залишається на шлюзі. |
| Availability і fallback | Gateway володіє квотами, cooldown, `Retry-After`, capacity wait, контекстними fallback, deadline stream і ланцюга. Значущі статуси генерації — 401/403, 400, 429, 5xx. Помилка permissions/auth, обмеження input і quota мають різні дії, визначені нижче. `lane` — стабільний client alias, який може змінювати ціль, підлягає тому самому правилу безкоштовного graph. |
| Schema versioning | `usage.json`, `guard.json`, `health.json` і звіти мають окремі версії. Task Assessment використовує строкові `schema_version: "1.1"`, `policy_version: "1.1"`. Версія HTTP path і версія документа незалежні. [Контракт](../contract.md). |
| Task Assessment engine | Готова локальна функція `analyze(payload)` у [task_analysis.py](../../litellm/task_analysis.py). Підтверджено режими `heuristic`, `llm`, `auto`, валідацію, шість стратегій, findings, залежності етапів, policy version, heuristic degradation, recursion guard. CLI [task-analysis](../../litellm/task-analysis) читає stdin і повертає JSON. Офлайн `tests/task-analysis-engine.py` і `tests/task-analysis-callback-row.py` пройшли. |
| Окремий HTTP Assessment route у core | У [task_analysis.py](../../litellm/task_analysis.py) є `handle_http(body_bytes, max_body=262144) -> (status, document)`, але він не реєструє маршрут і сам не автентифікує виклик. Пошук по core, install/manifest, quickstart, systemd і docs не знайшов зареєстрованого standalone route. `/api/task-analysis` у core входить до recursion markers. Це рядок для захисту, а не реєстрація endpoint. |
| Історичний HTTP-адаптер через LiteLLM | [modelplan](../../litellm/modelplan/) за наявності `fast` налаштовує alias `task-analysis`. За правильного JSON callback `task_analysis.handler` повертає документ через `HTTPException(status_code=200, detail=...)`; невалідний запит може повернути 400, а за відсутності callback або якщо запит не впізнано, можливий звичайний completion через `fast`. У знімку поточного розгортання цей callback не знайдено у прочитаному знімку списку callbacks. Результат офлайн тестів підтверджує локальну реалізацію, але не HTTP wire format і не встановлення. OpenCode не використовуватиме цей транспорт для Assessment. |
| MCP | У [task-analysis.md](../task-analysis.md) `analyze_task` описано як інтерфейс споживача в Studio. У перевіреному checkout core немає серверної MCP-реєстрації чи окремого executable з цим tool. У сусідньому checkout Studio пошук у доступних текстових джерелах не виявив реєстрації поза копією core. Повне tracked-дерево Studio не вдалося перевірити через права доступу. Tool `analyze_task` не оголошено на доступному для аудиту MCP сервері. |
| Доступ і права Assessment | Окремий core endpoint із підтвердженим URL та auth не знайдено, тому виклик із поточного середовища не засвідчено. `workstation-key` за кодом видає права для LiteLLM model endpoints. Його права на окремий Assessment не задані й не можуть бути виведені зі списку `/v1/models`. Відсутність старого alias у allowlist впливає лише на можливість використання старого транспорту. |

`plan` і `review` можуть бути доречними для коротких етапів, а `code` і `strong` є кандидатами для кількох tool turns. Shipped roles, site overrides, фактичні fallback і вимірювання можуть різнитися. Наприклад, документація [SETUP-PC](../../SETUP-PC.md) наводить історичну обмеженість `plan` у довгих циклах, тоді як поточна таблиця ролей дозволяє більш загальний loop. Потрібна перевірка на реальному payload із tools. Shipped role для `plan` допускає `paid="any"`, а `code` й `review` мають `paid="tail"`. Фактичні site overrides і граф зв’язків потрібні для висновку про кожну з цих lanes.

## 6. Архітектурне рішення і компоненти

**C — нативний OpenCode + власний компактний plugin.** A покриває ручний режим. B потребує знайденої на ринку інтеграції, яка приймає контракт free-llm і забезпечує керований запуск із потрібними обмеженнями; серед перевірених рішень такої інтеграції не виявлено. D додає два lifecycle і fallback-шари без усунення інтеграційної роботи. Рішення C використовує контракти OpenCode для запуску та стримування локальних дій, а free-llm для оцінки й маршрутизації. Окремого workflow engine, бази задач, daemon для plugin, глобальної диспетчеризації та сервісу proxy ця схема не потребує.

| Власник | Відповідальність |
| --- | --- |
| free-llm core | Наявний Assessment, HTTP auth/transport, policy/workflow recommendations, scoring, динамічні lanes і capabilities, quota, server-side no-premium invariant, provider/deployment retry і fallback. |
| OpenCode | Локальна авторизація й permissions, агентні конфігурації, tools, сесії, file edits, тести, UI, застосування project instructions, native compaction і ручне premium-виконання. |
| Plugin | Один запит Assessment на brief, валідація, зв'язок `role → agent` і `lane → logical model ID`, порядок етапів, межі конкурентності, стан child sessions, quality gates і handoff. Довільні команди, providers, paths або permissions із JSON Assessment не виконуються. |
| Користувач | Визначає додаткові дозволи OpenCode, уточнює blocking questions, запускає потрібний premium checkpoint і вирішує, чи продовжити після неповної перевірки. |
| Studio | Окремий продукт. Його API, agents, конфігурація, сесії та доступи не входять до runtime або setup інтеграції. |

## 7. Потоки даних і контракт Task Assessment

```mermaid
flowchart TD
  U["Користувач запускає /fl-run"] --> O["OpenCode: coordinator"]
  O --> P["Integration plugin"]
  P -->|"Окремий HTTP JSON"| A["free-llm Task Assessment"]
  A -->|"Стратегія, етапи, findings"| P
  P -->|"Session API: роль, model ID, межі"| W["Дочірня сесія OpenCode"]
  W -->|"OpenAI-compatible generation"| G["LiteLLM: стабільна lane"]
  W -->|"Результат і докази"| P
  P -->|"За потреби: handoff і причини"| C["Ручний premium checkpoint"]
  C -->|"Результат вказує користувач"| P
  P --> O
```

### 7.1. Рекомендований окремий HTTP API, який ще треба реалізувати

**`POST /v1/task-assessment`** — контракт free-llm для нового адаптера над `task_analysis.analyze`/`handle_http`. URL конфігурується явно і незалежно від OpenAI `baseURL`. Якщо deployment уже має власний HTTP host/ingress, зареєструвати в ньому маршрут до цього handler. Якщо такого host немає, додати один вузький core HTTP handler у мінімальному підтримуваному процесі і, за наявності ingress, опублікувати шлях через нього. Перед реалізацією перевірити документований спосіб підключення маршруту до наявного HTTP host. Внутрішній FastAPI app LiteLLM або monkey-patch його router не є контрактом, на який спирається дизайн. Новий inference proxy, модель або lane для Assessment не потрібні.

| Поле | Контракт |
| --- | --- |
| Auth | `Authorization: Bearer <assessment-token>`, явно видане право `assessment:invoke`. Підійде чинний identity layer з перевіркою цього scope або окремий вузький bearer credential. За відсутності явної інтеграції і gateway scope генераційний `workstation-key` не приймається. Серверний внутрішній gateway key для classifier лишається на сервері. |
| Transport | HTTPS із нормальною перевіркою сертифіката або loopback через явно налаштований захищений тунель. `Content-Type: application/json`, `Accept: application/json`, без redirects. Максимум 16 KiB для інтеграційного запиту і 128 KiB для відповіді. Handler перевіряє auth і byte limit перед аналізом. |
| Request | `task` (обов'язковий текст), `mode` (`heuristic` за замовчуванням plugin, `auto` за явним налаштуванням), опційний `context`. Для першої версії максимум 8 000 символів у `task`, до 500 у `repository_summary`, до 12 constraints по 200. Допустимі `language`, `affected_files`, `changed_lines`, `tests_available`, `production_critical`, `repository_summary`, `constraints`. Невідомі факти пропускаються. Plugin не передає `classifier` чи `premium_required`. |
| Success | 200 з object документа без OpenAI `choices`, `messages`, `model` і без `detail` envelope. `analysis`, `recommendation`, `findings`, `missing_information`, `reassessment_triggers`, `metadata`, `signals`, `limitations`, `explanations` — за [документом core](../contract.md). Етап містить `id, purpose, role, depends_on, recommended_lane, model_tier, required_capabilities, validation, escalation_conditions`. |
| Version | Вхід без поля версії, HTTP namespace `v1`. Початковий клієнт приймає документ `schema_version="1.1"` і policy `"1.1"` через явний allowlist. Нові додаткові поля ігнорує, невідомі версії чи значення керівних полів відхиляє з поясненням. Зміна інтерпретації потребує нового тесту й рішення про сумісність. |
| Errors | JSON `{"error":{"code":"INVALID_REQUEST","message":"…","request_id":"…"}}`. 400 — `INVALID_REQUEST` або `RECURSION_REFUSED`, 401 — `UNAUTHENTICATED`, 403 — `FORBIDDEN`, 413 — `PAYLOAD_TOO_LARGE`, 415 — `UNSUPPORTED_MEDIA_TYPE`, 429 — `RATE_LIMITED` і `Retry-After` за наявності, 503 — `ASSESSMENT_UNAVAILABLE`, 504 — `DEADLINE_EXCEEDED`. Стабільний code для дій, коротке повідомлення без raw upstream body. Якщо classifier упав і engine повернув валідний heuristic документ, це 200 із `fallback_used=true`. |

Приклад тіла запиту:

```json
{
  "task": "Виправити обробку порожнього поля та перевірити регресію.",
  "mode": "heuristic",
  "context": {
    "language": "uk",
    "tests_available": true,
    "constraints": ["Зберегти сумісність формату введення"]
  }
}
```

Серверний `auto` доцільно дозволити після приймального тесту україномовних brief. Core знижує confidence для неангломовних евристик. Для автоматичного `auto` classifier має право лише на гарантовано free route, з одним основним викликом і максимум одним дозволеним серверним повтором, якщо це вписується у встановлений загальний deadline. HTTP-клієнт повторів не робить. Початковий deadline клієнта — 6 с для `heuristic`, 35 с для `auto`, загальний серверний deadline має бути коротшим. Abort клієнта обриває очікування; у сервера власна межа виконання.

### 7.2. Вибір транспорту

Для автоматичного запуску використати один тонкий HTTP client із plugin. Це дозволяє перевірити auth, strict JSON, timeouts, single-flight і блокувальні питання до старту дочірніх stages. З нативним OpenCode MCP LLM може викликати tool за інструкціями command, якщо його оголошує сервер і дозволяють permissions. Це додає агентний turn та залишає кількість викликів і валідацію залежними від агента. Якщо free-llm згодом публікує власний MCP Assessment із тим самим контрактом, його можна використати для ручної діагностики без внесення MCP залежності до базового маршруту.

### 7.3. Валідація й короткий стан запуску

- Приймати 1–8 stages. Унікальний `id` до 48 символів, задекларовані ролі й lane IDs, усі dependency IDs належать поточному документу. Цикл, невідомий dependency, двозначний mapping чи невідома обов'язкова capability → `INVALID_ASSESSMENT`. Топологічне сортування із збереженням порядку списку для однакового пріоритету. Текстові `purpose`, `validation`, `escalation_conditions` залишаються даними для handoff.
- Оцінки — скінченне ціле 1–5, `confidence` — 0–1, `model_tier` — `free`, `premium_preferred` або `premium_required`. `findings.basis` зберігається. `inferred`/ `unknown` не перетворюються на дозволи чи встановлені факти. `missing_information.blocking=true` зупиняє нові дії та показує питання користувачеві.
- Ключ short-lived run record — `workspaceIdentity + parentSessionID + rootMessageID`. Стан `assessing → ready → running → done` або `awaiting_input | awaiting_premium | blocked | failed | cancelled`. Для кожного етапу — `pending | running | passed | failed | skipped`, child ID, attempt і компактні докази. Один активний run у parent session. Лише in-memory з видаленням завершених записів через 30 хвилин або при `dispose`. Рестарт вимагає нового явного запуску. Після перезапуску перш ніж дозволяти replay, звірити активні child sessions та стан робочого дерева.
- `reassessment_triggers` підказують, коли зупинити поточний план. Дозволено не більше одного повторного Assessment після суттєвої зміни вимог, виявлення ширшого scope/нового обмеження або повторної невдачі перевірки. Спочатку зафіксувати новий факт і перевірити, чи досить локального gate. Не пересилати назад весь transcript, diff чи результат попередньої оцінки.


## 8. Маршрутизація та стратегії

| Рішення | Власник і правило |
| --- | --- |
| Workflow | Task Assessment рекомендує `strategy` і stages. Явно задана стратегія має пріоритет у межах підтримуваного сценарію й політики. За суперечності з отриманим DAG зупинити керований запуск і дати конкретне уточнення або ручний шлях. |
| Роль | Plugin відображає відомий `role` на OpenCode agent. До запуску перевіряє, що роль дозволена і відповідає типу дії. |
| Lane | Пріоритет після permissions, policy і capabilities — сумісний явний вибір користувача, `recommended_lane`, потім сконфігурована сумісна free альтернатива для ролі. Відхилений явний вибір пояснити без мовчазної заміни. |
| Конкретна модель | Gateway вибирає deployment усередині lane. `free-llm/<lane>` — стабільний ID OpenCode між planner refresh. Прямі IDs існують для ручної діагностики. |
| Technical fallback | Gateway вичерпує свій ланцюг. Після цього plugin допускає одну підтверджену альтернативну free lane тієї самої ролі та capabilities. Запис не відтворювати автоматично, якщо є зміни або невідомий статус. |
| Quality escalation | Структурований failed gate чи підтверджений брак capability. Можливі сильніша free lane, одна цільова правка або запит на premium. HTTP 429/5xx самі не відкривають premium. |

Порядок допуску — permissions і workspace scope → бюджет і policy → доступність і capabilities → явний вибір → рекомендація → free альтернатива. Явний premium model ID переводить етап у ручний checkpoint, якщо політика його допускає.

| Стратегія | Рекомендований ланцюг | Автоматична частина |
| --- | --- | --- |
| `direct` | Одна нативна сесія через `code` або перевірену `lane`. | Для `/fl-run` виконати один рекомендований етап. Звичайний запит лишається нативним без assessment і coordinator call. |
| `plan_execute` | Read-only план `plan` або сумісна `strong` → реалізація `code` → validation за контрактом етапів. | Рольова модель для кожного етапу, залежності та blocker gate. |
| `research_synthesis` | До двох незалежних read-only етапів → синтез `plan` або `strong`. | Обмежений паралелізм і findings із джерелами. |
| `implement_validate` | Реалізація `code` → тести → окремий reviewer `review`. | Exit status тестів, review gate, до одного циклу правок. |
| `review_escalate` | Reviewer `review` → `pass`, `changes` або `blocked`. | Ескалація за причиною та запис лише коли задача його допускає. |
| `adaptive` | Валідований DAG із Assessment. | Порядок, межі виконання, reassessment на нових фактах. |

Перші п'ять сценаріїв можна вручну виконати через OpenCode agents і commands. Детермінований adaptive, автоматичні gates, межі retry та скоординоване скасування потребують plugin.

### 8.1. Free-only гарантія та capabilities

`GET /v1/models` показує видимість. `provider.list()` показує можливість вибору в OpenCode. Окремо оператор gateway підтверджує, а gateway надалі забезпечує, що повний граф `alias → deployment → fallbacks` для managed key містить лише `price_class=free`. Перевірка охоплює context fallback, підстановку `lane`, standby, quota fallback і невідомі класи. Capability має залишатися придатною на всіх допустимих fallback або gateway має відмовляти до dispatch. Для базового профілю достатньо text-only, підтвердженого tool calling та консервативного нижнього порога context/output. Відео, зображення, довший контекст або інший protocol потребують власних перевірок.

Спершу використати чинні allowlists і planner policy. Якщо free гарантія для `plan` відсутня, виключити lane з managed profile та використовувати підтверджену `strong`, якщо вона має потрібні capabilities. Якщо чинна конфігурація не дає гарантії, додати server-side enforcement через чинний owner `model-plan`/gateway і покрити транзитивні paid fallback офлайн тестом. Клієнтська capability snapshot використовується для preflight, а server-side invariant утримує тарифну межу навіть між плануванням і викликом. Прострочена або невідома обов'язкова capability → `CAPABILITY_UNVERIFIED`. Початковий TTL snapshot 24 години. За наявності затвердженого публічного capability API узгодити TTL з його даними.

Незалежний review виконується в новій read-only сесії на фактичному diff або файлах, із мінімальним brief. Різні lane IDs не гарантують різні weights. За авторитетною telemetry можна підтвердити, яка фактична модель виконувала етап. Якщо модель збігається і є сумісна альтернатива, поміняти lane до review. Якщо metadata немає, звітувати про незалежність сесії та невідому різноманітність моделей.

## 9. Політика premium

| Політика | Поведінка |
| --- | --- |
| `free_only` | Лише підтверджені free routes. Без необхідної free capability повертає `blocked`. |
| `free_first`, default | Free на всіх придатних етапах. Premium checkpoint доступний після failed gate, обґрунтованого ризику з потрібною якістю або браку capability. Оцінка complexity сама по собі не відкриває checkpoint. |
| `balanced` | Один ранній checkpoint для плану або review можливий за підтвердженої неоднозначності, високого наслідку помилки або економії повторних проходів. Реалізація за замовчуванням free. |
| `quality_first` | Окремі premium checkpoints для плану й фінальної перевірки, якщо вони дають різні докази. Визначені механічні дії залишаються free. |

**Підтвердження — явний запуск користувачем у нативній OpenCode-сесії.** Plugin видає handoff із run/stage ID, роллю, причиною, рекомендованою або вибраною моделлю, можливими витратами, вхідними даними, межами дій та free альтернативою, коли вона існує. Користувач запускає цей конкретний brief у окремій сесії з явно вибраною моделлю. Після цього `/fl-resume <run-id> <stage-result-json>` передає стислий результат із доступним посиланням на сесію або позначає, що дані надав користувач. Plugin знову перевіряє stage schema та докази. `premium_required` без завершеного checkpoint блокує залежні етапи. `premium_preferred` допускає відповідну free альтернативу за політикою. Default — до двох premium handoff на run. Підтвердження в такому режимі стосується цілого етапу. Внутрішні tool turns і допоміжні виклики підпорядковані конфігурації ручної сесії. Точна межа грошей застосовується на боці авторизованого provider.

Managed profile допускає лише авторизований free provider, free coordinator model, free `small_model` і free title/summary/compaction. Pilot перевіряє фактичний merge та поведінку допоміжних викликів. Оригінальний профіль користувача доступний для звичайної роботи й ручного premium. `chat.message`, `permission: always`, текст із репозиторію чи відповідь Assessment не утворюють людського дозволу на premium.

OpenCode V1 документує підключення OpenAI через ключ та інтерактивні способи входу, зокрема legacy Codex sign-in. Спосіб та доступну модель перевірити в цільовій версії й обліковому записі. У поточному auth store запис `openai` має тип `api`, `github-copilot` — `oauth`. API billing OpenAI і підписка ChatGPT окремі. Використовувати штатний provider-native sign-in або окремий офіційний API key. Не переносити сесійні tokens та browser cookies у gateway чи plugin. [OpenCode Providers V1](https://opencode.ai/v1/docs/providers/) · [OpenAI billing](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform).

## 10. Агенти, skills і commands

| Agent | Ролі | Мінімальні permissions |
| --- | --- | --- |
| `fl-coordinator`, primary | Вхід `/fl-run`, blockers, підсумок | Integration tool і, якщо потрібно, вузьке читання. Bash, edit, task і сторонні MCP заборонені. Model pin — перевірена free tool-capable lane. |
| `explore`, нативний | scout / `explorer` | `read`, `glob`, `grep` у scope. Заборонені edit, bash, task, external directory і сторонні MCP. Поведінку session overrides перевірити smoke. |
| `fl-planner`, subagent | `planner`, `architect`, `researcher`, `analyst`, `reporter` | Read-only. Для research — лише дозволений пошуковий tool без side effects. |
| `fl-implementer`, subagent | `implementer`, debugger для виправлення | Read і edit тільки в заданому workspace scope. За замовчуванням bash deny. |
| `fl-reviewer`, subagent | `reviewer`, tester, debugger для діагностики | Read-only для review. Для tester окрема сесія того самого агента з точковим дозволом на команди перевірки або нативним `bash: ask`. |

`build` і `plan` доступні для ручних етапів. Команди задають agent, короткий prompt і відомі межі. `steps` обмежує agentic iterations хоста. Прив'язку до кількості upstream HTTP запитів не заявляти.

| Робота | Реалізація |
| --- | --- |
| Assessment і handoff | Спільний skill описує metadata, `basis`, blockers і формат handoff. Plugin має HTTP, schema, межі та результат. |
| Codebase exploration | Нативний `explore` плюс короткі правила selective reading у skill планування. |
| Architecture research і implementation planning | Один skill зі схемою evidence, scope, залежностей і acceptance criteria. |
| Safe refactoring і debugging | Спільний skill реалізації та повторне використання `debug-failure` за доступності. |
| Testing і verification | `verify-change` після перевірки сумісності або еквівалентний skill. Команди й exit status отримувати з native tool. |
| Code review і security review | Один skill з окремими перевірками регресій, security, контрактів і тестів. |

Наявний `free-llm-long-task` орієнтований на серверні rooms. Керовані агенти його не завантажують. `free-llm-helper` придатний для ручних вузьких сесій, а керований маршрут сам виконує stage dispatch.

Дві команди першої версії — `/fl-run <завдання>`, `/fl-resume <run-id> <уточнення або результат>`. Друга продовжує лише відомий run у тому самому workspace/parent session і перевіряє permissions, policy, актуальність diff і статус child. Стандартний Cancel OpenCode передає скасування plugin. За відсутності plugin stages доступні нативно з тим самим handoff.


## 11. Дизайн plugin

| Модуль | Мінімальна функція |
| --- | --- |
| `index.ts` | Реєстрація одного custom tool `fl_orchestrate` з операціями `start` / `resume`, runtime config і `dispose`. Заборонити tools у child. Глобальні chat/permission hooks не використовувати. |
| `assessment.ts` | Typed fetch, auth, timeout, content limits, JSON/schema validation, single-flight й невеликий TTL cache. Один serialization boundary. |
| `runner.ts` | Run record, топологічний порядок, permission/model admission, Session API, concurrency, cancellation, revision budget і terminal states. |
| `contracts.ts` | Config, workflow document і evidence schemas, version allowlists і стабільні error codes. |

Шлях виконання однієї команди:

1. `fl_orchestrate` бере workspace та session із `ToolContext`, а не з agent arguments. За `session.message` відновлює parent user message через `AssistantMessage.parentID` і перевіряє власний command envelope. У tool args передавати тільки `op` і посилання на поточний run. Текст і режим `read|write` читаються з канонічного command payload. Нативний command prompt повинен у smoke зберігати цей envelope без shell expansion. Пропущений, неоднозначний або згенерований не в coordinator message envelope → `OUT_OF_SCOPE`.
2. За потреби читає доступні в OpenCode logical IDs і перевіряє free profile. Рівно один Assessment на initial brief. Для простого завдання нативний ввід поза командою не тригерить цей шлях. Повторний виклик tool для того самого user message повертає стан наявного run.
3. Перевіряє DAG і scope. `direct` у поточному engine може містити додатковий risk review, тому треба зберегти залежності документа. `research_synthesis` з engine задає `research` після `exploration`; паралельність лише для вузлів без залежності. Єдиний специфічний capability із поточного engine — `advanced_reasoning`; для нього потрібна затверджена server evidence. Для tool-using ролей додатково потрібен перевірений tool calling. Assessment іноді позначає простий planning stage як `implementer`. Без явного write режиму виконувати такий stage через read-only `fl-planner`, або блокувати, якщо справді потрібен запис. Ця перевірка є permission gate.
4. Створює дитину з `parentID`, directory та явним обмежувальним permission ruleset. Встановлює обраний agent/model до `session.prompt`, додає короткий handoff. Одночасно до двох незалежних read-only сесій. Запис відбувається послідовно, максимум один writer на workspace серед managed runs. Правило не блокує сторонній редактор, тому зміна робочого дерева поза очікуваною сесією інвалідовує результат перевірки. Git worktree fan-out не потрібен у першій версії.
5. Читає assistant `info.error`, фінальні parts і, де доступно, `info.structured` та `session.diff`. HTTP 200 не прирівнюється до успіху етапу. Перевіряє докази й заповнює next stage. Якщо Structured Output для lane не проходить smoke, приймати один JSON object із final text без додаткового LLM-ремонту. Невалідний результат → `INVALID_STAGE_OUTPUT`. За відсутності перевірених diff/exit evidence результат позначається як `unverified` і не проходить обов'язковий gate.
6. При abort/timeout зупиняє admission нових етапів, перериває HTTP fetch і викликає `session.abort` для кожної активної дитини. Через `session.status` та останнє повідомлення перевіряє terminal state. Для невідомого або незупиненого writer блокує нові записи в цьому workspace до ручної звірки. Abort не відкочує виконані зміни. `dispose` виконує той самий шлях із bounded deadline.

### 11.1. Конфігурація plugin, schemaVersion 1

Інтеграційний config належить довіреному глобальному профілю. У project config допускаються лише явно погоджені scope і test commands, без credentials, transport overrides, інших providers чи ширших permissions. Приклад ілюструє структуру. `enabled` за замовчуванням `false`.

```json
{
  "schemaVersion": 1,
  "enabled": false,
  "policy": "free_first",
  "assessment": {
    "url": "https://assessment.example.com/v1/task-assessment",
    "tokenEnv": "FREE_LLM_ASSESSMENT_TOKEN",
    "mode": "heuristic",
    "timeoutMs": 6000,
    "cacheTtlSec": 300
  },
  "generation": {
    "providerId": "free-llm",
    "coordinatorLane": "code",
    "smallLane": "fast",
    "lanes": {
      "code": "code", "strong": "strong", "plan": "plan", "review": "review", "fast": "fast"
    },
    "roleAlternates": {
      "planner": ["strong"], "architect": ["strong"], "reviewer": ["strong"], "implementer": ["strong"]
    },
    "capabilityMaxAgeSec": 86400
  },
  "limits": {
    "parallelReadStages": 2,
    "maxStages": 8,
    "maxStageAttempts": 2,
    "maxQualityRevisions": 1,
    "maxReassessments": 1,
    "maxPremiumCheckpoints": 2,
    "runTimeoutMs": 1200000,
    "stageTimeoutMs": 300000
  }
}
```

Відсутній capability snapshot або відсутня lane в ньому → `CAPABILITY_UNVERIFIED`. Для першої версії операторський snapshot можна зберігати у довіреному глобальному профілі й перевіряти локально. Формат: `{schemaVersion:1,gatewayOrigin,generatedAt,lanes:{[name]:{priceClass:"free",toolCall:boolean,contextTokens:number,outputTokens:number,capabilities:string[]}}}`. `gatewayOrigin` має збігатися з origin фактичного provider, `generatedAt` — UTC ISO 8601 у межах `capabilityMaxAgeSec`. Значення для lane описують мінімум усіх її дозволених fallback. Якщо evidence про `advanced_reasoning` відсутні, capability не оголошується. Snapshot не замінює серверний enforcement.

Невідомі config properties → startup validation error лише для managed tool. Перевірити HTTPS URL, exact origin, схему і допустимі діапазони, існування всіх зареєстрованих agent і model IDs. Managed profile із фактично ввімкненим стороннім provider не запускається. Окремий local CLI profile має застосувати allowlist до старту моделі `fl-coordinator`; preflight plugin є додатковою перевіркою, що може спрацювати після coordinator call. До пілота підтвердити в ізольованому конфігураційному середовищі precedence для `OPENCODE_CONFIG`, project config та env. Системна політика користувача і permissions не послаблюються. Credentials дістаються за посиланням, без запису секретів у config/logs.

Scope default — read-only. Для запису `/fl-run --write <завдання>` у довіреному workspace з коренем і шляхами, дозволеними нативною політикою. У довіреній конфігурації плагіна `writePaths` задає точні шляхи файлів від кореня worktree, наприклад `["src/parser.js"]`. Порожній список блокує керований запис. Зміна дозволеного файлу потребує нативного підтвердження OpenCode, а плагін його не надсилає. Subagent не може прийняти довільний root або змінити permission через output. Відмовляти для traversal, зовнішніх директорій, symlinks за scope, metadata, credentials і tooling config поза user scope. У разі невідомого пріоритету permission merge відключити керований запис. Вибір `--write` сам по собі не змінює нативні дозволи.

### 11.2. Stage result і quality gates

Мінімальний контракт `StageResult`: `stageId`, `status: pass|changes|blocked`, `summary` до 1 200 символів, `evidence[]` до 12 елементів (`kind: file|test|source|diff`, `ref`, `observation`), `findings[]` до 10 із `severity`, `file`/ `source`, `message`, `proposedFix`, та `unverified[]`. Для planning додати `scope[]`, `steps[]` й `acceptance[]`; для implementer — `changedPaths[]`; для tester — список `{command, exitCode, status}` з `status: passed|failed|skipped`. Schema звіряє відомий stage ID, типи, відносні файлові шляхи та кількість записів. Докази від моделі є кандидатами; виконані команди, exit status і фактичні зміни підтверджуються native tool/session evidence.

Для автоматичних перевірок у довіреному профілі задають `testCommands` як список точних команд, наприклад `["node --test"]`. Керований tester працює в каталозі проєкту й не отримує дозволу на інші команди; OpenCode зберігає штатний ask-підтверджувач. Результат береться з нативного запису кожної точної shell-команди і її exit code. Коли всі налаштовані команди завершилися, runner просить OpenCode зупинити дочірню prompt-сесію і приймає докази лише після підтвердженого abort; фінальна JSON-відповідь моделі не потрібна. Непідтверджена зупинка лишає етап незавершеним і закінчується штатним timeout. Якщо план запису не містить потрібних етапів, він доповнюється tester для налаштованих команд і незалежним reviewer після останнього запису. Reviewer має нативним інструментом прочитати всі файли з перевіреного diff. Відсутні записи інструментів, невиконані перевірки або незакриті зауваження блокують статус `done`.

- План пропускається до реалізації після визначення scope, acceptance і розв'язання blocking questions. Для research перевіряти наявність джерела та відділяти спостереження від висновків.
- Реалізація проходить gate після зчитування фактичного diff або підтвердження відсутності потрібних змін. Відхилення від scope зупиняє запис. Якщо правки розширили задачу, потрібне коротке уточнення або reassessment.
- Exit code 0 підтверджує лише виконану перевірку. Пропущені чи недоступні команди лишаються видимою прогалиною. Невідомий або неповний результат обов'язкового тесту блокує `passed`.
- Independent review для кожного managed change середнього/високого ризику. Якщо у валідованому серверному DAG після write немає reviewer, заявлений користувачеві quality gate виконується як один локальний verification stage, у межах `maxStages`. Це правило подання результату, а не дублювання scoring або stage policy.
- Після `changes` з доказом і наявним write дозволом — до однієї цільової ревізії та повторний review цього diff. Після другої невдачі — `blocked` або ручний premium checkpoint. Без режиму запису — повернути findings. Не повторювати завершені незалежні етапи на незміненому input.

## 12. Безпека, відмови й надійність

| Умова | Дія |
| --- | --- |
| Prompt injection у brief, repo, MCP, відповідь engine | Усі ці тексти залишаються даними. Лише локальний config визначає actions/paths, permissions, URLs і model mapping. Для assessment передавати мінімізований task brief і allowlisted metadata. |
| Ненавмисний витік | Заборонити .env, credential files, secret refs, transcript і повні diff у Assessment payload або telemetry. Редакція відомих token shapes і відмова від автоматичного надсилання за невизначеності. Не логувати заголовки, response bodies, raw errors. |
| Нескінченні цикли | Coordinator tool доступний тільки root managed agent; child `task` і `fl_orchestrate` deny. Серверний recursion guard і один assessment на кореневий brief. Ліміти на stages, agent steps, retries, reanalysis, deadline та output. |
| Паралельний запис | Один managed writer на workspace, read-only parallelism до двох. Після часткової правки інспектувати diff та статус до будь-якої нової спроби. |
| Permissions mismatch | Callback і SDK permissions не розширюють фактичну політику. `ask` залишається дією користувача. Агент не може сам розблокувати власний tool. Незареєстровані або привілейовані project plugins вимкнути/відхилити в managed profile. |
| 401/403 | Повідомити про auth/scope. Без retries, обходів credentials або підвищення прав. |
| 400/413/415, unknown schema, bad JSON | Один зупинений assessment із code і повідомленням. Залишити звичайний native режим. Не підставляти chat-completion чи схожий JSON. |
| 429, gateway timeout чи 5xx | Для Assessment перейти до degraded path після одного виклику. Для generation врахувати вичерпання server chain та `Retry-After`; максимум одна інша сумісна free lane, якщо fail-before-effects і в межах загального run deadline. |
| Скасування або невідомий статус | Abort дочірніх sessions і зупинка плану. При невідомих побічних діях ручна звірка. Жодного silent replay чи reassessment. |
| Assessment unavailable, але free generation є | Ручний режим через підтверджені free agents або один керований `direct` етап за явного запиту та відомого scope. Немає локального дубліката Task Assessment або автоматичних правок після неоднозначної оцінки. |
| free-llm недоступний повністю | Зупинити managed run із поточним handoff. Інший підтверджений free provider доступний у звичайній нативній сесії за вибором користувача. Автоматичний premium fallback відсутній. |

## 13. Токени, контекст і кешування

- **Handoff.** До 1 200 токенів за замовчуванням: ціль, обмеження, прийняті рішення, до 12 file:line/source refs, змінені файли, результати тестів, відкриті питання. Reviewer читає реальні зміни й відповідні файли. Біографія всієї сесії, пояснення попередніх агентів і повний transcript не передаються.
- **Stable prefix.** Незмінні системні інструкції, послідовність tool schemas і короткий role prompt перед динамічними даними. Session ID, timestamps, модельну telemetry і змінні рішення не вставляти в початок статичного prompt. Сукупний prefilling може змінитися після router failover, зміни provider, tool set, skill або compaction.
- **Читання і бюджети.** `glob`/`grep` перед точковим читанням ranges, об'єднання посилань для тих самих path/range, `read` лише після сигналу про потрібний файл. Для section output початкові орієнтири 1 200 tokens для plan/summary і 1 600 для review, з перевіркою provider limits. Від логів передавати exit status, короткий хвіст до 4 KiB і посилання на native output. Agent step defaults 4 для read-only, 12 для implementer, 6 для reviewer, з уточненням після smoke. Не гарантувати ці цифри як upstream spend cap.
- **Compaction.** Короткі stage sessions знижують потребу в переказах. Керованому профілю залишити нативні `auto`/`prune` до появи вимірювань, а output reserve задавати на рівні перевіреного model limit. `session.summarize` використовувати лише для довгої сесії за потреби. Обов'язкові докази й state записувати поза agent transcript у run record. Не додавати custom compact hook до базового релізу.
- **Assessment reuse.** In-memory кеш 5 хв, до 64 записів, single-flight на normalized brief + workspace identity + config/version allowlist + mode + явні constraints + перевірені facts і diff/scope fingerprint за наявності. Кешувати лише валідні успішні результати без auth/transport errors. Інвалідовувати за reassessment trigger, зміною вимог чи policy. TTL не замінює snapshot capability freshness. Серверний `heuristic` не витрачає LLM tokens.
- **KV/prompt cache.** Це властивість провайдера, протоколу, моделі й точного prefix. OpenAI API описує cache eligibility і usage, LiteLLM нормалізує `usage.prompt_tokens_details.cached_tokens` для підтримуваних маршрутів. Cache breakpoints для інших провайдерів залежать від adapter, тож підтримку native Anthropic не переносити на `@ai-sdk/openai-compatible` без тесту. У core є cache telemetry `cache_share.py`, `room_sticky` для визначених caller classes і `session_header`. Наявність коду не підтверджує cache hit/stickiness для workstation key. Не планувати KV reuse між сесіями, різними providers, model IDs чи deployment без спостереження. Cache warming не потрібен.
- **Вимірювання.** Порівняти звичайний native direct і managed шлях на однакових задачах. Збирати count викликів за роллю, input/output/cache read/write, p50/p95 latency, retries, validation pass rate і преміальні handoff. Якщо cached tokens не звітуються, ставити `unknown`. Вмикати зайві skills, cache knobs або `auto` Assessment лише після виміряної користі.

[OpenAI Prompt Caching](https://developers.openai.com/api/docs/guides/prompt-caching) · [LiteLLM Prompt Caching](https://docs.litellm.ai/docs/completion/prompt_caching) · [OpenCode V1 Config](https://opencode.ai/v1/docs/config/) · [Cache telemetry core](../../litellm/cache_share.py).


## 14. Специфікація впровадження

| Рівень | Вимоги |
| --- | --- |
| **MUST** | Нативний шлях для звичайних запитів. Окремий аутентифікований Assessment API над чинним engine, один initial HTTP виклик, strict schema, нуль LLM completions у default heuristic. У managed профілі — free-only gateway invariant, SDK execution, read-only default, послідовний запис, незалежний review, bounded retries і cancel. Жодної залежності від Studio або автоматичного premium. |
| **SHOULD** | Перевикористати нативний `explore`, сумісні `debug-failure` і `verify-change`. До двох незалежних read-only jobs. Затвердити `auto` лише після україномовного benchmark і перевірки free classifier. Додати latency, token/cache telemetry і telemetry фактичних моделей за наявності. |
| **OPTIONAL** | MCP tool `analyze_task` у core для інтерактивного виклику. Автоматизований premium handoff із явною автентифікованою дією людини після перевірки публічного host API. Worktrees або custom compaction hooks лише після виміряної потреби. |

Послідовність для етапу 2:

1. Ізольований профіль Windows OpenCode 1.19.5 із stub OpenAI provider і stub Assessment. Зафіксувати V1 SDK contract, мінімальні plugin hooks, порядок effective permissions і cancellation. Зіставити версії пакета й поведінку хоста перед вибором pin.
2. Зареєструвати в core окремий Assessment route з auth, schema та error/deadline contract. Використати наявний engine і належний HTTP host. Якщо з'являється installable file/unit, застосувати manifest і правила core. Офлайн і staging тести використовують heuristic.
3. Перевірити транзитивні price/capability гарантії lane на шлюзі. Пройти staging smoke із protected virtual key, streaming і tool calls. Якщо якась lane порушує межу, відхилити її. Склавши capability snapshot, увімкнути тільки тестовий профіль.
4. Реалізувати agents, commands, plugin tool і run state. Спочатку один read-only child, потім write і validation, cancellation, premium handoff і адаптивний DAG. Перевірити, що звичайний нативний шлях не перехоплюється.
5. Пройти матрицю приймання в ізольованому checkout. Windows є первинною ціллю, WSL перевіряється окремо, якщо він потрібен як хост OpenCode. При несумісності хоста лишається нативний manual flow; при недоступності Assessment діють умови розділу 12. Етап 3 звіряє реалізацію з цим документом.

## 15. Критерії приймання та матриця тестів

| Перевірка | Fixture / дія | Прохід |
| --- | --- | --- |
| Host/SDK | Бінарник 1.19.5, ізольований config, mock providers | `create(parentID, permission)`, `prompt(model, agent)`, `message`, `diff`, `abort` працюють у правильному directory зі штатним server auth. |
| Native direct | Звичайний prompt і `/fl-run` | Перший шлях дає 0 Assessment і 0 plugin children. Другий робить один initial Assessment. Повтор tool для того самого user message не дублює запуск. |
| Task Assessment | Auth, valid, schema drift, bad JSON, recursion, розмір, gateway model-style body, timeout, quota | Успіх лише з документом v1.1. 401/403 не запускають engine. Немає Assessment викликів через `/v1/chat/completions`. Heuristic дає 0 LLM completions. |
| DAG | По fixture кожної стратегії, цикл, невідома роль, direct + review, serial research | Стабільний порядок, максимум два паралельні read-only child. Невалідний документ не запускає сесію. Залежні вузли не виконуються одночасно. |
| Lane і routes | Зміна head, context fallback, paid tail, `included`, unknown і stale capabilities | Alias стабільний. Заборонені класи відсікаються server-side по всьому graph. Прострочені дані блокують обов'язковий capability gate. |
| Permissions | Неправильна write роль, project override, edit поза scope, symlink, дозволи child, recursion | Жодного небажаного запису чи підвищення прав. Лише один managed writer. Native `ask` ніколи не підтверджується plugin. |
| Validation | Failing test, сфальшовані exit/path дані, invalid response, неповний diff | Фактичні докази обов'язкові. Незалежний reviewer read-only. Максимум одна ревізія, після якої невиконаний gate лишається blocked. |
| Premium | 4 policies, high complexity, fallback, configuration override, title/summary/compaction | У managed profile 0 premium dispatches. Handoff лише за правилами policy. Без explicit user-run checkpoint `premium_required` блокує залежні етапи. |
| Retry/cancel | Timeout до й після запису, 429, cancel parent і dispose | Максимум одна безпечна альтернатива. Усі child отримують abort, partial state відстежується, silent replay відсутній. |
| Дані | Secret-shaped input, redirect, raw gateway error | До Assessment і журналів не витікають credentials, повний diff чи transcript. Redirect не виконується. |
| Деградація | Assessment вимкнено, gateway вимкнено, SDK permissions несумісні | Native шлях зберігається. Managed tool повертає конкретну причину. Не виникають автоматичні правки чи premium. |
| Економія | Однакові simple fix, multi-file, research і review у native та managed | Є фактичні counts, latency, cache metrics або unknown і якісні gates. Звичайний simple path не має оркестраційного overhead. |

Пілот приймається після host smoke, no-premium invariant, permissions matrix й одного end-to-end сценарію `plan → implement → validate → review` на тестовому checkout. Потрібні офлайн fixtures для backend і mock providers. Production credentials, реальні premium-виклики та Studio до критеріїв не входять.

## 16. Ризики та межі перевірки

| Ризик | Спосіб закриття |
| --- | --- |
| 1.18.35 локальні типи проти 1.19.5 runtime | Mock smoke для SDK, permission merge, `ToolContext.messageID`, command payload, normalized scope, tool evidence і abort. Перехід на OpenCode V2 — окрема зміна. |
| Окремий Assessment endpoint | Core handler існує; зареєстрований маршрут, ingress, scopes і фактичний доступ потребують staging. Перевірити 200/401/403 без prompt, який потребує LLM. |
| Windows MCP config | Ізольовано перевірити `mcp.servers` за V1 schema. Managed test обходиться без стороннього MCP. |
| Доступність lane | Read-only snapshot показав конфігурацію, socket policy заблокувала прямий `GET /v1/models`. Перевірити key visibility, health і досяжні price classes з реального клієнта. |
| Тариф і fallback | `included` споживає підписний ресурс. Права на alias або планувальний порядок не підтверджують free-only. |
| Capability і model diversity | Свіжий джерельний snapshot та enforced gateway policy необхідні для обов'язкових властивостей. Модель за alias може змінитися. |
| Україномовна евристика | Прогнати підтримувані brief і порівняти heuristic/auto з очікуваним strategy, blockers та stages до ввімкнення `auto`. |
| Невідомий стан після crash | In-memory record не відновлюється. Звірити child/інструменти й робоче дерево до нового запису. Залишити користувачеві короткий handoff. |
| Premium entitlement і billing | Встановлені записи авторизації не підтверджують право на конкретну модель. Перевірити штатний sign-in і billing class перед ручним premium. |

### Додаток А. Windows OpenCode model IDs для провайдера free-llm

Це знімок локальної декларації. Фактична видимість, тариф маршруту та доступність на момент виклику перевіряються окремо.

| Група | Model IDs |
| --- | --- |
| Логічні | `agent`, `bulk`, `code`, `fast`, `lane`, `plan`, `reasoning`, `review`, `strong` |
| cloudflare | `cloudflare:@cf/meta/llama-4-scout-17b-16e-instruct`, `cloudflare:@cf/moonshotai/kimi-k2.6` |
| google | `google:gemini-2.5-flash`, `google:gemini-3-flash-preview`, `google:gemini-3-pro-image`, `google:gemini-3.1-flash-lite`, `google:gemini-3.1-flash-lite-image`, `google:gemini-3.5-flash`, `google:gemini-3.5-flash-lite`, `google:gemini-3.6-flash`, `google:gemini-3.7-flash`, `google:gemma-4-26b-a4b-it`, `google:gemma-4-31b-it` |
| groq | `groq:openai/gpt-oss-120b`, `groq:qwen/qwen3.8-27b`, `groq:whisper-large-v3-turbo` |
| hetzner | `hetzner:qwen3.8-27b` |
| kilo | `kilo:cohere/north-mini-code:free`, `kilo:nvidia/nemotron-3.5-super-vl:free` |
| llm7 | `llm7:codestral-latest`, `llm7:glm-5.3-flash` |
| nim | `nim:deepseek-ai/deepseek-v4-pro`, `nim:deepseek-ai/deepseek-v4.1-flash`, `nim:meta/muse-glimmer-30b`, `nim:minimaxai/minimax-m3`, `nim:nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`, `nim:nvidia/nemotron-3-ultra-550b-a55b`, `nim:nvidia/nemotron-3.5-super-vl-120b-a12b`, `nim:stepfun-ai/step-5-preview`, `nim:z-ai/glm-5.3-flash` |
| ollama | `ollama:granite4:tiny-h` |
| opencode-go | `opencode-go:beam-free`, `opencode-go:longcat-2.5-free` |
| openrouter | `openrouter:nvidia/nemotron-3-ultra-550b-a55b:free`, `openrouter:openrouter/free`, `openrouter:recursive/flint-v1.0:free` |

