"""`rigcore.telegram.callbacks` - what a pressed inline button does.

`handle_callback` acknowledges the press at once (a callback query expires in about fifteen seconds), checks that the chat and the
person may press it, and then looks the data up in two ordered tables: `CALLBACKS_ANY` (buttons that need no binding: the card
buttons, the project picker, the rig check) and `CALLBACKS_BOUND` (buttons that act on the conversation bound here: pause, retry,
profile, answers, confirmation). One function per button, `cb_<data>(tap)`; `Tap` carries what Telegram sent and the two ways to
answer it (`ack`, `toast`).

Layer 12, the Telegram package.
"""
import requests

from rigcore import admission as _admission
from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.backend as _backend
import rigcore.common.config as _config
import rigcore.common.mergecode as _code
import rigcore.common.state as _state
import rigcore.common.text as _text
from rigcore import decide as _decide
from rigcore import dispatch as _dispatch
from rigcore import git as _git
import rigcore.merge.conflicts as _conflicts
import rigcore.merge.finish as _finish
import rigcore.merge.policy as _policy
from rigcore import notify as _notify
from rigcore import records as _records
import rigcore.review.fixround as _revfixround
import rigcore.review.start as _revstart
import rigcore.review.watch as _revwatch
from rigcore import room as _room
import rigcore.telegram.access as _access
import rigcore.telegram.ask as _ask
import rigcore.telegram.commands as _commands
import rigcore.telegram.topics as _topics
import rigcore.telegram.transport as _transport


CARD_BUTTONS = {"mrg": "merge", "nomrg": "park", "rvskip": "overrule", "rvfix": "fix", "rvtask": "task",
                "rvmin": "minors", "revsub": "reviewer", "pvup": "preview",
                "amstop": "automerge_stop", "amrevert": "revert", "rvbld": "buildfix", "mkmrg": "mark_merged"}

CARD_TOASTS = {"mrg": "Перевіряю ворота й зливаю", "nomrg": "Лишаю гілку", "rvskip": "Записала",
               "rvfix": "Віддаю задачі", "rvtask": "Роблю задачу", "rvmin": "Віддаю дрібниці",
               "revsub": "Запускаю рев'ювера", "pvup": "Піднімаю прев'ю",
               "amstop": "Зупиняю автозлиття", "amrevert": "Відкочую злиття",
               "rvbld": "Віддаю помилки збірки", "mkmrg": "Записую: злито"}


def inbound_thread(chat_id, thread):
    """A message or a button from an old topic of a task lands in the task's current topic when the old one has
    no binding of its own (the migration merged it into the task's topic). One with a binding is left alone."""
    if not thread or _records.chat_binding_exists(_text.bkey(chat_id, thread)):
        return thread
    try:
        return _notify.topic_alias(chat_id, thread)[1]
    except Exception:                                            # noqa: BLE001
        return thread


class Tap:
    """One pressed button: what Telegram sent, where it was pressed, and the two ways to answer it. The handlers of the buttons take this."""

    def __init__(self, cq):
        self.cq = cq
        self.data = cq.get("data") or ""
        self.msg = cq.get("message") or {}
        self.chat_id = str((self.msg.get("chat") or {}).get("id"))
        self.thread = inbound_thread(self.chat_id, self.msg.get("message_thread_id"))
        self.cq_id = cq.get("id")
        self.b = None          # the binding of this chat or topic, once read
        self.prefix = ""       # the word before the first colon of the data
        self.cid = None        # the conversation bound here, once known
        self._acked = False

    def ack(self):
        if self._acked:
            return
        self._acked = True
        _transport.tg("answerCallbackQuery", callback_query_id=self.cq_id)

    def toast(self, text, alert=False):
        if not text:
            return
        answer = _transport.tg("answerCallbackQuery", callback_query_id=self.cq_id, text=text[:180], show_alert=alert)
        # The popup is gone once the query has expired - and it always has, for the slow actions. Then the
        # only place the outcome can still be seen is the topic itself.
        if not (answer or {}).get("ok"):
            _notify.say2(self.chat_id, self.thread, text[:300])


def cb_card(tap):
    """The buttons of a card."""
    data, msg, chat_id, prefix, toast = tap.data, tap.msg, tap.chat_id, tap.prefix, tap.toast
    message_id = msg.get("message_id")
    if message_id and prefix != "revsub":
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    cid_act, row_act = _records.goal_row_by_short(data.split(":", 1)[1])
    if not row_act:
        toast("Не знайшла цю задачу", True)
        return
    toast(CARD_TOASTS.get(prefix, "Роблю"))
    _decide.card_act(cid_act, CARD_BUTTONS[prefix], source="telegram", message_id=message_id)


def cb_drop(tap):
    """The button `drop:`."""
    data, msg, chat_id, thread, toast = tap.data, tap.msg, tap.chat_id, tap.thread, tap.toast
    message_id = msg.get("message_id")
    if message_id:
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    short = data.split(":", 1)[1]
    found = None
    try:
        listing = _canvas.oh_get("/conversations/search", limit=50) or {}
        items = listing.get("items") if isinstance(listing, dict) else listing
        for item in items or []:
            if str(item.get("id") or "").startswith(short):
                found = str(item["id"])
    except Exception as e:                                   # noqa: BLE001
        _common.log("прибрати:", str(e)[:100])
    if not found:
        # The conversation is already gone — then a message about it is about nothing. We remove the line
        # rather than answering with an error to the only action a person can take here.
        if message_id:
            _transport.tg("deleteMessage", chat_id=chat_id, message_id=message_id)
        toast("Розмови вже немає - прибрала повідомлення")
        return
    toast("Прибираю")
    # A line about a conversation goes together with the conversation: otherwise a mention of something that
    # no longer exists stays in General.
    if message_id:
        _transport.tg("deleteMessage", chat_id=chat_id, message_id=message_id)
    for path in ("/conversations/%s/goal/stop", "/conversations/%s/pause"):
        try:
            _canvas.oh_post(path % found, {})
        except Exception:                                    # noqa: BLE001
            pass
    _git.release_claims(found)
    try:
        requests.delete(_backend.api_base() + "/conversations/" + found, timeout=40, headers=_canvas.oh_headers())
    except Exception as e:                                   # noqa: BLE001
        _common.log("прибрати:", str(e)[:100])
    _notify.say2(chat_id, thread, "Прибрала розмову %s." % short)


def cb_rvtask(tap):
    """The button `rvtask:`."""
    data, msg, chat_id, thread, cid, toast = tap.data, tap.msg, tap.chat_id, tap.thread, tap.cid, tap.toast
    message_id = msg.get("message_id")
    if message_id:
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    short = data.split(":", 1)[1]
    cid, row = _records.goal_row_by_short(short)
    if not row:
        toast("Не знайшла цю задачу", True)
        return
    toast("Роблю задачу")
    heir = _revfixround.findings_task(cid)
    if heir:
        _notify.say2(chat_id, thread,
             "Завів окрему задачу з знахідок рев'ю (%s). План ляже у файл, тож сторож рахуватиме " % str(heir)[:8]
             + "пункти як звичайну роботу.")
    else:
        _notify.say2(chat_id, thread,
             "Задачу не завів: або знахідок немає в памʼяті, або проект зайнятий - тоді вона в черзі.")


def cb_rvmin(tap):
    """The button `rvmin:`."""
    data, msg, chat_id, thread, cid, toast = tap.data, tap.msg, tap.chat_id, tap.thread, tap.cid, tap.toast
    message_id = msg.get("message_id")
    if message_id:
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    short = data.split(":", 1)[1]
    cid, row = _records.goal_row_by_short(short)
    if not row:
        toast("Не знайшла цю задачу", True)
        return
    toast("Віддаю дрібниці")
    branch = row.get("branch")
    minors = _revfixround.review_minors(cid)
    smells = list(row.get("merge_smells") or [])
    _room.deliver_review(cid, branch, _revfixround.minors_fix_note(minors, smells))
    # The question will come back by itself: its key changes together with the branch's head.
    row["merge_asked"] = False
    row["merge_asked_key"] = ""
    _records.save_goal(cid, row)
    _notify.say2(chat_id, thread,
         "Віддав задачі %d пункт(ів) на розбір. Питання про злиття повернеться, коли гілка зміниться." % (len(minors) + len(smells)))


def cb_rvfix_rvskip(tap):
    """The button `rvfix:`, `rvskip:`."""
    data, msg, chat_id, thread, cid, toast = tap.data, tap.msg, tap.chat_id, tap.thread, tap.cid, tap.toast
    message_id = msg.get("message_id")
    if message_id:
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    short = data.split(":", 1)[1]
    cid, row = _records.goal_row_by_short(short)
    if not row:
        toast("Не знайшла цю задачу", True)
        return
    branch = row.get("branch")
    note = str(row.get("review_note") or "")
    if data.startswith("rvfix:"):
        toast("Віддаю задачі")
        _room.deliver_review(cid, branch, note)
        _notify.say2(chat_id, thread,
             "Віддав дефекти задачі. Вона працює над ними, і коли гілка зміниться - рев'ю буде "
             "знову (на ту саму голову двічі не ходимо).")
        return
    # I disagree: the reviewer could be wrong, and that is information too. We lift the block on merging but
    # leave a trace — who exactly overrode the verdict is visible in the goal memory.
    toast("Записала")
    row["review_ok"] = True
    row["review_overruled"] = True
    _records.save_goal(cid, row)
    _notify.say2(chat_id, thread,
         "Записав: вердикт перекрито тобою, злиття розблоковано. Гілка `%s`." % (branch or "-"))


def cb_revsub(tap):
    """The button `revsub:`."""
    data, chat_id, thread, cid, toast = tap.data, tap.chat_id, tap.thread, tap.cid, tap.toast
    short = data.split(":", 1)[1]
    cid, row = _records.goal_row_by_short(short)
    if not row:
        toast("Не знайшла цю задачу", True)
        return
    branch = row.get("branch")
    projects = _records.row_projects(row)
    title = row.get("title") or row.get("objective") or "задача"
    if not branch:
        toast("Гілки в цієї задачі немає", True)
        return
    existing = row.get("review_cid")
    if existing:
        toast("Рев'ювер уже працює")
        _notify.say2(chat_id, thread,
             "Незалежний рев'ювер уже читає гілку `%s` (%s) - чекаю вердикт."
             % (branch, str(existing)[:8]))
        return
    # Asked before starting rather than read off a None afterwards: a refusal has a reason, and
    # "не вдалось запустити - спробуй ще раз пізніше" is the wrong thing to tell somebody about a
    # branch that carries nothing or has already had three readers say nothing.
    stop = _revstart.review_refused(cid, projects, branch)
    if stop:
        toast("Не ставлю", True)
        _notify.say2(chat_id, thread, "Рев'ювера не ставлю: %s." % stop)
        return
    toast("Запускаю рев'ювера")
    rcid = _revstart.start_reviewer(cid, projects, branch, title)
    if not rcid:
        _notify.say2(chat_id, thread, "Рев'ювера не вдалось запустити - спробуй ще раз пізніше.")
        return
    row["review_cid"] = str(rcid)
    _records.save_goal(cid, row)
    _notify.say2(chat_id, thread,
         "Поставив незалежного рев'ювера на гілку `%s` - окрема розмова, читає дифф з нуля, "
         "не та, що робила задачу. Вердикт повернеться сюди ж." % branch)


def cb_cfapply_cfreject(tap):
    """The button `cfapply:`, `cfreject:`."""
    data, msg, chat_id, thread, cid, toast = tap.data, tap.msg, tap.chat_id, tap.thread, tap.cid, tap.toast
    message_id = msg.get("message_id")
    if message_id:
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    short = data.split(":", 1)[1]
    cid, row = _records.goal_row_by_short(short)
    if not row:
        toast("Не знайшла цю задачу", True)
        return
    branch = row.get("branch")
    projects = _records.row_projects(row)
    title = row.get("title") or row.get("objective") or "задача"
    conflicts = dict(row.get("conflicts") or {})
    pending = [p for p in projects if (conflicts.get(p) or {}).get("state") == "proposed"]
    if not pending or not branch:
        toast("Немає пропозиції, яку можна застосувати чи відхилити", True)
        return
    if data.startswith("cfreject:"):
        toast("Відхиляю")
        for project in pending:
            entry = dict(conflicts[project])
            entry["state"] = "rejected"
            conflicts[project] = entry
        row["conflicts"] = conflicts
        _records.save_goal(cid, row)
        # Exactly today's fallback, unchanged: git_finish_branch() re-attempts the merge, hits
        # the same conflict, sees this key already answered "rejected", and does not dispatch a
        # second resolver - it resets, keeps the branch, and says why, same as before this task.
        results = _finish.git_finish_branch(cid, projects, branch, " ".join(str(title).split())[:110], source="conflict-reject")
        stuck = [p for p, state, _h in results if not _code.landed(state)]
        if stuck:
            _notify.say2(chat_id, thread, _policy.merge_failure_text(results, branch))
        return
    toast("Застосовую")
    results = []
    for project in pending:
        entry = conflicts[project]
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        ok, detail, master_commit = _conflicts.apply_conflict_patch(cid, project, branch, entry, title)
        if ok:
            branch_head_then = (entry.get("key") or "").split(":", 1)[0]
            _conflicts._cleanup_merged_branch(cid, project, root, branch, branch_head_then, master_commit)
            entry = dict(entry)
            entry["state"] = "applied"
            results.append((project, _code.MERGED, master_commit))
            # rig-bridge-2026-09-28: apply_conflict_patch() now moves the task file to done/
            # itself, inside its own integration worktree, before the target ever advances - the
            # same design git_finish_branch() already uses. A second, direct move here would run
            # against the owner's tree again, exactly what this task removed.
        else:
            results.append((project, _code.PATCH_FAILED, detail))
        conflicts[project] = entry
    row["conflicts"] = conflicts
    merged = [r for r in results if r[1] == _code.MERGED]
    row["committed"] = True
    row["merged"] = bool(merged) or bool(row.get("merged"))
    _records.save_goal(cid, row)
    # Unconditional, same as git_finish_branch()'s own end: a project stays claimed by nobody
    # once its merge attempt (by whichever path) is done, success or failure alike.
    try:
        _git.release_claims(cid)
    except Exception as e:                                   # noqa: BLE001
        _common.log("claim:", "не відпустив: %s" % str(e)[:100])
    if merged:
        _notify.say2(chat_id, thread, "Злито в %s розв'язанням конфлікту: %s. Гілку видалено, проект відпущено."
             % (_git.merge_target(projects), ", ".join("%s %s" % (p, h) for p, s, h in results if s == _code.MERGED)))
    stuck = [r for r in results if r[1] != _code.MERGED]
    if stuck:
        _notify.say2(chat_id, thread, _policy.merge_failure_text(results, branch))


def cb_mrg_nomrg(tap):
    """The button `mrg:`, `nomrg:`."""
    data, msg, chat_id, thread, cid, toast = tap.data, tap.msg, tap.chat_id, tap.thread, tap.cid, tap.toast
    message_id = msg.get("message_id")
    if message_id:
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    short = data.split(":", 1)[1]
    cid, row = _records.goal_row_by_short(short)
    if not row:
        toast("Не знайшла цю задачу", True)
        return
    branch = row.get("branch")
    projects = row.get("projects") or []
    title = row.get("title") or row.get("objective") or "задача"
    if not branch:
        toast("Гілки в цієї задачі немає", True)
        return
    if data.startswith("mrg:"):
        # A refusal must be a step, not a dead end: if what is missing is the review — we set a reviewer going
        # and come back with the question ourselves, instead of teaching a person that the button sometimes fails.
        allowed, why = _policy.owner_merge_allowed(cid, "telegram")      # (unreached: `cb_card` takes `mrg:` first) the same owner's rule as every merge door
        if not allowed:
            toast("Не зливаю", True)
            if _code.gate_code(allowed, why) == _code.NEEDS_REVIEW:
                rcid = row.get("review_cid")
                if not rcid:
                    rcid = _revstart.start_reviewer(cid, projects, branch, title)
                    if rcid:
                        row["review_cid"] = str(rcid)
                        _records.save_goal(cid, row)
                # The claim used to be unconditional, and was already untrue whenever
                # `start_reviewer` returned None. With a refusal rule in front of it that stops
                # being rare, and a person told a reviewer is reading waits for a verdict that
                # nobody is coming to give.
                if rcid:
                    _notify.say2(chat_id, thread,
                         "Не зливаю: %s.\n\nПоставив незалежного рев'ювера на `%s` - він читає дифф з "
                         "нуля. Спитаю про злиття, коли буде вердикт." % (why, branch))
                else:
                    _notify.say2(chat_id, thread,
                         "Не зливаю: %s.\n\nІ рев'ювера не ставлю: %s. Вердикту сам собою не буде - "
                         "або дай гілці коміт, або перекрий вердикт кнопкою."
                         % (why, _revstart.review_refused(cid, projects, branch) or "не створився"))
            else:
                _notify.say2(chat_id, thread,
                     "Не зливаю: %s. Потрібен зафіксований зелений прогін - невідоме не є зеленим."
                     % why)
            return
        toast("Зливаю")
        results = _finish.git_finish_branch(cid, projects, branch, " ".join(str(title).split())[:110], source="telegram-button")
        row = _records.recall_goal(cid) or row            # the merge wrote to the record (merged, merge_missing ...): save over THAT, not the row read before it
        merged = ["%s %s" % (p, h) for p, state, h in results if state == _code.MERGED]
        already = [p for p, state, _h in results if state == _code.ALREADY]
        stuck = [p for p, state, _h in results if not _code.landed(state)]
        if already and not merged and not stuck:
            row["merged"] = True
            row.pop("branch", None)
            _records.save_goal(cid, row)
            _notify.say2(chat_id, thread,
                 "Цю гілку вже злито раніше - нічого робити. Запис закрив, більше не питаю."
                 )
            return
        row["committed"] = True
        row["merged"] = bool(merged) or bool(row.get("merged"))        # never False over the merge step's own True
        _records.save_goal(cid, row)
        if merged:
            _notify.say2(chat_id, thread, "Злито в %s: %s. Гілку видалено, проект відпущено."
                 % (_git.merge_target(projects), ", ".join(merged)))
        if stuck:
            _notify.say2(chat_id, thread, _policy.merge_failure_text(results, branch))
        return
    toast("Лишаю гілку")
    done, freed = _git.detach_branch(cid, projects)
    row["parked"] = branch
    row.pop("branch", None)
    _records.save_goal(cid, row)
    _notify.say2(chat_id, thread,
         "Гілку `%s` лишила як є — робота в ній збережена. Дерево на %s (%s), проект відпущено (%s), тож наступні задачі можуть починати." % (branch, _git.merge_target(projects), ", ".join("%s -> %s" % p for p in done),
                                      ", ".join(freed) or "нічого"))


def cb_ok_no(tap):
    """The button `ok:`, `no:`."""
    data, msg, chat_id, thread, b, cid, toast = tap.data, tap.msg, tap.chat_id, tap.thread, tap.b, tap.cid, tap.toast
    message_id = msg.get("message_id")
    if message_id:
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    short = data.split(":", 1)[1]
    cid = (b or {}).get("conversation_id") or ""
    if not cid.startswith(short):
        found = _canvas.find_conversation(short) or {}
        cid = found.get("agent_cid") or found.get("id") or ""
    if not cid:
        toast("Не знайшов цю розмову", True)
        return
    accept = data.startswith("ok:")
    try:
        _canvas.oh_post("/conversations/%s/events/respond_to_confirmation" % cid,
                {"accept": accept,
                 "reason": "" if accept else "Не дозволено: небезпечна дія, знайди інший шлях."})
    except Exception as e:
        toast("Не вдалось: %s" % str(e)[:80], True)
        return
    toast("Дозволено" if accept else "Відмовлено")
    _notify.say2(chat_id, thread,
         "Дію дозволено, продовжую." if accept else "Дію заборонено - хай шукає інший шлях.")


def cb_heavy(tap):
    """The button `heavy:`."""
    data, msg, chat_id, thread, toast = tap.data, tap.msg, tap.chat_id, tap.thread, tap.toast
    message_id = msg.get("message_id")
    if message_id:
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    if data == "heavy:stay":
        toast("Лишаю тут")
        return
    toast("Передаю справи")
    # `/next` already knows how to ask a conversation to hand over and open a new one — I do not duplicate that logic.
    _commands.handle(chat_id, "/next продовжити цю ж задачу з чистим контекстом", thread)


def cb_use(tap):
    """The button `use:`."""
    data, msg, chat_id, thread, toast = tap.data, tap.msg, tap.chat_id, tap.thread, tap.toast
    # The same path as the /use command: find it, give it a topic, bind it. Two implementations of one action
    # would sooner or later diverge.
    message_id = msg.get("message_id")

    def drop_keyboard():
        # The offer is one-shot: while the button stayed in place, every repeated press created another topic —
        # `ensure_topic` without a thread makes a new one each time.
        if message_id:
            _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
               reply_markup={"inline_keyboard": []})

    found = _canvas.find_conversation(data[4:])
    if not found:
        drop_keyboard()
        toast("Не знайшов такої розмови", True)
        return
    already = None
    for key, row in _records.binding_rows():
        if (row or {}).get("conversation_id") != found["id"]:
            continue
        tail = key.split(":")[-1]
        other = int(tail) if tail.isdigit() else None
        # A binding to a deleted topic is not "already in progress" but litter: without this check the
        # conversation could never be bound anywhere again.
        if other and not _topics.topic_alive(chat_id, other):
            with _state.LOCK:
                if _records.discard_binding(key):
                    _state.save_state(_state.STATE)
            _common.log("привʼязку прибрано — топіка", other, "немає")
            continue
        already = key
        break
    if already:
        drop_keyboard()
        toast("Ця розмова вже ведеться в іншому топіку")
        return
    if _revwatch.is_reviewer(found["id"]):
        drop_keyboard()
        toast("Це рев'ювер - він говорить у топіку своєї задачі", True)
        return
    target = _topics.ensure_topic(chat_id, thread, _text.clean_title(found) or found["id"][:8])
    _topics.bind(chat_id, found["id"], thread=target, named=bool(_text.clean_title(found)))
    drop_keyboard()
    toast("Веду тут")
    _notify.say2(chat_id, target, "Тепер веду цю розмову тут: «%s»" % (_text.clean_title(found) or found["id"][:8]))
    # A binding broadcasts only what comes next, so the task the conversation started from has to be shown.
    _topics.bind_recap(chat_id, target, found["id"])


def cb_a_profiles(tap):
    """The button `a:profiles`."""
    chat_id, thread, toast = tap.chat_id, tap.thread, tap.toast
    _notify.say_kb(chat_id, "Профіль для цієї розмови:", _ask.kb_profiles(), thread)
    toast("Обери профіль")


def cb_a_back(tap):
    """The button `a:back`."""
    chat_id, thread, toast = tap.chat_id, tap.thread, tap.toast
    _notify.say_kb(chat_id, "Керування:", _ask.kb_actions(), thread)
    toast("")


# the picker shows up on a topic with nothing bound yet, so all of its callbacks have to be
# handled before the "is this bound?" guard below
def cb_project_group(tap):
    """The button `ng:`."""
    data, msg, chat_id, thread, toast = tap.data, tap.msg, tap.chat_id, tap.thread, tap.toast
    container = data[3:]
    prompt = (("Пакети в %s:" % container) if container else
              "Який проект? Оберу його для цього топіка й відкрию розмову:")
    keyboard = _ask.project_picker(container or None)
    # edit in place: sending a new card would leave the previous one live, and both could still
    # create a conversation
    mid = (msg or {}).get("message_id")
    edited = False
    if mid:
        d = _transport.tg("editMessageText", chat_id=chat_id, message_id=mid, text=prompt,
               reply_markup=keyboard)
        edited = bool(d.get("ok"))
        if edited:
            _ask.pick_offered(_text.bkey(chat_id, thread), mid)
    if not edited:
        r = _notify.say_kb(chat_id, prompt, keyboard, thread)
        _ask.pick_offered(_text.bkey(chat_id, thread), ((r or {}).get("result") or {}).get("message_id"))
    toast(container or "усі проекти")


def cb_project_new(tap):
    """The button `nn:`."""
    chat_id, thread, toast = tap.chat_id, tap.thread, tap.toast
    key = _text.bkey(chat_id, thread)
    _ask.clear_pick(key, chat_id, "Новий проект — чекаю назву.")
    _ask.set_awaiting(key, "new_project")
    _notify.say2(chat_id, thread,
         "Надішли назву нового проекту одним словом (маленькі літери, цифри, дефіс) —"
         " створю теку в %s і відкрию розмову під неї.%s"
         "Або /cancel, щоб не створювати." % (_config.CANVAS_PROJECT_ROOT, _common.NL))
    toast("Чекаю назву")


def cb_project_pick(tap):
    """The button `np:`."""
    data, chat_id, thread, toast = tap.data, tap.chat_id, tap.thread, tap.toast
    name = data[3:]
    key = _text.bkey(chat_id, thread)
    # "-" is a deliberate no-project conversation, working dir /workspace
    if name != "-" and name not in _git.known_projects():
        toast("Такого проекту вже немає", True)
        return
    # The choice is made in General while the work will happen in a topic — so it must be remembered on the
    # topic, otherwise the setting stays in a room where nobody works and governs the next task.
    if _topics.is_forum(chat_id) and not thread:
        thread = _topics.ensure_topic(chat_id, thread, ("🆕 " + name) if name != "-" else "🆕 Нова задача")
        tap.thread = thread              # toast() answers in the topic the work moves to
        key = _text.bkey(chat_id, thread)
    with _state.LOCK:
        _records.binding_for_update(key)
    _records.set_binding_projects(key, [] if name == "-" else [name])
    _ask.set_awaiting(key, "no_project" if name == "-" else None)
    toast("Без проекту" if name == "-" else "Проект: " + name)
    # The text of the task that was waiting for an answer travels with the command — otherwise choosing a
    # project would cost the user retyping the task.
    pending = ""
    with _state.LOCK:
        row = (_records._bindings_of(key) or {}).get(key) or {}
        pending = row.pop("pending_task", "") or ""
        if pending:
            _state.save_state(_state.STATE)
    _commands.handle(chat_id, ("/new " + pending) if pending else "/new", thread)


# Above the binding guard on purpose: "is anything lying to me" is a question about the rig, not about
# this topic's conversation, and it has to work in a topic bound to nothing.
def cb_a_checknow(tap):
    """The button `a:checknow`."""
    msg, chat_id, thread, toast = tap.msg, tap.chat_id, tap.thread, tap.toast
    message_id = msg.get("message_id")
    # Take the button away first - the one-shot pattern this file already uses for retry. It is the
    # weakest of the guards (the real ones are the flock and the cooldown on 104) but it stops the
    # double-tap before it becomes an ssh call.
    if message_id:
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    toast("Перевірка запущена, звіт прийде сюди")
    _commands.start_rig_check(chat_id, thread)


def cb_a_pause_resume_stop(tap):
    """The button `a:pause`, `a:resume`, `a:stop`."""
    data, chat_id, thread, cid, toast = tap.data, tap.chat_id, tap.thread, tap.cid, tap.toast
    action = data.split(":")[1]
    if action == "resume":
        ok, why = _admission.may_resume(cid, operator=True)         # a resume is a start: the one gate (a person's own: it lifts their stop)
        if not ok:
            toast("Не можна: %s" % why[:150])
            return
    _canvas.agent_control(cid, action)
    if action != "resume":
        _records.note_pause(cid, "telegram button", "a person asked for it")
    if action == "stop":
        _records.mark_operator_stop(cid, "telegram stop button")  # nothing automatic wakes it again
    label = {"pause": "⏸ Пауза", "resume": "▶️ Далі", "stop": "⛔ Зупинено"}[action]
    toast(label)
    # a toast vanishes; stopping an agent is worth being able to scroll back to
    _notify.say(chat_id, {"pause": "⏸ Поставив на паузу.",
                  "resume": "▶️ Продовжую.",
                  "stop": "⛔ Зупинив агента."}[action], thread=thread)


def cb_a_retry(tap):
    """The button `a:retry`."""
    chat_id, thread, cid, toast = tap.chat_id, tap.thread, tap.cid, tap.toast
    previous = _commands.last_user_text(cid)
    key = _text.bkey(chat_id, thread)
    if previous:
        # take the button away first: a second tap would run the task twice
        ok, why = _admission.may_resume(cid, operator=True)
        if not ok:
            toast("Не можна: %s" % why[:150])
            return
        if not _ask.clear_retry(key, chat_id, "🔁 Повторив: " + previous[:300]):
            _notify.say(chat_id, "🔁 Повторив: " + previous[:200], thread=thread)
        _canvas.send_message(cid, previous)
        _common.poll_now(key)
        toast("Надіслав знову")
        return
    # No user message to repeat - every room the panel or `room-outcome-audit` dispatches is
    # like this (`dispatch_task` deliberately sends no opening message), and a Telegram room can
    # error before its first reply too. Resending has nothing to resend, so this falls back to
    # what review-server's own panel "run" button does instead: resume execution from wherever
    # the room stopped (`canvas_run`) - that needs no prior message at all.
    ok, why = _admission.may_resume(cid, operator=True)   # a resume is a start: the same gate as every other (a person's own)
    if not ok:
        toast("Не можна: %s" % why[:150])
        return
    _canvas.canvas_run(cid)
    if not _ask.clear_retry(key, chat_id, "🔁 Відновив без повідомлення — нічого було повторювати"):
        _notify.say(chat_id, "🔁 Відновив без повідомлення — нічого було повторювати.", thread=thread)
    _common.poll_now(key)
    toast("Відновив")


def cb_a_diff(tap):
    """The button `a:diff`."""
    chat_id, thread, toast = tap.chat_id, tap.thread, tap.toast
    toast("Збираю зміни…")
    _commands.handle(chat_id, "/diff", thread)


def cb_a_cost(tap):
    """The button `a:cost`."""
    chat_id, thread, toast = tap.chat_id, tap.thread, tap.toast
    toast("Рахую…")
    _commands.handle(chat_id, "/cost", thread)


def cb_profile_pick(tap):
    """The button `p:`."""
    data, chat_id, thread, cid, toast = tap.data, tap.chat_id, tap.thread, tap.cid, tap.toast
    name = data[2:]
    r = _dispatch.switch_profile(cid, name)
    toast("Профіль: %s" % (r.get("model") or name))
    _notify.say(chat_id, "Профіль: %s\nМодель: %s" % (r.get("name") or name, r.get("model") or "?"),
        thread=thread)


def cb_multi_toggle(tap):
    """The button `m:`."""
    data, chat_id, thread, cid, toast = tap.data, tap.chat_id, tap.thread, tap.cid, tap.toast
    key = _text.bkey(chat_id, thread)
    st = _ask.ask_state(key) or {}
    options = st.get("options") or []
    if not options:
        toast("Це питання вже не актуальне", True)
        return
    arg = data[2:]
    if arg != "done":
        try:
            n = int(arg)
            options[n]
        except Exception:
            toast("Немає такого варіанта", True)
            return
        chosen = set(st.get("chosen") or ())
        chosen.symmetric_difference_update({n})     # tap toggles
        st["chosen"] = chosen
        _ask._ASKED[key] = st
        _ask.ask_save(key, st)
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=st.get("msg"),
           reply_markup=_ask.kb_multi(options, chosen))
        toast(("Додав: " if n in chosen else "Прибрав: ") + options[n][:50])
        return
    chosen = sorted(st.get("chosen") or ())
    if not chosen:
        toast("Спершу познач хоч один варіант", True)
        return
    answer = _ask.ask_answer_text(options, chosen)
    _ask.answer_ask(key, chat_id, cid, answer, "🧑 ти: " + answer)
    toast("Відправив %d варіанти" % len(chosen))


def cb_reply_option(tap):
    """The button `r:`."""
    data, chat_id, thread, cid, toast = tap.data, tap.chat_id, tap.thread, tap.cid, tap.toast
    arg = data[2:]
    st = _ask.ask_state(_text.bkey(chat_id, thread)) or {}
    if arg == "cancel":
        _ask.clear_ask(_text.bkey(chat_id, thread), chat_id, "Добре, напиши відповідь текстом.")
        toast("Чекаю на текст")
        return
    try:
        answer = (st.get("options") or [])[int(arg)]
    except Exception:
        toast("Цей варіант уже не актуальний", True)
        return
    _ask.answer_ask(_text.bkey(chat_id, thread), chat_id, cid, answer, "🧑 ти: " + answer)
    toast("Відправив: " + answer[:60])


def cb_confirmation(tap):
    """The button `c:`."""
    data, chat_id, thread, cid, toast = tap.data, tap.chat_id, tap.thread, tap.cid, tap.toast
    accept = data == "c:yes"
    _canvas.respond_confirmation(cid, accept)
    toast("Підтверджено" if accept else "Відмовлено")
    _canvas.clear_pending(_text.bkey(chat_id, thread), chat_id,
                  "✅ Дозволено." if accept else "🚫 Відмовлено.")


CALLBACKS_ANY = (
    (lambda data, prefix: prefix in CARD_BUTTONS, cb_card),
    (lambda data, prefix: data.startswith("drop:"), cb_drop),
    (lambda data, prefix: data.startswith("rvtask:"), cb_rvtask),
    (lambda data, prefix: data.startswith("rvmin:"), cb_rvmin),
    (lambda data, prefix: data.startswith("rvfix:") or data.startswith("rvskip:"), cb_rvfix_rvskip),
    (lambda data, prefix: data.startswith("revsub:"), cb_revsub),
    (lambda data, prefix: data.startswith("cfapply:") or data.startswith("cfreject:"), cb_cfapply_cfreject),
    (lambda data, prefix: data.startswith("mrg:") or data.startswith("nomrg:"), cb_mrg_nomrg),
    (lambda data, prefix: data.startswith("ok:") or data.startswith("no:"), cb_ok_no),
    (lambda data, prefix: data.startswith("heavy:"), cb_heavy),
    (lambda data, prefix: data.startswith("use:"), cb_use),
    (lambda data, prefix: data == "a:profiles", cb_a_profiles),
    (lambda data, prefix: data == "a:back", cb_a_back),
    (lambda data, prefix: data.startswith("ng:"), cb_project_group),
    (lambda data, prefix: data == "nn:", cb_project_new),
    (lambda data, prefix: data.startswith("np:"), cb_project_pick),
    (lambda data, prefix: data == "a:checknow", cb_a_checknow),
)

CALLBACKS_BOUND = (
    (lambda data, prefix: data in ("a:pause", "a:resume", "a:stop"), cb_a_pause_resume_stop),
    (lambda data, prefix: data == "a:retry", cb_a_retry),
    (lambda data, prefix: data == "a:diff", cb_a_diff),
    (lambda data, prefix: data == "a:cost", cb_a_cost),
    (lambda data, prefix: data.startswith("p:"), cb_profile_pick),
    (lambda data, prefix: data.startswith("m:"), cb_multi_toggle),
    (lambda data, prefix: data.startswith("r:"), cb_reply_option),
    (lambda data, prefix: data.startswith("c:"), cb_confirmation),
)


def handle_callback(cq):
    """Inline buttons. Same actions as the commands, minus the typing."""
    tap = Tap(cq)
    data, chat_id, thread, toast = tap.data, tap.chat_id, tap.thread, tap.toast

    # Acknowledged before anything slow happens: a callback query expires in about fifteen seconds, and
    # these actions can take a minute. Without this the button spins, the answer is refused as "query is too
    # old", and the tap looks ignored (measured 2026-09-07, three taps in a row).
    tap.ack()

    _records.binding(chat_id, thread)               # selects that topic's backend (or the default) as it reads the binding

    # We compare as strings: the id comes from Telegram as a number, and in the list it may be stored any way.
    # One type mismatch disabled every button while the text commands kept working — and that is exactly why it
    # hid for hours.
    if str(chat_id) not in {str(c) for c in _notify.allowed_chats()}:
        toast("Немає доступу", True)
        return

    # The chat may press; this decides whether *this member of it* may press this particular button.
    # Read-only buttons never reach the allowlist, so an empty TG_ALLOWED_USERS changes nothing here.
    if not _access.actor_may(cq, not _access.callback_is_open(data)):
        toast(_access.DENIED_TEXT, True)
        return

    b = _records.binding(chat_id, thread)
    # the-panel-is-where-a-card-lives: a card's button runs card_act - the code the panel's button runs.
    # The per-button branches further down are no longer reached for these prefixes.
    prefix = data.split(":", 1)[0]
    tap.b, tap.prefix = b, prefix

    for matches, handler in CALLBACKS_ANY:
        if matches(data, prefix):
            handler(tap)
            return

    if not b:
        toast("Цей чат ні до чого не привʼязаний", True)
        return
    cid = b["conversation_id"]
    tap.cid = cid

    try:
        for matches, handler in CALLBACKS_BOUND:
            if matches(data, prefix):
                handler(tap)
                return
    except Exception as e:
        toast(str(e)[:150], True)
        return
    toast("")


__all__ = ['CALLBACKS_ANY', 'CALLBACKS_BOUND', 'CARD_BUTTONS', 'CARD_TOASTS', 'Tap', 'cb_a_back', 'cb_a_checknow', 'cb_a_cost', 'cb_a_diff', 'cb_a_pause_resume_stop', 'cb_a_profiles', 'cb_a_retry', 'cb_card', 'cb_cfapply_cfreject', 'cb_confirmation', 'cb_drop', 'cb_heavy', 'cb_mrg_nomrg', 'cb_multi_toggle', 'cb_ok_no', 'cb_profile_pick', 'cb_project_group', 'cb_project_new', 'cb_project_pick', 'cb_reply_option', 'cb_revsub', 'cb_rvfix_rvskip', 'cb_rvmin', 'cb_rvtask', 'cb_use', 'handle_callback', 'inbound_thread']
