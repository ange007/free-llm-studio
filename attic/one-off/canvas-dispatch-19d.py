"""Hand `kontrl-test-19d-console-commands` to a canvas agent.

Third dispatch, and the brief carries what the first two got wrong (see canvas-followup.py): how a
command is actually run here, and a hard task boundary. Two extra things learned from those runs are
folded in below — do not close on red, and do not invent database rows the seeder already made.

    ssh root@192.168.1.152 "pct exec 109 -- python3 -" < canvas-dispatch-19d.py
"""
import json
import urllib.request

BASE = 'http://localhost:8000'

# `agent_profile_id` is the profile's **UUID**, not its name: a name gives
# `422 uuid_parsing … found 'k' at 4`. Looked up by name so a rebuilt profile keeps this working.
PROFILE_NAME = 'backend'


def profile_id(name):
    with urllib.request.urlopen(f'{BASE}/api/agent-profiles', timeout=30) as response:
        profiles = json.load(response)['profiles']

    for profile in profiles:
        if profile['name'] == name:
            return profile['id']

    raise SystemExit(f'no profile named {name}: {[p["name"] for p in profiles]}')

TASK = r"""Задача: `kontrl/docs/TASKS/kontrl-test-19d-console-commands.md` - прочитай її першою, у ній
умова приймання й правила.

Коротко: із восьми консольних команд kontrl тестами згадані **дві**. Команди виконуються за
розкладом, без людини, тож їхні поломки тихі за визначенням: не прийде лист, не закриється зміна.

Що мусить бути в кожному тесті - **дві** перевірки, і друга важливіша:

1. команда робить свою роботу (на підготовленому стані змінює те, що має);
2. **повторний запуск не подвоює зробленого.** Це вже коштувало: неідемпотентна сівалка створювала по
   два примірники кожного об'єкта, і три прогони e2e падали на `strict mode violation: resolved to 2
   elements`. Команда з таким дефектом надішле два листи.

Час - **параметр, а не годинник**: `Carbon::setTestNow()`. Інакше тест нестабільний раз на добу.

Починай з `NotifyTaskSlaBreached` - у ній `chunkById`-замикання на 71 рядок, найдовша серверна функція
проєкту, і вона надсилає людям листи.

---

Як тут запускають - конкретно, бо на цьому спіткнулись обидві попередні спроби:

* тести:  `sk-run tests kontrl` (аргумент після проекту - фільтр, напр. `tests kontrl Console`)
* збірка: `sk-run npm kontrl build`

Через serverkit-mcp це відповідні інструменти; іншого способу виконати щось на хості застосунків немає,
і шукати його не треба. `sk-run` - білий список, тож довільна команда не пройде, і це навмисно.

**База розробки вже засіяна.** Ролі (`admin`, `root`, `user`), тарифи й компанії там існують.
`Role::create(...)` або впаде на унікальності, або створить другу роль з іншим `guard_name`, якої
посередник ніколи не перевіряє. Треба `firstOrCreate` з guard `api`. Свої дані створюй фабриками й під
`DatabaseTransactions`.

**Межа задачі - тверда.** Правити можна тільки те, що ця задача називає: тести команд і, якщо без цього
не обійтись, самі команди. Якщо здається, що поруч щось не так - це **окрема задача** у `docs/TASKS/`,
а не правка мимохідь. Одна з попередніх спроб змінила маршрути автентифікації в проєкті, де мала
правити дві сторінки; такі зміни відкочуються цілком, разом із корисною частиною.

**Не закривай задачу на червоному.** Попередня спроба перенесла файл у `done/`, лишивши чотири
провалених тести - і один із них провалювався через одинарні лапки в рядку запиту
(`'/api/admin/tariffs/{$tariff->id}'`), тобто взагалі не перевіряв те, що обіцяв. Перед тим як писати
нотатку, прогін мусить бути зелений, а число тестів - більшим за попереднє.

У кожному файлі тестів - докблок на одне-два речення про те, **що саме він захищає** (не переказ назви
методу). Зразок: `tests/Feature/Middleware/SecurityHeadersTest.php`.

Коли `sk-run tests kontrl` зелений: допиши в кінець файлу задачі нотатку з числами до/після
(`node libs/@foundation/tools/test-gaps.cjs`) і зупинись. **Не комітити.**"""


def create():
    payload = {
        # Without `workspace` the API answers 422 — it will not guess where the work happens.
        'workspace': {'kind': 'LocalWorkspace', 'working_dir': '/workspace/kontrl'},
        'agent_profile_id': profile_id(PROFILE_NAME),
        'initial_message': {
            'role': 'user',
            'content': [{'type': 'text', 'text': TASK}],
        },
        'max_iterations': 300,
        'stuck_detection': True,
        'autotitle': True,
        'tags': {'source': 'operator-dispatch', 'task': 'kontrl-test-19d-console-commands', 'project': 'kontrl'},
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
        # The 422 body names the field it did not like — printing it beats guessing at the schema.
        raise SystemExit(f'{error.code}: {error.read().decode()[:800]}')

    # A conversation created WITH an initial message starts itself — POST /run here answers 409.
    print('conversation:', body['id'])
    print('status:', body.get('execution_status'))


create()
