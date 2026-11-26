"""The owner's texts of `rigcore.decide` and `rigcore.telegram.poller` moved into the catalogue (decide.* / tg.poller.*): rendered in
Ukrainian they read exactly as the literals the code carried before (copied from git HEAD)."""
import conftest  # noqa: F401
import pytest

import rigcore.common.i18n as _i18n
from rigcore import decide


@pytest.fixture(autouse=True)
def _uk(monkeypatch):
    monkeypatch.setattr(_i18n, "lang", lambda: "uk")


def test_merge_unblock_dirty_and_gate_and_conflict(monkeypatch):
    monkeypatch.setattr(decide._git, "base_branch_name", lambda project: "main")
    assert decide.merge_unblock("p1", decide._code.DIRTY, "дерево на main, незакомічене: a.py") == (
        "основна тека p1 має незакомічені зміни: a.py. Я її не чіпаю (не ховаю, не комічу, не "
        "чищу) - закоміть або прибери це сам(а), тоді «злити» ще раз.")
    assert decide.merge_unblock("p1", decide._code.NO_GREEN, "red") == "p1: ворота злиття зачинені - red."
    assert decide.merge_unblock("p1", decide._code.CONFLICT, "a.py") == "p1: злиття в `main` дає конфлікт - a.py. Гілку лишено як є."


def test_merge_unblock_overlap_both_wordings(monkeypatch):
    monkeypatch.setattr(decide._git, "base_branch_name", lambda project: "")
    assert decide.merge_unblock("p1", decide._code.OVERLAP, "") == (
        "p1: злиття торкається файлів, які ти змінив і не закомітив. Гілку `базову гілку` лишено як є - нічого твого не займаю (не ховаю, не комічу, не "
        "чищу); закоміть або прибери це сам(а), тоді «злити» ще раз.")
    assert decide.merge_unblock("p1", decide._code.OVERLAP, "кімната x") == (
        "p1: кімната x. Гілку `базову гілку` лишено як є. Риг сам прибирає (зберігши патч) лише доведений залишок "
        "кімнати; цю зміну він довести не зміг - переглянь її, закоміть або прибери, тоді «злити» "
        "ще раз.")


def test_merge_unblock_other_state_has_the_fallback_words():
    assert decide.merge_unblock("p1", "zzz", "").endswith("(без подробиць).")


def test_card_merge_without_a_branch():
    assert decide.card_merge("cid", {}, ["p"], "", "t") == ("refused", "Гілки в цієї задачі немає - зливати нічого.")


def test_card_act_unknown_action_and_revert_not_merged(monkeypatch):
    monkeypatch.setattr(decide._records, "recall_goal", lambda cid: {})
    monkeypatch.setattr(decide._records, "card_record_outcome", lambda *a, **k: None)
    monkeypatch.setattr(decide._notify, "card_note", lambda *a, **k: True)
    assert decide.card_act("cid12345", "zzz") == ("refused", "Невідома дія картки: zzz.")
    assert decide.card_act("cid12345", "revert") == ("refused", "Ця задача ще не злита - відкочувати нічого.")
    assert decide.card_act("cid12345", "park") == ("refused", "Гілки в цієї задачі немає - лишати нічого.")
    assert decide.card_act("cid12345", "reviewer") == ("refused", "Гілки в цієї задачі немає - рев'ювати нічого.")


def test_card_act_automerge_stopped_text(monkeypatch):
    monkeypatch.setattr(decide._records, "recall_goal", lambda cid: {})
    monkeypatch.setattr(decide._records, "save_goal", lambda *a, **k: None)
    monkeypatch.setattr(decide._records, "card_record_outcome", lambda *a, **k: None)
    monkeypatch.setattr(decide._notify, "card_note", lambda *a, **k: True)
    assert decide.card_act("cid12345", "automerge_stop") == ("done", "Зупинив автозлиття.")


@pytest.mark.parametrize("text_id, values, old", [
    ("decide.park.done", dict(branch="b", target="main", done="p -> x", freed="p"),
     "Гілку `b` лишила як є — робота в ній збережена. Дерево на main (p -> x), проект відпущено "
     "(p), тож наступні задачі можуть починати."),
    ("decide.overrule.done", dict(junk=" Сміття в гілці теж перекрито.", branch="b"),
     "Записав: вердикт перекрито тобою, злиття розблоковано. Сміття в гілці теж перекрито. Гілка `b`."),
    ("decide.buildfix.handed", dict(n=2),
     "Віддав помилки збірки задачі. Вона працює над ними; рахую це як раунд правок збірки (2)."),
    ("decide.task.made", dict(task="abcd1234"),
     "Завів окрему задачу з знахідок рев'ю (abcd1234). План ляже у файл, тож сторож рахуватиме "
     "пункти як звичайну роботу."),
    ("decide.minors.handed", dict(count=3),
     "Віддав задачі 3 пункт(ів) на розбір. Питання про злиття повернеться, коли гілка "
     "зміниться."),
    ("decide.reviewer.already", dict(branch="b", review="r1"), "Незалежний рев'ювер уже читає гілку `b` (r1) - чекаю вердикт."),
    ("decide.reviewer.started", dict(branch="b"),
     "Поставив незалежного рев'ювера на гілку `b` - окрема розмова, читає дифф з нуля, "
     "не та, що робила задачу. Вердикт повернеться сюди ж."),
    ("decide.revert.failed", dict(projects="p1, p2"),
     "Відкат не вдався для p1, p2 - подивись руками, конфлікт міг лишитись у дереві."),
    ("decide.revert.done", dict(target="main"), "Відкатив злиття в main: додав revert-коміт(и), історію не переписав."),
    ("decide.merge.reviewer_set", dict(why="w", branch="b"),
     "Не зливаю: w.\n\nПоставив незалежного рев'ювера на `b` - він читає дифф з "
     "нуля. Спитаю про злиття, коли буде вердикт."),
    ("decide.merge.reviewer_not_set", dict(why="w", reason="r"),
     "Не зливаю: w.\n\nІ рев'ювера не ставлю: r. Вердикту сам собою не буде - або дай "
     "гілці коміт, або перекрий вердикт."),
    ("decide.merge.not_merged", dict(branch="b"),
     "Злиття НЕ відбулось - гілка `b` лишилась як була, запис не позначено злитим; після "
     "виправлення натисни «злити» ще раз."),
    ("decide.merge.partial", dict(merged="p abc"), "Частково злито: p abc."),
    ("decide.confirm.refused", dict(reason=": r"), "🚫 Відмовлено з панелі: r."),
    ("decide.confirm.allowed", {}, "✅ Дозволено з панелі."),
    ("decide.fix.remarks_one", dict(count=1), "Передала в задачу 1 зауваження із рев'ю - вона за них узялась."),
    ("decide.fix.remarks_many", dict(count=5), "Передала в задачу 5 зауважень із рев'ю - вона за них узялась."),
    ("decide.ask.not_closed", dict(why="blocked", title="T"), "Задача НЕ закрила план (blocked): **T**"),
    ("decide.ask.closed", dict(title="T"), "Задача закрила план: **T**"),
    ("decide.ask.branch_not_ready", dict(branch="b"), "Гілка `b` не готова до злиття. Що в ній:"),
    ("decide.ask.branch_ready", dict(branch="b"), "Гілка `b` готова. Що в ній:"),
    ("decide.ask.gate", dict(state="відкриті", why="ok"), "Ворота злиття: відкриті - ok"),
    ("decide.ask.question", dict(into="main"), "Злити в main і видалити гілку?"),
    ("decide.ask.btn_merge", dict(into="main"), "злити в main"),
    ("decide.automerge.card_when", dict(when="12:30", minutes=5),
     "Зливаю автоматично о 12:30 UTC (за 5 хв). «Зупинити» поверне звичайну картку."),
    ("decide.automerge.merged_note", {}, "Злито автоматично. Умови, які пройшли:"),
    ("decide.offer.empty_branch", dict(branch="b"),
     "План закрито, але в гілці `b` немає жодного справжнього коміту - зливати нічого. Це "
     "очікувано зараз: ізоляція дерева (worktree) для кімнат ще не полагоджена (rig-canvas-19), "
     "тож роботі й справді нема куди лягти окремо від спільного дерева."),
    ("tg.poller.file_accepted", dict(name="a.png"), "📎 файл прийнято: a.png"),
    ("tg.poller.recognized", {}, "🎤 розпізнано:"),
    ("tg.poller.silence", {}, "(тишина)"),
    ("tg.poller.not_recognized", dict(error="boom"), "Не розпізнав: boom"),
    ("tg.poller.pair_hint", {}, "Надішли /pair, щоб привʼязати цей чат до агента."),
    ("tg.poller.no_access", dict(chat_id="42"), "Цей чат не має доступу. chat_id: 42"),
    ("tg.poller.handler_failed", {}, "Впало на обробці команди. Дивись логи містка."),
    ("tg.poller.orphan.found", dict(who="T"), "Знайшлась розмова, яку ніхто тут не веде: T"),
    ("tg.poller.orphan.info", dict(cid="abcd1234", state="idle", events=7,
                                   projects=" · проекти p", branch=""),
     "id abcd1234 · стан idle · подій 7 · проекти p"),
    ("tg.poller.orphan.branch", dict(branch="task/x"), " · гілка task/x"),
    ("tg.poller.orphan.hint", dict(cid="abcd1234"),
     "Кнопка привʼяже її до того топіка, де ти натиснеш. Або /use abcd1234 там же."),
    ("tg.poller.orphan.btn_use", {}, "▶️ вести тут"),
    ("tg.poller.orphan.btn_drop", {}, "прибрати"),
])
def test_catalogue_text_equals_the_old_literal(text_id, values, old):
    assert _i18n.t(text_id, **values) == old
