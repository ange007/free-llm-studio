"""The owner's Telegram command texts (`telegram/commands.py`, `commands_settings.py`) moved into the message catalogue
(`tg.cmd.*`, `tg.settings.*`); in Ukrainian they must read byte for byte what the code printed before.

The expected strings below are the old literals copied from git HEAD before the move. The language is forced to `uk`.
"""
import pytest

import rigcore.common.i18n as _i18n
import rigcore.telegram.commands as C
import rigcore.telegram.commands_settings as S

OLD_HELP = """Місток Telegram ↔ OpenHands.

/new <текст> — почати розмову і привʼязати цей чат
/list — розмови, які є в інтерфейсі
/orphans — те, чого в інтерфейсі вже немає (видалене, службове)
/sync [n] [force] — підтягнути наявні розмови (типово 5), кожну у свій топік;
  force — заново, навіть якщо вже привʼязані
/active <id> (або /use) — привʼязати цей чат чи топік до наявної розмови;\n  без id покаже список готових команд
/history [n] — показати n останніх повідомлень (типово 12)
/reload [n] — перестворити топік і залити історію повністю
/clear [нове завдання] — стиснути історію й почати наступну задачу в цій же розмові
/profile [імʼя] — модель цієї розмови; без імені — основні шість, `/profile paid` — платні, `/profile all` — усі
/confirm never|risky|always — чи питати підтвердження на дії
/yes, /no — відповісти на запит підтвердження
/shot <адреса> — скриншот сторінки з браузера + помилки консолі
/subs — розмови субагентів
/stop, /pause, /resume — керування агентом
/diff [шлях] — змінені файли або diff конкретного файлу
/cost — витрати і токени розмови
/tools [профіль] — які інструменти давати новим розмовам тут
/backend [app|canvas] — на якому бекенді працює цей топік
/lang [uk|en] — мова підказок і нагадувань бота (агенту й у чат); без аргументу — поточна
/project [проекти] — з якими теками працюємо (можна кілька)
/tier [профіль] — закріпити рівень моделі за топіком (без нього рівень підбирається під задачу)
/plan [шлях] — показати PLAN.md (або вказаний файл) з робочої теки
/todo — список задач агента
/status — усе про цю розмову: модель і її роль, профіль, робоча тека,
  статус, пісочниця, скіли, токени, витрати
/models — рівні моделей і денні стелі
/who — до чого привʼязаний цей чат
/unbind — відвʼязати
/close — закрити топік (архів), /delete — видалити топік
У групі-форумі /new сам створює топік під задачу, якщо я адміністратор з правом Manage Topics
/id — показати chat_id і топік
/open — відкрити парування ще для одного чату (10 хв)
/unpair — прибрати доступ цього чату

Кілька розмов одночасно: у групі-форумі кожен топік тримає власну привʼязку,
тому /new або /use в різних топіках стрімлять різні розмови паралельно.

Будь-який звичайний текст іде агенту як повідомлення."""


@pytest.fixture(autouse=True)
def uk(monkeypatch):
    monkeypatch.setattr(_i18n, "lang", lambda: "uk")


@pytest.fixture
def said(monkeypatch):
    out = []
    monkeypatch.setattr(C._notify, "say2", lambda chat_id, thread, text, *a, **k: out.append(text))
    monkeypatch.setattr(C._notify, "say", lambda chat_id, text, *a, **k: out.append(text))
    return out


def test_help_text_is_the_old_help():
    assert C.help_text() == OLD_HELP
    assert "HELP" not in C.__all__ and "help_text" in C.__all__


def test_help_follows_the_language(monkeypatch):
    monkeypatch.setattr(_i18n, "lang", lambda: "en")
    text = C.help_text()
    assert text.startswith("Telegram <-> OpenHands bridge.") and not any("Ѐ" <= ch <= "ӿ" for ch in text)


def test_start_help_says_the_old_text(said):
    C.cmd_start_help("1", "/help", None, "/help", "")
    assert said == [OLD_HELP]


def test_unknown_command_adds_help(said, monkeypatch):
    monkeypatch.setattr(C._records, "binding", lambda chat_id, thread: None)
    C.handle("1", "/nope")
    assert said == ["Невідома команда.\n\n" + OLD_HELP]


def test_projects_hint_counts_the_rest(monkeypatch):
    monkeypatch.setattr(C._git, "known_projects", lambda: ["app", "pkg/a", "pkg/b", "pkg/c"])
    assert C._known_projects_hint(limit=2) == "app, pkg/a, … (4 усього)"
    assert C._known_projects_hint(limit=50) == "app, pkg/a, pkg/b, pkg/c"


def test_rig_check_reasons(monkeypatch):
    monkeypatch.setattr(C._config, "RIG_CHECK_SSH", "")
    assert C.rig_check_now("1") == "RIG_CHECK_SSH не налаштований — нема куди слати перевірку"
    monkeypatch.setattr(C._config, "RIG_CHECK_SSH", "host")

    def timeout(*a, **k):
        raise C.subprocess.TimeoutExpired("ssh", 1)
    monkeypatch.setattr(C.subprocess, "run", timeout)
    assert C.rig_check_now("1") == "перевірка не відповіла вчасно"


def test_rig_check_failure_is_told_to_the_owner(said, monkeypatch):
    monkeypatch.setattr(C, "rig_check_now", lambda chat_id, thread=None: "boom")

    class Now:
        def __init__(self, target, daemon):
            self.target = target

        def start(self):
            self.target()
    monkeypatch.setattr(C.threading, "Thread", Now)
    C.start_rig_check("1")
    assert said == ["Не змогла запустити перевірку: boom"]


def test_check_open_unpair_and_pair_texts(said, monkeypatch):
    monkeypatch.setattr(C, "start_rig_check", lambda *a: None)
    monkeypatch.setattr(C._state, "save_state", lambda state: None)
    monkeypatch.setattr(C._topics, "unbind", lambda chat_id, thread: None)
    monkeypatch.setattr(C._notify, "allowed_chats", lambda: [])
    monkeypatch.setattr(C._access, "pairing_open", lambda: False)
    C.cmd_check("1", "/check", None, "/check", "")
    C.cmd_open("1", "/open", None, "/open", "")
    C.cmd_pair("1", "/pair", None, "/pair", "")
    C.cmd_unpair("1", "/unpair", None, "/unpair", "")
    monkeypatch.setattr(C._notify, "allowed_chats", lambda: ["1"])
    C.cmd_open("1", "/open", None, "/open", "")
    monkeypatch.setattr(C._access, "pairing_open", lambda: True)
    monkeypatch.setitem(C._state.STATE, "paired", ["2"])
    C.cmd_pair("2", "/pair", None, "/pair", "")
    monkeypatch.setitem(C._state.STATE, "paired", [])
    C.cmd_pair("3", "/pair", None, "/pair", "")
    assert said == [
        "Запускаю позапланову перевірку — звіт прийде сюди за кілька хвилин.",
        "Немає доступу.",
        "Парування закрите. Надішли /open у вже привʼязаному чаті — воно відкриється на 10 хвилин.",
        "Розпаровано. Парування знову відкрите для першого /pair.",
        "Парування відкрите на 10 хвилин — надішли /pair з іншого чату.",
        "Цей чат уже спарований.",
        "Спаровано. Цей чат тепер має доступ до агента.\n\n" + OLD_HELP,
    ]


def test_dbreset_says_the_window_and_a_write_failure(said, monkeypatch):
    monkeypatch.setattr(C._fs, "write_json", lambda *a, **k: None)
    C.cmd_dbreset("1", "/dbreset", None, "/dbreset", "5")

    def fail(*a, **k):
        raise OSError("disk")
    monkeypatch.setattr(C._fs, "write_json", fail)
    C.cmd_dbreset("1", "/dbreset", None, "/dbreset", "")
    assert said == [
        "Скидання бази розробки дозволено на 5 хв. Це стосується `migrate:fresh`, `db:wipe` і подібних — "
        "далі агент їх виконає без відмови. Дозвіл згасне сам; `/dbreset 0` закриє одразу.",
        "Не змогла записати дозвіл: disk",
    ]


def test_list_with_and_without_rows(said, monkeypatch):
    monkeypatch.setattr(C._canvas, "all_conversations", lambda n: [])
    C.cmd_list("1", "/list", None, "/list", "")
    monkeypatch.setattr(C._canvas, "all_conversations", lambda n: [{"id": "abcdef0123456789", "execution_status": "running", "title": "t"}])
    monkeypatch.setattr(C._text, "clean_title", lambda c: "Title")
    C.cmd_list("1", "/list", None, "/list", "")
    assert said == ["Останні розмови:\n(немає)", "Останні розмови:\nabcdef01  running    Title"]


def _relay(monkeypatch, binding, awaiting=None):
    monkeypatch.setattr(C._ask, "awaiting", lambda key: awaiting)
    monkeypatch.setattr(C._ask, "set_awaiting", lambda key, what: None)
    monkeypatch.setattr(C._records, "binding", lambda chat_id, thread: binding)


def test_relay_without_binding_and_cancel(said, monkeypatch):
    _relay(monkeypatch, None)
    C.relay_message("1", "hello", None, "")
    _relay(monkeypatch, None, awaiting="new_project")
    C.relay_message("1", "/cancel", None, "/cancel")
    monkeypatch.setattr(C._newproject, "valid_name", lambda name: False)
    C.relay_message("1", "Bad Name", None, "")
    monkeypatch.setattr(C._newproject, "valid_name", lambda name: True)
    monkeypatch.setattr(C._git, "known_projects", lambda: ["shop"])
    monkeypatch.setattr(C._state, "save_state", lambda state: None)
    monkeypatch.setattr(C._records, "binding_for_update", lambda key: {})
    monkeypatch.setattr(C._records, "set_binding_projects", lambda key, projects: None)
    monkeypatch.setattr(C, "handle", lambda *a: None)
    C.relay_message("1", "shop", None, "")
    assert said == [
        "Цей чат ні до чого не привʼязаний. /new <задача> або /use <id>.",
        "Скасовано.",
        "Назва має бути одним словом з маленьких літер, цифр і дефісів — наприклад `shop-api`. Спробуй ще раз або /cancel.",
        "Такий проект уже є — беру його.",
    ]


def test_new_project_creation_texts(said, monkeypatch):
    _relay(monkeypatch, None, awaiting="new_project")
    monkeypatch.setattr(C._newproject, "valid_name", lambda name: True)
    monkeypatch.setattr(C._git, "known_projects", lambda: [])
    monkeypatch.setattr(C._topics, "ensure_topic", lambda chat_id, thread, label: 7)
    monkeypatch.setattr(C._topics, "bind", lambda *a, **k: None)
    monkeypatch.setattr(C._state, "save_state", lambda state: None)
    monkeypatch.setattr(C._records, "binding_for_update", lambda key: {})
    monkeypatch.setattr(C._records, "set_binding_projects", lambda key, projects: None)
    monkeypatch.setattr(C._common, "cache_drop", lambda what: None)
    titles = []
    monkeypatch.setattr(C._dispatch, "start_conversation", lambda prompt, title="", **k: titles.append(title) or {"id": "0123456789abcdef"})
    monkeypatch.setattr(C._dispatch, "mcp_tools_missing", lambda cid: ["browser", "serverkit"])
    C.relay_message("1", "Shop-Api", None, "")
    assert titles == ["Новий проект: shop-api"]
    assert said == [
        "Створюю проект «shop-api»…",
        "Привʼязано до 01234567 — проект «shop-api».",
        "⚠️ Розмова створена без інструментів: browser, serverkit. Вони будуються один раз на старті "
        "розмови — якщо сервер MCP був тоді недоступний, у цій розмові їх уже не буде. "
        "Створи нову (/new), інакше агент казатиме «Unknown tool».",
    ]

    def boom(*a, **k):
        raise RuntimeError("no room")
    said.clear()
    monkeypatch.setattr(C._dispatch, "start_conversation", boom)
    C.relay_message("1", "shop-api", None, "")
    monkeypatch.setattr(C._dispatch, "start_conversation", lambda *a, **k: None)
    C.relay_message("1", "shop-api", None, "")
    assert said == ["Створюю проект «shop-api»…", "Не вдалось створити: no room",
                    "Створюю проект «shop-api»…", "Розмова створюється довше за очікуване. /list за хвилину."]


def _quiet_relay(monkeypatch, binding, new_task, moved):
    _relay(monkeypatch, binding)
    for name in ("remember_instruction", "remember_user_prose", "condense_for_new_task"):
        monkeypatch.setattr(C._nudges, name, lambda *a, **k: None)
    monkeypatch.setattr(C._nudges, "looks_like_new_task", lambda key, text: new_task)
    monkeypatch.setattr(C._records, "_set_stage", lambda *a, **k: None)
    monkeypatch.setattr(C._records, "clear_stage", lambda key: None)
    monkeypatch.setattr(C._records, "remember_map_notes", lambda *a, **k: None)
    monkeypatch.setattr(C._lanes, "auto_tier", lambda key, cid, text: moved)
    monkeypatch.setattr(C, "project_prefix", lambda key: "")


def test_relay_hints_and_unbound_topic(said, monkeypatch):
    _quiet_relay(monkeypatch, {"conversation_id": None}, True, "gw/plan")
    C.relay_message("1", "fix it", None, "")
    assert said == [
        "Схоже на нове завдання, а не на продовження поточного. Якщо так — `/next <текст>`: "
        "попрошу цю розмову передати справи й відкрию нову з чистою метою. "
        "Інакше просто ігноруй це повідомлення.",
        "Рівень: **plan** — під цю задачу. /tier <профіль> щоб закріпити інший.",
        "Цей топік ще не привʼязаний до розмови, тому надсилати нема куди.\n"
        "`/new` — почати тут нову\n"
        "`/sync` — підхопити наявні розмови в окремі топіки\n"
        "`/use <id>` — привʼязати конкретну за її ідентифікатором",
    ]


def test_relay_send_failures(said, monkeypatch):
    _quiet_relay(monkeypatch, {"conversation_id": "c" * 8}, False, None)
    monkeypatch.setattr(C._canvas, "sandbox_state", lambda cid: ("sb", "PAUSED"))
    monkeypatch.setattr(C._canvas, "resume_sandbox", lambda sb: True)
    monkeypatch.setattr(C.time, "sleep", lambda s: None)
    calls = []

    def send(cid, text):
        calls.append(text)
        if len(calls) == 1:
            raise RuntimeError("409")
    monkeypatch.setattr(C._canvas, "send_message", send)
    monkeypatch.setattr(C._common, "poll_now", lambda key: None)
    monkeypatch.setattr(C._ask, "clear_ask", lambda *a: None)
    monkeypatch.setattr(C._transport, "tg", lambda *a, **k: {})
    C.relay_message("1", "go", None, "")

    def down(cid, text):
        raise RuntimeError("down")
    monkeypatch.setattr(C._canvas, "send_message", down)
    monkeypatch.setattr(C._canvas, "sandbox_state", lambda cid: ("sb", "RUNNING"))
    C.relay_message("1", "go", None, "")
    assert said == ["Пісочниця спить — піднімаю і надсилаю ще раз…", "Не змогло надіслати: down"]


# ---- commands_settings

def test_tools_listing_and_set(said, monkeypatch):
    monkeypatch.setattr(S._records, "binding_tools", lambda key: "base")
    monkeypatch.setattr(S._records, "set_binding_tools", lambda key, want: None)
    monkeypatch.setattr(S._records, "_bindings_of", lambda key: {key: {"x": 1}})
    monkeypatch.setattr(S._dispatch, "TOOL_PROFILES", {"base": {"why": "shell", "tools": ["a", "b"], "mcp": []}})
    monkeypatch.setattr(S._backend, "cur_backend", lambda: "app")
    S.cmd_tools("1", "/tools", None, "/tools", "")
    S.cmd_tools("1", "/tools", None, "/tools", "base")
    S.cmd_tools("1", "/tools", None, "/tools", "zzz")
    assert said == [
        "Набір інструментів топіка: **base**\n\n"
        "base      shell ←\n"
        "          тули: a, b\n"
        "          mcp:  немає\n\n"
        "Змінити: /tools backend\n"
        "Схеми інструментів ідуть у КОЖНОМУ запиті, тож зайві коштують токенів:\n"
        "браузер ~2300, context7 ~1253, serverkit ~1043, websearch ~443.\n\n"
        "Увага: цей топік на легасі, де набір спільний для всіх розмов —\n"
        "значення збережеться, але подіє лише в топіках на canvas.",
        "Набір: **base** — shell\nТули: a, b\nMCP: немає\nДіє на нові розмови тут.",
        "Є лише: base",
    ]


def test_backend_texts(said, monkeypatch):
    monkeypatch.setattr(S._records, "_bindings_of", lambda key: {key: {"backend": "app", "conversation_id": "0123456789abcdef"}})
    monkeypatch.setattr(S._config, "BACKENDS", {"app": {"base": "http://a", "label": "A"}, "canvas": {"base": "http://c", "label": "C"}})
    monkeypatch.setattr(S._state, "save_state", lambda state: None)
    monkeypatch.setattr(S._backend, "use_backend", lambda want: None)
    S.cmd_backend("1", "/backend", None, "/backend", "")
    S.cmd_backend("1", "/backend", None, "/backend", "zzz")
    S.cmd_backend("1", "/backend", None, "/backend", "canvas")
    assert said == [
        "Бекенд цього топіка: **app**\n\n"
        "app     http://a (A)\n"
        "canvas  http://c (C)\n\n"
        "Змінити: /backend app або /backend canvas\n"
        "Діє на нові розмови в цьому топіку; наявна лишається там, де створена.",
        "Є лише: app, canvas",
        "Бекенд топіка: **canvas** (http://c)\n\n"
        "Розмову `01234567` лишив на **app** — вона нікуди не зникла.\n"
        "Тут тепер порожньо: /new щоб почати нову, або /use <id> щоб підхопити наявну на цьому бекенді.",
    ]


def test_project_texts(said, monkeypatch):
    monkeypatch.setattr(S._records, "binding", lambda chat_id, thread: None)
    S.cmd_project("1", "/project", None, "/project", "")
    monkeypatch.setattr(S._records, "binding", lambda chat_id, thread: {"conversation_id": "c"})
    monkeypatch.setattr(S._records, "binding_projects", lambda key: [])
    monkeypatch.setattr(S._records, "set_binding_projects", lambda key, projects: None)
    monkeypatch.setattr(S._git, "known_projects", lambda: ["alpha", "beta"])
    S.cmd_project("1", "/project", None, "/project", "")
    S.cmd_project("1", "/project", None, "/project", "-")
    S.cmd_project("1", "/project", None, "/project", "nope")
    S.cmd_project("1", "/project", None, "/project", "alpha beta")
    assert said == [
        "Спершу /active <id> або /new.",
        "Проекти цієї розмови: не задано\n\n"
        "Задати: /project <назви через пробіл>, як у списку нижче\n"
        "Прибрати: /project -\n"
        "Доступні: alpha, beta",
        "Контекст проектів прибрано.",
        "Невідомі: nope\nДоступні: alpha, beta",
        "Проекти цієї розмови: alpha, beta\nДодаю це в кожне повідомлення.",
    ]


def _profile_world(monkeypatch):
    lst = [{"name": "plan", "model": "m1"}, {"name": "odd", "model": "m2"}]
    monkeypatch.setattr(S, "TIER_ROLES", ["plan"])
    monkeypatch.setattr(S._dispatch, "profiles", lambda: (lst, None))
    monkeypatch.setattr(S._records, "binding", lambda chat_id, thread: {"conversation_id": "c"})
    monkeypatch.setattr(S._records, "binding_tier", lambda key: None)
    monkeypatch.setattr(S._records, "set_binding_tier", lambda key, name: None)
    monkeypatch.setattr(S, "paid_profiles", lambda profiles: [])


def _failing(cid, name):
    raise RuntimeError("nope")


def test_tier_texts(said, monkeypatch):
    _profile_world(monkeypatch)
    row = "/tier %-22s %s" % ("plan", "m1")
    S.cmd_tier("1", "/tier", None, "/tier", "")
    S.cmd_tier("1", "/tier", None, "/tier", "paid")
    S.cmd_tier("1", "/tier", None, "/tier", "zzz")
    monkeypatch.setattr(S._dispatch, "switch_profile", lambda cid, name: {"model": "gw/m2"})
    S.cmd_tier("1", "/tier", None, "/tier", "odd")
    monkeypatch.setattr(S._dispatch, "switch_profile", _failing)
    S.cmd_tier("1", "/tier", None, "/tier", "odd")
    assert said == [
        "Рівень цього топіка: як у розмови\n\n" + row + "\n\n"
        "(1 інших: /tier paid — платні, /tier all — усі, разом із ланками ланцюжків)",
        "Рівень цього топіка: як у розмови\n\n\n\n"
        "(гроші витрачаються з першого виклику — стеля стоїть на кожній моделі)",
        "Немає такого рівня. Основні: plan.\n`/tier paid` — платні, `/tier all` — усі 2.",
        "Рівень топіка: odd. Нові розмови тут будуть на ньому.\nПоточну теж перемкнув: gw/m2",
        "Рівень топіка: odd. Нові розмови тут будуть на ньому.\nПоточну не перемкнув: nope",
    ]


def test_profile_texts(said, monkeypatch):
    _profile_world(monkeypatch)
    S.cmd_profile("1", "/profile", None, "/profile", "")
    S.cmd_profile("1", "/profile", None, "/profile", "paid")
    monkeypatch.setattr(S._dispatch, "switch_profile", lambda cid, name: {"name": "odd", "model": "gw/m2", "message": "ok"})
    S.cmd_profile("1", "/profile", None, "/profile", "odd")
    monkeypatch.setattr(S._dispatch, "switch_profile", _failing)
    S.cmd_profile("1", "/profile", None, "/profile", "odd")
    monkeypatch.setattr(S._records, "binding", lambda chat_id, thread: None)
    S.cmd_profile("1", "/profile", None, "/profile", "")
    row = "/profile %-22s %s" % ("plan", "m1")
    assert said == [
        "Профілі (натисни, щоб перемкнути цю розмову):\n\n" + row + "\n\n"
        "(1 інших: /profile paid — платні, /profile all — усі, разом із ланками ланцюжків)",
        "Профілі (натисни, щоб перемкнути цю розмову):\n\n\n\n"
        "(гроші витрачаються з першого виклику — стеля стоїть на кожній моделі)",
        "Профіль: odd\nМодель: gw/m2\nok",
        "Не перемкнулось: nope",
        "Спершу /active <id> або /new.",
    ]


def test_models_texts(said, monkeypatch):
    monkeypatch.setattr(S._gateway, "litellm_tiers", lambda: [])
    S.cmd_models("1", "/models", None, "/models", "")
    rows = [{"alias": "plan-paid", "model": "x/y", "costs": True, "budget": 5, "period": "day"},
            {"alias": "bulk", "model": "x/z", "costs": True},
            {"alias": "review", "model": "x/r", "costs": False}]
    monkeypatch.setattr(S._gateway, "litellm_tiers", lambda: rows)
    S.cmd_models("1", "/models", None, "/models", "")
    fence = S._text.FENCE
    assert said[0] == "LiteLLM не відповів або ключ не заданий."
    assert said[1] == "\n".join([
        "**Платні** (зі стелею на добу):", fence,
        "%-14s %-40s %s" % ("plan-paid", "x/y", "$5/day"),
        "%-14s %-40s %s" % ("bulk", "x/z", "без стелі"), fence, "",
        "**Безкоштовні**:", fence,
        "%-14s %-40s %s" % ("review", "x/r", "рев’ю коду"), fence])


def test_role_of_model_is_read_at_lookup_time(monkeypatch):
    assert S.ROLE_OF_MODEL.get("plan") == "планування (найсильніша, безкоштовна)"
    assert S.ROLE_OF_MODEL.get("review-paid", "") == "платний запас для рев’ю"
    assert S.ROLE_OF_MODEL.get("zzz", "") == "" and "bulk" in S.ROLE_OF_MODEL
    assert S.ROLE_OF_MODEL["bulk"] == "масова механічна робота"
    assert S.ROLE_OF_MODEL.get("reasoning") == "щоденна робота, багато кроків"
    assert S.ROLE_OF_MODEL.get("plan-paid") == "платний запас для планування"
    monkeypatch.setattr(_i18n, "lang", lambda: "en")
    assert S.ROLE_OF_MODEL.get("plan") == "planning (the strongest, free)"


def test_confirm_and_yes_no_texts(said, monkeypatch):
    monkeypatch.setattr(S._records, "binding", lambda chat_id, thread: {"conversation_id": "c"})
    monkeypatch.setattr(S._canvas, "set_confirmation", lambda cid, policy: None)
    cleared = []
    monkeypatch.setattr(S._canvas, "clear_pending", lambda key, chat_id, text: cleared.append(text))
    monkeypatch.setattr(S._canvas, "respond_confirmation", lambda cid, ok, why: None)
    S.cmd_confirm("1", "/confirm", None, "/confirm", "")
    S.cmd_confirm("1", "/confirm", None, "/confirm", "risky")
    S.cmd_yes_no("1", "/yes", None, "/yes", "")
    S.cmd_yes_no("1", "/no", None, "/no", "")

    def fail(*a):
        raise RuntimeError("x")
    monkeypatch.setattr(S._canvas, "respond_confirmation", fail)
    S.cmd_yes_no("1", "/yes", None, "/yes", "")
    monkeypatch.setattr(S._canvas, "set_confirmation", fail)
    S.cmd_confirm("1", "/confirm", None, "/confirm", "never")
    assert said == [
        "Тип запиту на підтвердження:\n"
        "Зараз типово never — тому агент не питає нічого,"
        " і в вебінтерфейсі запитів теж не видно.' + chr(92) + 'n' + chr(92) + 'n"
        "/confirm never — нічого не питати\n"
        "/confirm risky — питати перед ризикованим\n"
        "/confirm always — питати перед кожною дією\n\n"
        "Далі відповідай /yes або /no.",
        "Політика підтверджень: risky",
        "Відповів: підтверджено",
        "Відповів: відмовлено",
        "Не вдалось відповісти: x",
        "Не вдалось: x",
    ]
    assert cleared == ["✅ Дозволено.", "🚫 Відмовлено."]
