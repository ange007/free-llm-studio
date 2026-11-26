"""The owner-facing texts of `telegram/commands_room.py`, `commands_view.py`, `access.py` and `transport.py` moved into the
message catalogue (`tg.room.*`, `tg.view.*`, `tg.access.*`, `tg.transport.*`). With the rig language `uk` they must render
exactly as the literals that stood in the code before, so each expectation below is the old Ukrainian text copied from git
history, filled with the values the old `%` format took."""
import conftest  # noqa: F401 - puts rigcore on the path
import pytest
import rigcore.common.i18n as _i18n
import rigcore.notify as notify
import rigcore.telegram.commands  # noqa: F401 - imported first: commands_room alone trips the commands <-> commands_room cycle
import rigcore.telegram.access as access
import rigcore.telegram.commands_room as commands_room
import rigcore.telegram.commands_view as commands_view
import rigcore.telegram.transport as transport


@pytest.fixture(autouse=True)
def _uk(monkeypatch):
    monkeypatch.setattr(_i18n, "lang", lambda: "uk")


CASES = [
    # plain
    ("tg.room.new_creating", {}, "Створюю розмову…"),
    ("tg.room.unbound", {}, "Відвʼязано."),
    ("tg.room.first_active_or_new", {}, "Спершу /active <id> або /new."),
    ("tg.room.topic_unbound", {}, "Цей топік ні до чого не привʼязаний. /new <задача> або /use <id>."),
    ("tg.room.control_done_resume", {}, "▶️ Продовжую."),
    ("tg.room.new_task_topic", {}, "🆕 Нова задача"),
    ("tg.view.who_unbound", {}, "Цей чат ні до чого не привʼязаний."),
    ("tg.view.status_controls", {}, "Керування:"),
    ("tg.access.denied", {}, "Ця дія доступна лише вказаним користувачам."),
    # one or two names
    ("tg.room.new_create_failed", {"error": "boom"}, "Не вдалось створити: boom"),
    ("tg.room.reload_done", {"count": 7}, "Готово: 7 повідомлень."),
    ("tg.room.merge_whom", {"cmd": "/merge"}, "Кому саме? Напиши `/merge <id>`:"),
    ("tg.room.bound_line", {"cid": "abcd1234", "title": "T", "status": "idle"}, "Привʼязано до abcd1234 — T (idle)"),
    ("tg.view.shot_opening", {"url": "http://x"}, "Відкриваю http://x…"),
    ("tg.view.diff_commit_files", {"count": 3}, " — 3 файл(ів)"),
    ("tg.transport.file_too_big", {"name": "a.zip", "size": "52.5"}, "Файл a.zip завеликий для Telegram (52.5 МБ) — лишаю на диску."),
    # several names and numbers
    ("tg.view.cost_row", {"who": "agent", "model": "m", "cost": "0.0123", "prompt": 1, "completion": 2, "cache": 3},
     "agent — m\n  $0.0123 | вхід 1, вихід 2, з кешу 3"),
    ("tg.view.status_cost_row", {"who": "agent", "cost": "0.5000", "prompt": 10, "completion": 20, "cache": 30},
     "agent: $0.5000 | вхід 10, вихід 20, з кешу 30"),
    ("tg.view.status_counts", {"messages": 9, "mine": 3, "agent": 6, "tools": 4, "errors": 1},
     "повідомлень 9 (твоїх 3, агента 6), інструментів 4, помилок 1"),
    ("tg.view.diff_project_block", {"project": "p", "count": 2, "names": "M a\nA b"}, "<b>p</b> — 2 змін\nM a\nA b"),
    ("tg.room.branch_state_row", {"project": "p", "head": "main", "dirty": 2, "commit": "abc"},
     "• p: `main`, незакомічених 2, останній коміт abc"),
    ("tg.room.branch_attached", {"branch": "feat", "moved": "p -> feat"},
     "Приєднала до `feat`: p -> feat. Далі коміти цієї задачі йдуть у цю гілку, а при закритті плану вона зливається в master."),
    ("tg.room.merge_done", {"target": "master", "merged": "p abc"}, "Злито в master: p abc. Гілку видалено, проект відпущено."),
    # multi-line
    ("tg.view.who_card", {"cid": "abcd1234", "status": "idle", "model": "m", "last": "2026-01-01"},
     "Розмова abcd1234\nстатус: idle\nмодель: m\nостання подія: 2026-01-01"),
    ("tg.view.todo_plan_only", {"path": "/w/PLAN.md", "size": 2},
     "Трекер задач агент не вів, пунктів «- [ ]» у файлах теж немає.\n"
     "Але план є: /w/PLAN.md (2 КБ) — /plan покаже його.\n"
     "Щоб список був структурованим, попроси вести task_tracker."),
    ("tg.view.todo_none", {},
     "Списку задач немає: агент не користувався трекером і не лишив файлу з пунктами.\n"
     "Попроси його записати план у файл пунктами «- [ ]» або вести task_tracker."),
    ("tg.view.plan_not_found", {"roots": "/a, /b", "root": "/ws"},
     "Плану не знайшов. Дивився в: /a, /b.\n"
     "Можна вказати шлях: /plan /ws/<проект>/PLAN.md — або попросити агента записати план у файл."),
    ("tg.room.sync_nothing_new", {"backend": "canvas"},
     "Нових розмов на **canvas** немає — усі вже привʼязані.\n"
     "/sync force — привʼязати заново, /list — показати список, /backend — змінити бекенд."),
    ("tg.room.orphans_header", {},
     "Розмови, яких немає в інтерфейсі (видалені або втрачені з індексу).\n"
     "Показані лише на запит, бо серед них є давно видалені:"),
    ("tg.room.new_tools_missing", {"tools": "a, b"},
     "⚠️ Розмова створена без інструментів: a, b. Вони будуються один раз на старті розмови — якщо сервер MCP був тоді "
     "недоступний, у цій розмові їх уже не буде. Створи нову (/new), інакше агент казатиме «Unknown tool»."),
]


@pytest.mark.parametrize("text_id,named,expected", CASES, ids=[c[0] for c in CASES])
def test_the_catalogue_renders_the_old_text(text_id, named, expected):
    assert _i18n.t(text_id, **named) == expected


def test_the_stop_pause_resume_answers_are_the_old_ones():
    assert [_i18n.t("tg.room.control_done_" + a) for a in ("stop", "pause", "resume")] == ["⛔ Зупинено.", "⏸ Пауза.", "▶️ Продовжую."]


def test_the_denied_text_attribute_follows_the_language(monkeypatch):
    assert access.DENIED_TEXT == "Ця дія доступна лише вказаним користувачам."
    monkeypatch.setattr(_i18n, "lang", lambda: "en")
    assert access.DENIED_TEXT == "This action is available only to the specified users."
    assert "DENIED_TEXT" in access.__all__


def _capture(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "say2", lambda chat, thread, text, *a, **k: sent.append(text))
    return sent


def test_who_of_an_unbound_chat_says_the_old_words(monkeypatch):
    sent = _capture(monkeypatch)
    monkeypatch.setattr(commands_view._records, "binding", lambda chat, thread: None)
    commands_view.cmd_who(1, "/who", 0, "/who", "")
    assert sent == ["Цей чат ні до чого не привʼязаний."]


def test_shot_without_an_address_says_the_old_words(monkeypatch):
    sent = _capture(monkeypatch)
    commands_view.cmd_shot(1, "/shot", 0, "/shot", "  ")
    assert sent == ["Треба адреса: /shot http://адреса"]


def test_unbind_says_the_old_word(monkeypatch):
    sent = _capture(monkeypatch)
    monkeypatch.setattr(commands_room._topics, "unbind", lambda chat, thread: None)
    commands_room.cmd_unbind(1, "/unbind", 5, "/unbind", "")
    assert sent == ["Відвʼязано."]


def test_close_outside_a_topic_says_the_old_words(monkeypatch):
    sent = _capture(monkeypatch)
    commands_room.cmd_close_delete(1, "/close", 0, "/close", "")
    assert sent == ["Ця команда працює всередині топіка."]


def test_cost_row_is_built_from_a_formatted_number(monkeypatch):
    sent = _capture(monkeypatch)
    monkeypatch.setattr(commands_view._records, "binding", lambda chat, thread: {"conversation_id": "c" * 12})
    monkeypatch.setattr(commands_view._canvas, "conversation_cost", lambda cid: [
        {"who": "agent", "model": None, "cost": 0.5, "prompt": 1, "completion": 2, "cache_read": 3}])
    commands_view.cmd_cost(1, "/cost", 0, "/cost", "")
    assert sent == ["agent — ?\n  $0.5000 | вхід 1, вихід 2, з кешу 3"]


def test_transport_big_file_refusal_through_the_real_function(monkeypatch, tmp_path):
    sent = _capture(monkeypatch)
    big = tmp_path / "big.bin"
    big.write_bytes(b"x" * 2048)
    monkeypatch.setattr(transport, "MEDIA_MAX_BYTES", 1024)
    assert transport.send_document(1, str(big), thread=0) is False
    assert sent == ["Файл big.bin завеликий для Telegram (0.0 МБ) — лишаю на диску."]
