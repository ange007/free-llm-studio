"""The owner's Telegram button toasts, keyboards and notices (`telegram/callbacks.py`, `ask.py`, `media.py`) moved into the message
catalogue (`tg.cb.*`, `tg.ask.*`, `tg.media.*`); in Ukrainian they must read byte for byte what the code printed before.

The expected strings below are the old literals copied from git HEAD before the move. The language is forced to `uk`.
"""
import types

import pytest

import rigcore.common.i18n as _i18n
import rigcore.telegram.ask as ask
import rigcore.telegram.callbacks as cb
import rigcore.telegram.media as media

NL = "\n"


@pytest.fixture(autouse=True)
def uk(monkeypatch):
    monkeypatch.setattr(_i18n, "lang", lambda: "uk")


def _tap(**extra):
    spoken = []
    tap = types.SimpleNamespace(data="", msg={}, chat_id="1", thread=None, cid="c" * 32, b=None, prefix="",
                                toast=lambda text, alert=False: spoken.append((text, alert)), spoken=spoken)
    tap.__dict__.update(extra)
    return tap


def _texts(keyboard):
    return [[button["text"] for button in row] for row in keyboard["inline_keyboard"]]


def test_card_toasts_render_the_old_texts(monkeypatch):
    old = {"mrg": "Перевіряю ворота й зливаю", "nomrg": "Лишаю гілку", "rvskip": "Записала",
           "rvfix": "Віддаю задачі", "rvtask": "Роблю задачу", "rvmin": "Віддаю дрібниці",
           "revsub": "Запускаю рев'ювера", "pvup": "Піднімаю прев'ю",
           "amstop": "Зупиняю автозлиття", "amrevert": "Відкочую злиття",
           "rvbld": "Віддаю помилки збірки", "mkmrg": "Записую: злито", "paidok": "Дозволяю платну спробу",
           "paidno": "Паркую етап"}
    assert set(cb.CARD_TOASTS) == set(old)
    acted = []
    monkeypatch.setattr(cb._records, "goal_row_by_short", lambda short: ("cid1", {"id": "cid1"}))
    monkeypatch.setattr(cb._decide, "card_act", lambda *a, **k: acted.append(a))
    for prefix, text in old.items():
        tap = _tap(data=prefix + ":abcd1234", prefix=prefix)
        cb.cb_card(tap)
        assert tap.spoken == [(text, False)]
    assert len(acted) == len(old)


def test_card_task_not_found(monkeypatch):
    monkeypatch.setattr(cb._records, "goal_row_by_short", lambda short: (None, None))
    tap = _tap(data="mrg:zz", prefix="mrg")
    cb.cb_card(tap)
    assert tap.spoken == [("Не знайшла цю задачу", True)]


def test_plain_toasts_of_the_a_buttons(monkeypatch):
    handled = []
    monkeypatch.setattr(cb._commands, "handle", lambda *a: handled.append(a))
    tap = _tap()
    cb.cb_a_diff(tap)
    cb.cb_a_cost(tap)
    assert tap.spoken == [("Збираю зміни…", False), ("Рахую…", False)]
    assert [h[1] for h in handled] == ["/diff", "/cost"]


def test_profile_pick_toast_and_multiline_notice(monkeypatch):
    said = []
    monkeypatch.setattr(cb._dispatch, "switch_profile", lambda cid, name: {"name": "fast", "model": "m-1"})
    monkeypatch.setattr(cb._notify, "say", lambda chat_id, text, **kw: said.append(text))
    tap = _tap(data="p:fast")
    cb.cb_profile_pick(tap)
    assert tap.spoken == [("Профіль: m-1", False)]
    assert said == ["Профіль: fast\nМодель: m-1"]


def test_profile_and_manage_prompts(monkeypatch):
    sent = []
    monkeypatch.setattr(cb._notify, "say_kb", lambda chat_id, text, kb, thread: sent.append(text))
    monkeypatch.setattr(cb._ask, "kb_profiles", lambda: {})
    monkeypatch.setattr(cb._ask, "kb_actions", lambda: {})
    tap = _tap()
    cb.cb_a_profiles(tap)
    cb.cb_a_back(tap)
    assert sent == ["Профіль для цієї розмови:", "Керування:"]
    assert tap.spoken == [("Обери профіль", False), ("", False)]


def test_confirmation_toast_and_card_line(monkeypatch):
    cleared = []
    monkeypatch.setattr(cb._canvas, "respond_confirmation", lambda cid, accept: None)
    monkeypatch.setattr(cb._canvas, "clear_pending", lambda key, chat_id, text: cleared.append(text))
    yes, no = _tap(data="c:yes"), _tap(data="c:no")
    cb.cb_confirmation(yes)
    cb.cb_confirmation(no)
    assert yes.spoken == [("Підтверджено", False)] and no.spoken == [("Відмовлено", False)]
    assert cleared == ["✅ Дозволено.", "🚫 Відмовлено."]


def test_reply_option_paths(monkeypatch):
    cleared = []
    monkeypatch.setattr(cb._ask, "ask_state", lambda key: {"options": ["a"]})
    monkeypatch.setattr(cb._ask, "clear_ask", lambda key, chat_id, text: cleared.append(text))
    monkeypatch.setattr(cb._ask, "answer_ask", lambda key, chat_id, cid, answer, shown: cleared.append(shown))
    cancel, bad, good = _tap(data="r:cancel"), _tap(data="r:7"), _tap(data="r:0")
    cb.cb_reply_option(cancel)
    cb.cb_reply_option(bad)
    cb.cb_reply_option(good)
    assert cancel.spoken == [("Чекаю на текст", False)]
    assert bad.spoken == [("Цей варіант уже не актуальний", True)]
    assert good.spoken == [("Відправив: a", False)]
    assert cleared == ["Добре, напиши відповідь текстом.", "🧑 ти: a"]


def test_multi_toggle_texts(monkeypatch):
    saved = {}
    monkeypatch.setattr(cb._ask, "ask_state", lambda key: {"options": ["one", "two"], "chosen": {1}, "msg": 5})
    monkeypatch.setattr(cb._ask, "ask_save", lambda key, st: saved.update(st))
    monkeypatch.setattr(cb._transport, "tg", lambda *a, **k: {})
    add, rem, done = _tap(data="m:0"), _tap(data="m:1"), _tap(data="m:done")
    monkeypatch.setattr(cb._ask, "answer_ask", lambda *a: None)
    cb.cb_multi_toggle(add)
    cb.cb_multi_toggle(rem)
    assert add.spoken == [("Додав: one", False)]
    assert rem.spoken == [("Прибрав: two", False)]
    monkeypatch.setattr(cb._ask, "ask_state", lambda key: {"options": ["one"], "chosen": set()})
    cb.cb_multi_toggle(done)
    assert done.spoken == [("Спершу познач хоч один варіант", True)]


def test_project_pick_toasts(monkeypatch):
    monkeypatch.setattr(cb._git, "known_projects", lambda: ["alpha"])
    monkeypatch.setattr(cb._topics, "is_forum", lambda chat_id: False)
    monkeypatch.setattr(cb._records, "binding_for_update", lambda key: {})
    monkeypatch.setattr(cb._records, "set_binding_projects", lambda key, projects: None)
    monkeypatch.setattr(cb._ask, "set_awaiting", lambda key, what: None)
    monkeypatch.setattr(cb._commands, "handle", lambda *a: None)
    gone, none, named = _tap(data="np:beta"), _tap(data="np:-"), _tap(data="np:alpha")
    cb.cb_project_pick(gone)
    cb.cb_project_pick(none)
    cb.cb_project_pick(named)
    assert gone.spoken == [("Такого проекту вже немає", True)]
    assert none.spoken == [("Без проекту", False)]
    assert named.spoken == [("Проект: alpha", False)]


def test_project_new_prompt_is_two_lines(monkeypatch):
    said, cleared = [], []
    monkeypatch.setattr(cb._ask, "clear_pick", lambda key, chat_id, text: cleared.append(text))
    monkeypatch.setattr(cb._ask, "set_awaiting", lambda key, what: None)
    monkeypatch.setattr(cb._notify, "say2", lambda chat_id, thread, text: said.append(text))
    monkeypatch.setattr(cb._config, "CANVAS_PROJECT_ROOT", "/workspace")
    cb.cb_project_new(_tap())
    assert cleared == ["Новий проект — чекаю назву."]
    assert said == ["Надішли назву нового проекту одним словом (маленькі літери, цифри, дефіс) —"
                    " створю теку в /workspace і відкрию розмову під неї." + NL + "Або /cancel, щоб не створювати."]


def test_pause_labels_and_notices(monkeypatch):
    said = []
    monkeypatch.setattr(cb._canvas, "agent_control", lambda cid, action: None)
    monkeypatch.setattr(cb._records, "note_pause", lambda *a: None)
    monkeypatch.setattr(cb._records, "mark_operator_stop", lambda *a: None)
    monkeypatch.setattr(cb._notify, "say", lambda chat_id, text, thread=None: said.append(text))
    taps = {name: _tap(data="a:" + name) for name in ("pause", "stop")}
    for tap in taps.values():
        cb.cb_a_pause_resume_stop(tap)
    assert taps["pause"].spoken == [("⏸ Пауза", False)]
    assert taps["stop"].spoken == [("⛔ Зупинено", False)]
    assert said == ["⏸ Поставив на паузу.", "⛔ Зупинив агента."]


def test_resume_refusal_formats_the_reason(monkeypatch):
    monkeypatch.setattr(cb._admission, "may_resume", lambda cid, operator=False: (False, "slot is full"))
    monkeypatch.setattr(cb._admission, "queue_owner_resume", lambda cid, why: None)
    tap = _tap(data="a:resume")
    cb.cb_a_pause_resume_stop(tap)
    assert tap.spoken == [("Не можна: slot is full", False)]


def test_conflict_merged_notice_and_ok_no_texts():
    assert _i18n.t("tg.cb.cf_merged", target="main", merged="p abc123") == \
        "Злито в main розв'язанням конфлікту: p abc123. Гілку видалено, проект відпущено."
    assert _i18n.t("tg.cb.use_say", title="Назва") == "Тепер веду цю розмову тут: «Назва»"
    assert _i18n.t("tg.cb.drop_done", short="ab12") == "Прибрала розмову ab12."
    assert _i18n.t("tg.cb.failed", err="boom") == "Не вдалось: boom"
    assert _i18n.t("tg.cb.sent_n", n=2) == "Відправив 2 варіанти"
    assert _i18n.t("tg.cb.deny_reason") == "Не дозволено: небезпечна дія, знайди інший шлях."
    assert _i18n.t("tg.cb.say_denied") == "Дію заборонено - хай шукає інший шлях."
    assert _i18n.t("tg.cb.retried", text="foo") == "🔁 Повторив: foo"
    assert _i18n.t("tg.cb.resumed_silent_say") == "🔁 Відновив без повідомлення — нічого було повторювати."
    assert _i18n.t("tg.cb.topic_new_task") == "🆕 Нова задача"


def test_action_keyboard_and_neighbours():
    assert _texts(ask.kb_actions()) == [["⏸ Пауза", "▶️ Далі", "⛔ Стоп"], ["📋 Зміни", "🧠 Профіль", "💰 Витрати"],
                                        ["🩺 Перевірити зараз"]]
    assert _texts(ask.kb_confirm()) == [["✅ Дозволити", "🚫 Відмовити"]]
    assert _texts(ask.kb_retry()) == [["🔁 Спробувати ще раз"]]


def test_option_keyboards():
    assert _texts(ask.kb_options(["a", "b", "c"])) == [["a", "b"], ["c"], ["✍️ відповім текстом"]]
    assert _texts(ask.kb_multi(["a", "b"], {0}))[-1] == ["▶️ готово (1)", "✍️ текстом"]


def test_project_picker_buttons(monkeypatch):
    monkeypatch.setattr(ask._git, "known_projects", lambda: ["alpha", "grp/x", "grp/y"])
    assert _texts(ask.project_picker(None)) == [["alpha"], ["📁 grp (2)"], ["🌐 без проекту", "➕ новий проект"]]
    assert _texts(ask.project_picker("grp")) == [["x"], ["y"], ["⬅️ назад"]]


def test_profile_keyboard_back_button(monkeypatch):
    monkeypatch.setattr(ask._dispatch, "profiles", lambda: ([{"name": "fast"}], None))
    assert _texts(ask.kb_profiles()) == [["fast"], ["← назад"]]


def test_ask_prompts_and_notices():
    assert _i18n.t("tg.ask.tail_multi") == "Познач усі, що підходять, і натисни «готово»:"
    assert _i18n.t("tg.ask.tail_single") == "Обери відповідь або напиши свою:"
    assert NL + _i18n.t("tg.ask.tail_fallback", minutes=5, fallback="Так") == NL + "(без відповіді за 5 хв візьму: Так)"
    assert _i18n.t("tg.ask.deadline_taken", minutes=5, answer="Так") == "⏳ без відповіді 5 хв - узято запропоноване: Так"
    assert _i18n.t("tg.ask.confirm_waiting", cid="abcd1234") == "⏳ Агент чекає дозволу [abcd1234]"
    assert _i18n.t("tg.ask.confirm_risk", risk="high") == "ризик: high"
    assert _i18n.t("tg.ask.confirm_stale") == "Запит підтвердження вже не актуальний."


def test_panel_answers_ask_texts(monkeypatch):
    monkeypatch.setattr(ask._records, "binding_key_for", lambda cid: None)
    assert ask.panel_answers_ask("cid", {}) == ("refused", "Питання вже закрите: відповіли раніше або кімната його скасувала.")
    key = "1:2"
    monkeypatch.setattr(ask._records, "binding_key_for", lambda cid: key)
    monkeypatch.setattr(ask, "ask_state", lambda k: {"options": ["a", "b"], "multi": False})
    monkeypatch.setattr(ask._tree, "room_may_run", lambda cid: (True, ""))
    assert ask.panel_answers_ask("cid", {"choice": [9]}) == ("refused", "Такого варіанта вже немає.")
    shown = []
    monkeypatch.setattr(ask, "answer_ask", lambda key, chat_id, cid, answer, text: shown.append(text))
    assert ask.panel_answers_ask("cid", {"choice": [1]}) == ("answered", "Відповідь передано кімнаті: b")
    assert shown == ["🖥 відповіли в панелі: b"]


def test_media_captions_and_hint(monkeypatch):
    monkeypatch.setattr(media._records, "iter_goals", lambda: [("c1", {"title": "Моя задача"})])
    assert media.outbox_caption("a.diff") == "дифф - подивитись і сказати, чи так: a.diff — від задачі «Моя задача»"
    assert media.outbox_caption("a.png").startswith("знімок екрана: a.png")
    assert media.outbox_caption("a.md").startswith("текст/звіт: a.md")
    assert media.outbox_caption("a.log").startswith("журнал або конфіг: a.log")
    assert media.outbox_caption("a.bin").startswith("файл: a.bin")
    monkeypatch.setattr(media._records, "iter_goals", lambda: [])
    assert media.outbox_caption("a.bin") == "файл: a.bin"
    assert media.unclaimed_hint() == ("\n(нічия тека outbox - надіслано в тему rig; "
                                      "щоб файл ішов у тему задачі, поклади його в outbox/<перші 8 символів id розмови>/)")


def test_media_budget_and_errors():
    assert _i18n.t("tg.media.shots_budget", n=3) == ("Надіслав 3 знімків за це завдання — далі лишаю їх у `outbox`, звідки прийдуть ті, "
                                                     "які агент покладе туди свідомо.")
    assert _i18n.t("tg.media.shot_default_name") == "скриншот"
    assert _i18n.t("tg.media.transcribe_failed", status=500, body="x") == "транскрипція -> 500 x"
    assert _i18n.t("tg.media.no_litellm_key") == "LITELLM_KEY не заданий — транскрипція недоступна"


def test_transcribe_without_a_key_raises_the_catalogue_text(monkeypatch):
    monkeypatch.setattr(media._config, "LITELLM_KEY", "")
    with pytest.raises(RuntimeError, match="транскрипція недоступна"):
        media.transcribe("v.ogg", b"")
