"""The owner's Telegram topic texts, stream cards and merge-gate sentences (`telegram/topics.py`, `telegram/stream.py`, `merge/policy.py`) moved
into the message catalogue (`tg.topics.*`, `tg.stream.*`, `merge.policy.*`); in Ukrainian they must read byte for byte what the code printed before.

The expected strings below are the old literals copied from git HEAD before the move. The language is forced to `uk`.
"""
import types

import pytest

import rigcore.common.i18n as _i18n
import rigcore.merge.policy as policy
import rigcore.telegram.stream as stream
import rigcore.telegram.topics as topics

NL = "\n"


@pytest.fixture(autouse=True)
def uk(monkeypatch):
    monkeypatch.setattr(_i18n, "lang", lambda: "uk")


def t(text_id, **named):
    return _i18n.t(text_id, **named)


# ---------------------------------------------------------------- topics

def test_topic_name_default_and_command_menu(monkeypatch):
    assert topics.topic_name("   ") == "розмова"
    assert topics.topic_name("  my  task ") == "my task"
    sent = []
    monkeypatch.setattr(topics._transport, "tg", lambda method, **kw: sent.append((method, kw)))
    topics.set_commands()
    method, kw = sent[0]
    got = {c["command"]: c["description"] for c in kw["commands"]}
    assert method == "setMyCommands" and len(got) == len(topics.COMMANDS) == 36
    assert got["new"] == "почати розмову (у форумі — у власному топіку)"
    assert got["branch"] == "гілка задачі: без імені — показати, <назва> — приєднатись, master — відпустити"
    assert got["shot"] == "скриншот сторінки: /shot http://адреса"
    assert got["diff"] == "змінені файли; /diff <шлях> — сам diff"
    assert got["models"] == "рівні моделей: платні зі стелею і безкоштовні"
    assert got["help"] == "довідка"


def test_topic_recap_and_manage_topics_notice(monkeypatch):
    said = []
    monkeypatch.setattr(topics._canvas, "fetch_events", lambda cid, limit=20: [{"source": "user", "m": "do it\nnow"}])
    monkeypatch.setattr(topics._canvas, "message_text", lambda ev: ev["m"])
    monkeypatch.setattr(topics._notify, "say2", lambda chat, thread, text, **kw: said.append(text))
    topics.bind_recap("1", None, "c" * 32)
    assert said == ["Задача цієї розмови:\n\ndo it\nnow"]
    assert t("tg.topics.need_manage_topics") == ("Щоб я створював топіки сам, зроби мене адміністратором групи"
                                                  " з правом Manage Topics. Поки веду розмову тут.")


# ---------------------------------------------------------------- stream

@pytest.fixture
def card(monkeypatch):
    """The tool card with Telegram, the clock and the state file stubbed."""
    sent = []
    stream._TOOLS.clear()
    monkeypatch.setattr(stream, "tools_save", lambda key, st: None)
    monkeypatch.setattr(stream._text, "local_hm", lambda ts=None: "12:34")
    monkeypatch.setattr(stream._canvas, "tool_summary", lambda e: e["s"])
    monkeypatch.setattr(stream._transport, "tg", lambda method, thread=None, **kw: sent.append(kw.get("text")) or {"result": {"message_id": 7}})
    yield sent
    stream._TOOLS.clear()


def test_tools_card_and_progress_head(card, monkeypatch):
    n = stream.tools_apply("k-uk", "1", None, [{"s": "ls", "timestamp": "t"}, {"s": "cat", "timestamp": "t"}])
    assert n == 2
    assert card[0] == "⚙️ дії (2), оновлено 12:34:" + NL + "• 12:34 ls" + NL + "• 12:34 cat"
    monkeypatch.setattr(stream._config, "TOOL_TRAIL", 1)
    stream._TOOLS.clear()
    stream.tools_apply("k-uk2", "1", None, [{"s": "ls", "timestamp": "t"}, {"s": "cat", "timestamp": "t"}], label="🔎 рев'ю")
    assert card[1] == "🔎 рев'ю (2), раніше ще 1, оновлено 12:34:" + NL + "• 12:34 cat"
    assert stream.progress_body({"trail": ["a", "b", "💭 c"], "count": 5}) == "💭 думає, оновлено 12:34:" + NL + "💭 c"
    body = stream.progress_body({"trail": ["a", "b"], "count": 5})
    assert body == "⚙️ дії (5), раніше ще 1, оновлено 12:34:" + NL + "• b"
    monkeypatch.setattr(stream._config, "TOOL_TRAIL", 5)
    assert stream.progress_body({"trail": ["💭 c"], "count": 0}) == "💭 думає, оновлено 12:34:" + NL + "💭 c"
    assert stream.progress_body({"trail": ["a"], "count": 1}) == "⚙️ дії (1), оновлено 12:34:" + NL + "• a"


def test_task_list_and_static_labels(monkeypatch):
    monkeypatch.setattr(stream._canvas, "tasks_of_event", lambda e: [("✅", "one"), ("⬜", "two"), ("⬜", "three")])
    assert stream.tasks_view([{}]) == "📋 задачі (1 з 3):" + NL + "✅ one" + NL + "⬜ two" + NL + "⬜ three"
    assert t("tg.stream.typing") == "🤖 агент друкує…"
    assert t("tg.stream.actions_label") == "⚙️ дії"
    assert t("tg.stream.agent_head") == "🤖 агент:"
    assert t("tg.stream.no_messages") == "У цій розмові ще немає повідомлень."


def test_render_event_lines(monkeypatch):
    monkeypatch.setattr(stream._text, "local_hm", lambda ts=None: "09:05")
    monkeypatch.setattr(stream._canvas, "message_text", lambda ev: ev.get("text") or "")
    monkeypatch.setattr(stream._canvas, "is_own_echo", lambda text: text == "echo")
    monkeypatch.setattr(stream._room, "degenerate_answer", lambda text: text == "...")
    user = {"kind": "MessageEvent", "source": "user", "timestamp": "x"}
    assert stream.render(dict(user, text="echo")) == "🧑 повідомлення отримано"
    assert stream.render(dict(user, text="hello")) == "🧑 ти, 09:05:" + NL + "hello"
    agent = {"kind": "MessageEvent", "source": "agent", "timestamp": "x"}
    assert stream.render(dict(agent, text="...")) == (
        "🤖 агент завершив, але фінальна відповідь порожня ('...')." + NL
        + "Прошу переказати зроблене — відповідь буде наступним повідомленням.")
    assert stream.render(dict(agent, text="done", critic_result={"score": 0.8})) == (
        "🤖 агент, 09:05:" + NL + "done" + NL + "— критик: 0.8")
    assert stream.render(dict(agent, text="", llm_message={"reasoning_content": "a   b\nc"})) == "💭 роздуми: a b c"
    assert stream.render({"kind": "ActionEvent", "tool_name": "finish", "action": {"message": "all done"}}) == "🤖 агент:" + NL + "all done"
    assert stream.render({"kind": "ActionEvent", "tool_name": "bash", "arguments": {"command": "ls  -l"}}) == "⚙️ інструмент bash: ls -l"
    assert stream.render({"kind": "ActionEvent", "tool_name": "bash", "arguments": {}}) == "⚙️ інструмент bash"
    assert stream.render({"kind": "ActionEvent", "arguments": {}}) == "⚙️ інструмент дія"
    assert stream.render({"kind": "UserRejectObservation", "rejection_reason": "no   way", "rejection_source": "hook",
                          "tool_name": "bash"}) == "🚧 хук відхилив bash: no way"
    assert stream.render({"kind": "UserRejectObservation", "rejection_reason": "no", "rejection_source": "user"}) == (
        "🚧 user відхилив інструмент: no")
    assert stream.render({"kind": "ObservationEvent", "tool_name": "bash", "content": "Traceback (most recent)"}) == (
        "⚠️ результат: Traceback (most recent)")
    assert stream.render({"kind": "AgentErrorEvent", "error": "boom"}) == "❌ помилка (AgentErrorEvent): boom"
    assert stream.render({"kind": "ServerErrorEvent"}) == "❌ помилка (ServerErrorEvent): {\"kind\": \"ServerErrorEvent\"}"
    assert stream.render({"kind": "CondensationSummaryEvent"}) == "· сервіс: контекст стиснуто"
    assert stream.render({"kind": "PauseEvent"}) == "⏸ пауза"
    assert stream.render({"kind": "InterruptEvent"}) == "⛔ перервано"


def test_history_trail_and_header(monkeypatch):
    monkeypatch.setattr(stream._text, "local_hm", lambda ts=None: {"a": "10:00", "b": "10:07"}.get(ts, "12:00"))
    assert stream._trail_block(["x", "y"]) == "⚙️ дії (2):" + NL + "• x" + NL + "• y"
    assert stream._trail_block(["x", "y", "z"], limit=2, began="a", ended="b") == "⚙️ дії (3), 10:00-10:07, останні 2:" + NL + "• y" + NL + "• z"
    events = [{"kind": "MessageEvent", "source": "user", "text": "hi"},
              {"kind": "ActionEvent", "tool_name": "bash", "s": "ls", "timestamp": "a"},
              {"kind": "ActionEvent", "tool_name": "finish", "action": {"message": "fin"}, "timestamp": "b"},
              {"kind": "MessageEvent", "source": "agent", "text": "bye"},
              {"kind": "MessageEvent", "source": "other", "text": "zz"}]
    monkeypatch.setattr(stream._canvas, "fetch_events", lambda cid, kinds=None: events)
    monkeypatch.setattr(stream._canvas, "message_text", lambda e: e.get("text") or "")
    monkeypatch.setattr(stream._canvas, "tool_summary", lambda e: e["s"])
    assert stream.history_lines("c") == ["🧑 ти:" + NL + "hi", "⚙️ дії (1), 10:00:" + NL + "• ls", "🤖 агент, 10:07:" + NL + "fin",
                                         "🤖 агент:" + NL + "bye", "· other:" + NL + "zz"]
    said = []
    monkeypatch.setattr(stream._notify, "say", lambda chat, text, thread=None, **kw: said.append(text))
    monkeypatch.setattr(stream._notify, "say_plain", lambda chat, text, **kw: said.append(text), raising=False)
    monkeypatch.setattr(stream._notify, "say2", lambda chat, thread, text, **kw: said.append(text), raising=False)
    monkeypatch.setattr(stream._transport, "tg", lambda method, **kw: said.append(kw.get("text")) or {"ok": True}, raising=False)
    stream.dump_history("1", "c", 2)
    assert any(s and s.startswith("— історія, останні 2 з 5 повідомлень —") for s in said), said
    said.clear()
    stream.dump_history("1", "c", None)
    assert any(s and s.startswith("— історія, 5 повідомлень —") for s in said), said
    monkeypatch.setattr(stream._canvas, "fetch_events", lambda cid, kinds=None: [])
    said.clear()
    assert stream.dump_history("1", "c", None) == 0
    assert said == ["У цій розмові ще немає повідомлень."]


# ---------------------------------------------------------------- policy

def _numstat(monkeypatch, rows):
    monkeypatch.setattr(policy._canvas, "oh_post", lambda path, body: {"stdout": "".join("%s\t%s\t%s\n" % r for r in rows)})
    monkeypatch.setattr(policy._records, "project_policy_all", lambda: {})
    monkeypatch.setattr(policy._records, "recall_goal", lambda cid: {})


def test_diff_check_sentences(monkeypatch):
    _numstat(monkeypatch, [(3, 4, "a.py"), (1, 1, "b.py")])
    assert policy.automerge_diff_check(["proj"], "task/x", cid="c") == (True, "2 файл(ів), 9 рядків - рев'ю бачило весь дифф")
    _numstat(monkeypatch, [(3, 4, "a.py"), (1, 1, "deploy/x.yml")])
    ok, why = policy.automerge_diff_check(["proj"], "task/x")
    assert ok is False and why == "торкнулась заборонених шляхів: proj/deploy/x.yml"
    monkeypatch.setattr(policy, "automerge_runaway_cap", lambda projects: (1, 5))
    _numstat(monkeypatch, [(3, 4, "a.py"), (1, 1, "b.py")])
    assert policy.automerge_diff_check(["proj"], "task/x") == (False, "дифф завеликий для автозлиття: 2 файл(ів), 9 рядків (стельовий ліміт 1/5)")
    monkeypatch.setattr(policy, "automerge_runaway_cap", lambda projects: (100, 500))
    monkeypatch.setattr(policy._records, "recall_goal", lambda cid: {"review_bundle_truncated": True})
    assert policy.automerge_diff_check(["proj"], "task/x", cid="c") == (False, "рев'ю читало обрізаний пакет (2 файл(ів), 9 рядків) - невідомо, чи побачило весь дифф")

    def boom(path, body):
        raise RuntimeError("down")
    monkeypatch.setattr(policy._canvas, "oh_post", boom)
    assert policy.automerge_diff_check(["proj"], "task/x") == (False, "proj: дифф не прочитався (down)")
    assert policy.automerge_key_shape_check(["proj"], "task/x") == (None, "proj: не прочитав дифф (down)")
    assert policy.merge_tree_clean(["proj"], "task/x") == (None, "proj: не перевірив (down)")
    ok, why = policy.owner_merge_overlap(["proj"], "task/x")
    assert ok is False and why == "proj: не перевірив перетин (down)" and why.code == policy._code.UNMEASURED
    assert policy.OVERLAP_UNMEASURED == "не перевірив перетин"
    assert policy.owner_merge_overlap([], "task/x") == (False, "немає гілки чи проекту")


def test_key_shape_and_merge_tree(monkeypatch):
    monkeypatch.setattr(policy._canvas, "oh_post", lambda path, body: {"stdout": "+x"})
    monkeypatch.setattr(policy._git, "SECRET_SHAPES", ["x"])
    assert policy.automerge_key_shape_check(["proj"], "task/x") == (False, "proj: у дифі щось у формі ключа")
    monkeypatch.setattr(policy._git, "SECRET_SHAPES", ["q"])
    assert policy.automerge_key_shape_check(["proj"], "task/x") == (True, "чисто")
    monkeypatch.setattr(policy._canvas, "oh_post", lambda path, body: {"stdout": "RC:0\n"})
    assert policy.merge_tree_clean(["proj"], "task/x") == (True, "чисто (git merge-tree)")
    monkeypatch.setattr(policy._canvas, "oh_post", lambda path, body: {"stdout": "RC:1\nF:a.py\n"})
    assert policy.merge_tree_clean(["proj"], "task/x") == (False, "proj: злиття в базу дасть конфлікт")
    monkeypatch.setattr(policy._taskconflict, "kind", lambda files: policy._taskconflict.TASK_FILES)
    assert policy.merge_tree_clean(["proj"], "task/x") == (
        True, "чисто (git merge-tree); конфлікт лише у файлах задач - візьметься копія бази")


def test_gate_check_names_and_reasons(monkeypatch):
    row = {"branch": "task/x", "projects": ["proj"], "review_verdict": "ok", "review_overruled": False, "review_findings": []}
    monkeypatch.setattr(policy._records, "recall_goal", lambda cid: row)
    monkeypatch.setattr(policy._records, "row_projects", lambda r: r["projects"])
    monkeypatch.setattr(policy, "merge_allowed", lambda cid: (True, "ok"))
    monkeypatch.setattr(policy._hygiene, "hygiene_gate", lambda cid, r: (True, "чисто"))
    monkeypatch.setattr(policy, "merge_tree_clean", lambda projects, branch: (True, "tree"))
    monkeypatch.setattr(policy, "owner_merge_overlap", lambda projects, branch: (True, "ov"))
    monkeypatch.setattr(policy, "automerge_diff_check", lambda projects, branch, cid=None: (True, "df"))
    monkeypatch.setattr(policy, "automerge_key_shape_check", lambda projects, branch: (True, "ks"))
    monkeypatch.setattr(policy._git, "project_demo", lambda project, r: "demo")
    monkeypatch.setattr(policy._preview, "preview_merge_check", lambda cid, project, r: (True, "pv"))
    ok, checks = policy.automerge_conditions("c")
    assert ok is True
    assert [(c[0], c[1]) for c in checks] == [
        ("прогін і рев'ю (ворота)", True), ("вердикт для автозлиття", True), ("гігієна гілки", True), ("git merge-tree", True),
        ("перетин з незакоміченим", True), ("рев'ю бачило весь дифф (і межі, і заборонені шляхи)", True),
        ("сканування ключів", True), ("прев'ю proj", True)]
    assert checks[1][2] == "ok, без знахідок вище дрібних"
    row["review_verdict"] = "changes"
    assert policy.automerge_conditions("c")[1][1][2] == "changes"
    row["review_verdict"] = None
    assert policy.automerge_conditions("c")[1][1][2] == "немає"
    row["review_overruled"] = True
    assert policy.automerge_conditions("c")[1][1][2] == "перекрито людиною"
    row["review_overruled"] = False
    row["review_verdict"] = "ok"
    row["review_findings"] = [{"severity": "major"}]
    monkeypatch.setattr(policy._findings, "sev_key", lambda f: "major")
    assert policy.automerge_conditions("c")[1][1][2] == "знахідки вище дрібних"
    row["branch"] = None
    ok, checks = policy.automerge_conditions("c")
    assert ok is False and checks[-1] == ("гілка", False, "немає гілки чи проекту")


def test_room_outcome_and_review_sentences(monkeypatch):
    why = policy.room_outcome_blocks({"outcome": "partial", "outcome_note": "half   of it"})
    assert why == "кімната сама каже: partial - half of it" and why.code == policy._code.BLOCKED
    assert policy.room_outcome_blocks({"outcome": "blocked"}) == "кімната сама каже: blocked"
    monkeypatch.setattr(policy._outcome, "done_claim_problem", lambda row, head: "прогін червоний")
    assert policy.room_outcome_blocks({"outcome": "done"}) == "кімната сказала done, але прогін червоний"
    assert t("merge.policy.head_unread") == "голову гілки не прочитав - схвалення рев'ю не перевірити"
    assert t("merge.policy.approval_stale", bound="abcd1234", now="ffff0000") == (
        "рев'ю схвалило голову abcd1234, а гілка тепер на ffff0000 - потрібне нове рев'ю")
    assert t("merge.policy.review_void", rounds=3) == ("рев'ю завершилось без вердикту (кіл: 3) - "
                                                        "це не заперечення, просто порожня відповідь")
    assert t("merge.policy.review_not_run") == "рев'ю не проходило - без нього злиття немає"


def test_run_sentences_and_failure_text():
    assert t("merge.policy.stage0", line="vitest ok") == "етап 0 (зробити перевірку): тест запускається, червоний очікується - vitest ok"
    assert t("merge.policy.run_narrowed", line="Tests: 4 passed") == "прогін у записі звужений (Tests: 4 passed) - для гілки потрібен повний"
    assert t("merge.policy.last_red", line=t("merge.policy.no_details")) == "останній прогін червоний: без подробиць"
    assert t("merge.policy.green_run") == "зелений прогін"
    assert t("merge.policy.no_suite", scope="лише білд") == " - лише білд (проект без тестового набору)"
    assert t("merge.policy.docs_only") == "дифф без коду (лише текст) - прогін тут незастосовний"
    assert t("merge.policy.no_measured_run", why=" (base-state: не виміряно)") == (
        "рев'ю ok, але на цій голові немає виміряного прогону (base-state: не виміряно) - схвалення без виміряного прогону не приймається; "
        "зеленого прогону не зафіксовано - невідоме це не зелене")
    assert t("merge.policy.no_code_changes", seen=2, skipped="a, b") == (
        "у гілці немає змін коду: 2 файл(ів), усе - артефакти прогонів або згенероване (a, b)")
    assert t("merge.policy.owner_leftover", project="p", files="a.ts") == (
        "p: незакомічене в основній теці (a.ts) - залишок кімнати чи копія того, що несе злиття; буде збережено патчем і прибрано")
    assert t("merge.policy.no_overlap") == "не перетинається з незакоміченим"
    assert t("merge.policy.task_work") == "робота задачі"
    text = policy.merge_failure_text([("proj", "conflict", "x  y"), ("lib", "merged", "")], "task/x")
    assert text.startswith("Не вдалось злити - proj: ") and text.endswith(" Гілка `task/x` лишилась.")
    assert policy.merge_failure_text([], "task/x") == "Не вдалось злити - без подробиць. Гілка `task/x` лишилась."
