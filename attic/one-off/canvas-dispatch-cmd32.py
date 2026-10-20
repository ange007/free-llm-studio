"""Two-phase dispatch: the plan is prepared here, the agent only executes it.

The experiment behind this file. Today's three dispatches all handed the agent a task file and let it
work out the shape itself. On `kontrl-test-19d` that cost 8.53M prompt tokens against 38.9K completion
tokens (219:1 — a model re-reading the tree in circles) and three of seven files written against code
that does not exist.

Two things change here, and only two, so the result is readable:

  1. the `reasoning` tier now answers with glm-5.2 (agentic 80.8) instead of nemotron-3-nano-omni
     (agentic 55.4, reasoning 0.0) — see /etc/litellm/config.yaml;
  2. the brief below names **every** symbol, path and command, so nothing has to be recalled from
     memory. Every name in it was verified in the repository first.

Measure afterwards: prompt/completion tokens, whether anything needed rewriting, whether the task was
closed with a run line.
"""
import json
import urllib.request

BASE = 'http://localhost:8000'
PROFILE_NAME = 'backend'


def profile_id(name):
    with urllib.request.urlopen(f'{BASE}/api/agent-profiles', timeout=30) as response:
        profiles = json.load(response)['profiles']

    for profile in profiles:
        if profile['name'] == name:
            return profile['id']

    raise SystemExit(f'no profile named {name}')


TASK = r"""Задача: `kontrl/docs/TASKS/kontrl-cmd-32-digest-has-no-dedup.md`. Прочитай її - там числа й
умова приймання. Нижче готовий план: усі назви в ньому перевірені в репозиторії, вигадувати нічого не
треба.

## Що не так

`reports:client-digest` надсилає клієнтові тижневий звіт і **не має жодного ключа дедуплікації**. Два
прогони в одному вікні - два листи на адресу людини, яка навіть не є нашим користувачем, і два дійсні
підписані посилання на портал по 90 днів кожне.

Сусідні дві команди це вже роблять правильно, і саме з них треба брати взірець:

* `app/Console/Commands/NotifyMissedRoutePoints.php` - `Cache::add("missed-route-points:round:{$roundStart->id}", true, now()->addHours(self::DEDUP_TTL_HOURS))`;
* `app/Console/Commands/NotifyMissedControlVerifications.php` - той самий взірець на id останньої дії.

## Що зробити - конкретно

**Файл:** `kontrl/app/Console/Commands/NotifyClientDigests.php`, метод `handle(ObjectReportService $reports)`.

Там уже є `$to = Carbon::now()` і `$from = $to->copy()->subDays($days)->startOfDay()`. Перед
`Notification::route('mail', $object->client_email)->notify(...)` додай охоронця:

```php
$cacheKey = "client-digest:{$object->id}:{$to->toDateString()}";

if (!Cache::add($cacheKey, true, now()->addDays($days + 1))) {
    continue;
}
```

Три речі, чому саме так:

* **дата межі вікна в ключі** - інакше наступного тижня лист не піде взагалі. Дедуплікація мусить
  розтухати разом із вікном;
* **TTL більший за вікно** (`$days + 1`), а не фіксовані 24 години;
* `Cache::add` повертає `false`, якщо ключ уже є - тобто перевіряти треба **результат**, а не просто
  викликати. Прибери `if (!...)` - і тест на повторний прогін перестане щось означати.

Не забудь `use Illuminate\Support\Facades\Cache;` - його там ще немає.

**Файл:** `kontrl/tests/Feature/Console/NotifyClientDigestsTest.php`.

Там є тест `test_a_second_run_in_the_same_window_mails_the_client_again`, який закріплює **поточну**
(хибну) поведінку. Його треба переписати на протилежне твердження - і додати другий, про наступне
вікно:

1. `test_a_second_run_in_the_same_window_sends_nothing` - два `Artisan::call('reports:client-digest')`,
   очікування `Notification::assertSentOnDemandTimes(ClientDigest::class, 1)`;
2. `test_the_next_window_sends_again` - перший прогін, потім `Carbon::setTestNow(now()->addDays(8))`,
   свіжа дія в новому вікні через наявний хелпер `recordActionAt(...)`, другий прогін, очікування 2.
   У кінці `Carbon::setTestNow()` без аргументів - інакше зсунутий час потече в сусідні тести.

У `setUp()` треба `Cache::flush()` - інакше ключ від попереднього тесту зробить наступний зеленим
даремно. Взірець - `NotifyMissedRoutePointsTest::setUp()`.

## Чим доводити

Спершу перевірка назв, вона за секунду й не потребує vendor:

```
node libs/@foundation/tools/php-grounding.cjs kontrl/app/Console kontrl/tests/Feature/Console
```

Мусить бути `grounding: 0`. Далі:

```
sk-run tests kontrl NotifyClientDigests      # 6 зелених
sk-run tests kontrl                          # 429, не менше
```

І **доведення вимиканням**: прибери `if (!...)` навколо `Cache::add` (лишивши сам виклик) - тест на
повторний прогін мусить почервоніти з «2 замість 1». Поверни назад. Рядки обох прогонів - у нотатку.

## Межі й закриття

Правити **лише** ці два файли. Побачив щось поруч - окрема задача у `docs/TASKS/`, не правка мимохідь.

Задача закривається так: нотатка в кінці файлу задачі з розділом `## Закрито <дата>`, рядками прогонів
(до/після мутації) і числами. Потім перенести файл у `docs/TASKS/done/`. Якщо прогін червоний -
**не закривай**, напиши, що саме червоне. **Не комітити.**"""


payload = {
    'workspace': {'kind': 'LocalWorkspace', 'working_dir': '/workspace/kontrl'},
    'agent_profile_id': profile_id(PROFILE_NAME),
    'initial_message': {'role': 'user', 'content': [{'type': 'text', 'text': TASK}]},
    'max_iterations': 300,
    'stuck_detection': True,
    'autotitle': True,
    'tags': {'source': 'operator-dispatch', 'task': 'kontrl-cmd-32-digest-has-no-dedup',
             'project': 'kontrl', 'experiment': 'prepared-brief+glm-5.2'},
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
except urllib.error.HTTPError as error:
    raise SystemExit(f'{error.code}: {error.read().decode()[:600]}')

print('conversation:', body['id'])
print('status:', body.get('execution_status'))
