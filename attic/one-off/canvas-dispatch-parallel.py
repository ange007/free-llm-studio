"""Two prepared briefs at once: one on kontrl, one on vicus.

Deliberately one task per repository — two agents editing the same tree is how the morning's runs
collided. Both briefs follow the pattern that worked on `kontrl-cmd-32`: exact files, exact commands,
a hard boundary, and a closing rule that needs a run line.

The tier they run on is now the volume model (minimax-m3), which is the right choice for mechanical
work of this shape — the judgement was already done here, in the brief.

    ssh root@192.168.1.152 "pct exec 109 -- python3 -" < canvas-dispatch-parallel.py
"""
import json
import urllib.request

BASE = 'http://localhost:8000'


def profile_id(name):
    with urllib.request.urlopen(f'{BASE}/api/agent-profiles', timeout=30) as response:
        for profile in json.load(response)['profiles']:
            if profile['name'] == name:
                return profile['id']

    raise SystemExit(f'no profile named {name}')


HOW = """Як тут запускають:

* тести:  `sk-run tests <проект> [фільтр]`
* e2e:    `sk-run e2e <проект> [спек]`
* збірка: `sk-run npm <проект> build`
* типи:   `sk-run npm <проект> type-check`

Через serverkit-mcp це відповідні інструменти; іншого способу виконати щось на хості застосунків немає.

**Перед тим як просити прогін** - перевірка назв, вона за секунду:
`node libs/@foundation/tools/php-grounding.cjs` (для PHP) або
`node libs/@foundation/tools/stale-js-imports.cjs <проект>` (після перейменувань файлів).

**Межа задачі тверда.** Правити лише те, що задача називає. Побачив щось поруч - окрема задача у
`docs/TASKS/`, а не правка мимохідь.

**Закриття:** нотатка в кінці файлу задачі з розділом `## Закрито <дата>`, рядками прогонів і числами
до/після, потім перенести файл у `docs/TASKS/done/`. Червоний прогін - **не закривай**, напиши, що
саме червоне. **Не комітити.**"""

TASKS = [
    {
        'project': 'kontrl',
        'task': 'kontrl-test-31-dropdown-race-sweep',
        'text': f"""Задача: `kontrl/docs/TASKS/kontrl-test-31-dropdown-race-sweep.md`.

Дванадцять сценаріїв e2e обирають компанію кліком по `.company-dropdown` і потім спять фіксовані
мілісекунди. Цей взірець уже дав одне нестабільне падіння (`kontrl-test-25`): коли сну не вистачало,
сторінка їхала з нульовим `selectedID`, кнопка лишалась `disabled`, і Playwright чекав 90 секунд, а
звіт казав «кнопки не видно».

Детермінований шлях уже є й перевірений - `tests/e2e/helpers/session.ts`:

```ts
await signIn(page, request, 'user', (company) => company.tariff?.report_access === true);
await signIn(page, request, 'user', 'Company 2');   // якщо потрібна конкретна
```

Він пише вибір так, як його зберігає застосунок (`localStorage['companies']`), тож перегону немає.
Умова **за можливістю тарифу** краща за назву: `/api/user/companies` віддає весь рядок тарифу з
ознаками, і сценарій каже, чого потребує, а не те, як засіяно базу сьогодні. Зразок готовий -
`tests/e2e/act-generation.spec.ts`.

Файли (12): checklist-authoring, issues, map-list-nav, map-picker, phase5-smoke, places-csv-smoke,
service-items-bulk, service-items, task-chat, work-map, work-places, work-tasks-place-form.

**Партіями по три-чотири файли, і після кожної партії - `sk-run e2e kontrl`.** Повний прогін триває
14 хвилин; механічна заміна на дванадцяти сценаріях без прогону - спосіб зробити тихо гірше. Базова
лінія: **140 зелених**.

Дивись, чого саме потребує кожен сценарій: у комментарях зверху вже написано, наприклад
«Company 2 (standard tariff) has service_catalog_access». Це і є умова для `signIn`.

`waitForTimeout` лишається доречним лише там, де він чекає **анімацію** (модалка встигла з'явитись) -
і тоді поруч має бути написано, яку саме. Усюди, де ним підмінили очікування стану, - прибрати й
чекати сам стан (`expect(...).toBeEnabled()`, `toBeVisible()`, `waitForResponse`).

{HOW}""",
    },
    {
        'project': 'vicus',
        'task': 'vicus-ts-40-typescript-migration',
        'text': f"""Задача: `vicus/docs/TASKS/vicus-ts-40-typescript-migration.md`. Наступний шар, не вся задача.

Стан заміряний: у `vicus/resources/js/src` лишилось **26 файлів `.js`** проти 35 `.ts`. Роутер і
сховище вже переведені цілком. Тепер - два найпростіші, самодостатні шари:

1. **`src/navigation/**`** - 8 файлів (`vertical/`, `horizontal/`, `userDropdown.js`). Це масиви
   пунктів меню: тип один, залежностей майже немає;
2. **`src/utils/**`** - 2 файли (`index.js`, `tariffOrderStatus.js`).

Порядок для кожного файла: перейменувати в `.ts`, додати типи там, де вони очевидні з коду, **не
змінюючи поведінки**. `any` - не спосіб замовкнути: незнайома форма це `unknown` і звуження.

**Після перейменувань обов'язково:**

```
node libs/@foundation/tools/stale-js-imports.cjs vicus     # stale: 0, broken alias targets: 0
```

Це найчастіша пастка саме тут: імпорт, який називає файл на ім'я з розширенням, псевдонім у
`tsconfig.json`, виняток у якомусь лічильнику. Той самий лічильник уже тричі ловив поламану збірку.

**Доведення:**

```
sk-run npm vicus type-check     # 0 помилок (зараз 0 - не гірше)
sk-run npm vicus build          # проходить
sk-run e2e vicus                # 59 зелених, без нових провалів
sk-run tests vicus              # 304 зелених
```

У нотатку - числа `.js`/`.ts` до і після та рядки всіх чотирьох прогонів.

{HOW}""",
    },
]

for entry in TASKS:
    payload = {
        'workspace': {'kind': 'LocalWorkspace', 'working_dir': f"/workspace/{entry['project']}"},
        'agent_profile_id': profile_id('backend' if entry['project'] == 'kontrl' else 'default'),
        'initial_message': {'role': 'user', 'content': [{'type': 'text', 'text': entry['text']}]},
        'max_iterations': 300,
        'stuck_detection': True,
        'autotitle': True,
        'tags': {'source': 'operator-dispatch', 'task': entry['task'], 'project': entry['project'],
                 'experiment': 'prepared-brief'},
    }

    request = urllib.request.Request(
        f'{BASE}/api/conversations',
        data=json.dumps(payload).encode(),
        headers={'Content-Type': 'application/json'},
        method='POST',
    )

    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            body = json.load(response)
        print(entry['project'], body['id'], body.get('execution_status'))
    except urllib.error.HTTPError as error:
        print(entry['project'], 'FAILED', error.code, error.read().decode()[:300])
