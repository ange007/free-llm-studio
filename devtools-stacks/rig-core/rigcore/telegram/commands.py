"""`rigcore.telegram.commands` - what a typed message does.

`handle` reads the first word of a message and looks it up in `COMMAND_HANDLERS`: one function per command, `cmd_<word>(chat_id,
text, thread, cmd, rest)`. The pairing, rig-check, help and listing commands are here; the rest live beside them by what they do
(`commands_room`: start, steer or end a room; `commands_settings`: what a topic costs and may touch; `commands_view`: show something).
A word that is not a known command and does not start with `/` is a message for the agent (`relay_message`); an unknown `/word` is
answered with the help text.

Layer 12, the Telegram package.
"""
import re
import subprocess
import threading
import time
from datetime import datetime

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.filestore as _fs
import rigcore.common.i18n as _i18n
import rigcore.common.newproject as _newproject
import rigcore.common.state as _state
import rigcore.common.text as _text
from rigcore import dispatch as _dispatch
from rigcore import git as _git
from rigcore import lanes as _lanes
from rigcore import notify as _notify
from rigcore import records as _records
import rigcore.supervise.nudges as _nudges
import rigcore.telegram.access as _access
import rigcore.telegram.ask as _ask
import rigcore.telegram.commands_room as _commands_room
import rigcore.telegram.commands_settings as _commands_settings
import rigcore.telegram.commands_view as _commands_view
import rigcore.telegram.topics as _topics
import rigcore.telegram.transport as _transport


HELP = """Місток Telegram ↔ OpenHands.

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


# kept as the name the rest of the file already uses; the list itself is now discovered
def _known_projects_hint(limit=14):
    """A short, readable subset for a chat message — the full list can be dozens of packages."""
    names = _git.known_projects()
    apps = [n for n in names if "/" not in n]
    rest = [n for n in names if "/" in n]
    shown = apps + rest[:max(0, limit - len(apps))]
    return ", ".join(shown) + ("" if len(shown) == len(names) else ", … (%d усього)" % len(names))


def project_prefix(key):
    """A line naming the projects in play, prepended to outgoing messages.

    Cheaper and more reliable than hoping the agent remembers: the working directory is a scratch
    dir, so without this it has no idea which of the mounted trees you mean.
    """
    projects = _records.binding_projects(key)
    if not projects:
        return ""
    paths = " ".join(_config.canvas_project_path(p) for p in projects)
    return _i18n.tr("context_prefix", paths, _common.NL, _common.NL)


def last_user_text(cid):
    """The last thing the user said, for a retry."""
    for e in reversed(_canvas.fetch_events(cid, kinds=["MessageEvent"], limit=40)):
        if e.get("source") == "user":
            text = _canvas.message_text(e)
            if text:
                return text
    return ""


def rig_check_now(chat_id, thread=None):
    """Ask the gateway to run llm-verify + provider-state now. The report comes back on its own.

    Returns "" when the request was accepted, or a short reason it was not. The *answer* never comes
    through this call: `rig-run` hands it to `rig-notify --to`, which posts it straight into the chat and
    topic that asked. So a restart here loses nothing.
    """
    if not _config.RIG_CHECK_SSH:
        return "RIG_CHECK_SSH не налаштований — нема куди слати перевірку"
    dest = str(chat_id) + ((":" + str(thread)) if thread else "")
    # The remote end is a forced command, so this string is an argument list to it and never a shell line.
    remote = "check-now --to " + dest
    argv = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new",
            "-o", "ConnectTimeout=20", "-i", _config.RIG_CHECK_KEY, _config.RIG_CHECK_SSH, remote]
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=_config.RIG_CHECK_TIMEOUT)
    except subprocess.TimeoutExpired:
        return "перевірка не відповіла вчасно"
    except Exception as e:                                       # noqa: BLE001
        return str(e)[:140]
    if done.returncode != 0:
        # `rig-run` answers DENIED on stderr for anything off its whitelist; that is worth seeing.
        return ((done.stderr or done.stdout or "").strip() or "ssh rc=%d" % done.returncode)[:140]
    return ""


def start_rig_check(chat_id, thread=None):
    """Fire the check without waiting: a callback query expires in ~15 s, the check takes ~170 s."""
    def work():
        why = rig_check_now(chat_id, thread)
        if why:
            _notify.say2(chat_id, thread, "Не змогла запустити перевірку: " + why)
    threading.Thread(target=work, daemon=True).start()


def cmd_pair(chat_id, text, thread, cmd, rest):
    """The command `/pair`."""
    with _state.LOCK:
        # pairing_open() covers both cases: nobody paired yet, or /open window
        if not _access.pairing_open() and str(chat_id) not in _notify.allowed_chats():
            _notify.say2(chat_id, thread, "Парування закрите. Надішли /open у вже привʼязаному чаті — воно відкриється на 10 хвилин.")
            return
        if str(chat_id) in (_state.STATE.get("paired") or []):
            _notify.say2(chat_id, thread, "Цей чат уже спарований.")
            return
        _state.STATE.setdefault("paired", []).append(str(chat_id))
        _state.save_state(_state.STATE)
    _common.log("paired chat", chat_id)
    _notify.say2(chat_id, thread, "Спаровано. Цей чат тепер має доступ до агента.\n\n" + HELP)


def cmd_check(chat_id, text, thread, cmd, rest):
    """The command `/check`."""
    # The typed door onto the same function. Two implementations of one action would sooner or later
    # diverge, so there is only ever one.
    _notify.say2(chat_id, thread, "Запускаю позапланову перевірку — звіт прийде сюди за кілька хвилин.")
    start_rig_check(chat_id, thread)


def cmd_dbreset(chat_id, text, thread, cmd, rest):
    """The command `/dbreset`."""
    minutes = 20
    if rest.strip():
        try:
            minutes = max(1, min(120, int(re.sub(r"[^0-9]", "", rest) or 20)))
        except ValueError:
            minutes = 20
    until = time.time() + minutes * 60
    try:
        _fs.write_json(_config.DB_RESET_TOKEN, {"until": until, "minutes": minutes, "chat": str(chat_id),
                                                "opened": datetime.utcnow().isoformat() + "Z"}, ensure_ascii=False)
        _notify.say2(chat_id, thread,
             "Скидання бази розробки дозволено на %d хв. Це стосується `migrate:fresh`, `db:wipe` і подібних — "
             "далі агент їх виконає без відмови. Дозвіл згасне сам; `/dbreset 0` закриє одразу." % minutes)
    except OSError as e:
        _notify.say2(chat_id, thread, "Не змогла записати дозвіл: %s" % str(e)[:150])


def cmd_open(chat_id, text, thread, cmd, rest):
    """The command `/open`."""
    if str(chat_id) not in {str(c) for c in _notify.allowed_chats()}:
        _notify.say2(chat_id, thread, "Немає доступу.")
        return
    with _state.LOCK:
        _state.STATE["pairing_until"] = time.time() + 600
        _state.save_state(_state.STATE)
    _notify.say2(chat_id, thread, "Парування відкрите на 10 хвилин — надішли /pair з іншого чату.")


def cmd_unpair(chat_id, text, thread, cmd, rest):
    """The command `/unpair`."""
    with _state.LOCK:
        _state.STATE["paired"] = [c for c in (_state.STATE.get("paired") or []) if c != str(chat_id)]
        _state.save_state(_state.STATE)
    _topics.unbind(chat_id, thread)
    _notify.say2(chat_id, thread, "Розпаровано. Парування знову відкрите для першого /pair.")


def cmd_id(chat_id, text, thread, cmd, rest):
    """The command `/id`."""
    _notify.say2(chat_id, thread, "chat_id: %s" % chat_id)


def cmd_start_help(chat_id, text, thread, cmd, rest):
    """The command `/start` / `/help`."""
    _notify.say2(chat_id, thread, HELP)


def cmd_list(chat_id, text, thread, cmd, rest):
    """The command `/list`."""
    rows = []
    for c in _canvas.all_conversations(12):
        rows.append("%s  %-10s %s" % ((c.get("id") or "")[:8],
                                      c.get("execution_status") or "?",
                                      _text.clean_title(c)[:40]))
    _notify.say2(chat_id, thread, "Останні розмови:\n" + ("\n".join(rows) or "(немає)"))


COMMAND_HANDLERS = {
    "/pair": cmd_pair,
    "/check": cmd_check,
    "/dbreset": cmd_dbreset,
    "/open": cmd_open,
    "/unpair": cmd_unpair,
    "/id": cmd_id,
    "/start": cmd_start_help,
    "/help": cmd_start_help,
    "/list": cmd_list,
    "/new": _commands_room.cmd_new,
    "/reload": _commands_room.cmd_reload_full,
    "/full": _commands_room.cmd_reload_full,
    "/shot": _commands_view.cmd_shot,
    "/subs": _commands_view.cmd_subs,
    "/stop": _commands_room.cmd_stop_pause_resume,
    "/pause": _commands_room.cmd_stop_pause_resume,
    "/resume": _commands_room.cmd_stop_pause_resume,
    "/cost": _commands_view.cmd_cost,
    "/diff": _commands_view.cmd_diff,
    "/tools": _commands_settings.cmd_tools,
    "/backend": _commands_settings.cmd_backend,
    "/lang": _commands_settings.cmd_lang,
    "/project": _commands_settings.cmd_project,
    "/next": _commands_room.cmd_next,
    "/branch": _commands_room.cmd_branch_branches,
    "/branches": _commands_room.cmd_branch_branches,
    "/clear": _commands_room.cmd_clear,
    "/task": _commands_room.cmd_task,
    "/tier": _commands_settings.cmd_tier,
    "/status": _commands_view.cmd_status,
    "/models": _commands_settings.cmd_models,
    "/profile": _commands_settings.cmd_profile,
    "/confirm": _commands_settings.cmd_confirm,
    "/yes": _commands_settings.cmd_yes_no,
    "/no": _commands_settings.cmd_yes_no,
    "/orphans": _commands_room.cmd_orphans,
    "/plan": _commands_view.cmd_plan_todo,
    "/todo": _commands_view.cmd_plan_todo,
    "/sync": _commands_room.cmd_sync,
    "/use": _commands_room.cmd_use_active,
    "/active": _commands_room.cmd_use_active,
    "/merge": _commands_room.cmd_merge_park_fix,
    "/park": _commands_room.cmd_merge_park_fix,
    "/fix": _commands_room.cmd_merge_park_fix,
    "/history": _commands_view.cmd_history,
    "/who": _commands_view.cmd_who,
    "/close": _commands_room.cmd_close_delete,
    "/delete": _commands_room.cmd_close_delete,
    "/unbind": _commands_room.cmd_unbind,
}


def relay_message(chat_id, text, thread, cmd):
    """A message that is not a command: it goes to the agent bound here (or starts what the picker is waiting for)."""
    key = _text.bkey(chat_id, thread)
    if _ask.awaiting(key) == "new_project":
        if cmd == "/cancel":
            _ask.set_awaiting(key, None)
            _notify.say2(chat_id, thread, "Скасовано.")
            return
        name = text.strip().lower()
        if not _newproject.valid_name(name):
            _notify.say2(chat_id, thread,
                 "Назва має бути одним словом з маленьких літер, цифр і дефісів — наприклад "
                 "`shop-api`. Спробуй ще раз або /cancel.")
            return
        if name in _git.known_projects():
            _ask.set_awaiting(key, None)
            with _state.LOCK:
                _records.binding_for_update(key)
            _records.set_binding_projects(key, [name])
            _notify.say2(chat_id, thread, "Такий проект уже є — беру його." )
            handle(chat_id, "/new", thread)
            return
        _ask.set_awaiting(key, None)
        target = _topics.ensure_topic(chat_id, thread, "🆕 " + name)
        # the directory does not exist yet, so the conversation starts at the workspace root and the
        # agent creates it: the bridge has no access to /workspace, only the agent does
        _notify.say(chat_id, "Створюю проект «%s»…" % name, thread=target)
        try:
            c = _dispatch.start_conversation(
                _i18n.tr("create_new_project", name, _config.canvas_project_path(name)),
                title="Новий проект: " + name, topic_by_caller=True)
        except Exception as e:
            _notify.say(chat_id, "Не вдалось створити: %s" % str(e)[:300], thread=target)
            return
        if not c:
            _notify.say(chat_id, "Розмова створюється довше за очікуване. /list за хвилину.", thread=target)
            return
        thread = target
        _topics.bind(chat_id, c["id"], thread=thread)
        with _state.LOCK:
            _records.binding_for_update(_text.bkey(chat_id, thread))
        _records.set_binding_projects(_text.bkey(chat_id, thread), [name])
        _common.cache_drop("projects")
        _notify.say2(chat_id, thread, "Привʼязано до %s — проект «%s»." % (c["id"][:8], name))
        try:
            gone = _dispatch.mcp_tools_missing(c["id"])
            if gone:
                _notify.say2(chat_id, thread,
                     "⚠️ Розмова створена без інструментів: %s. Вони будуються один раз на старті "
                     "розмови — якщо сервер MCP був тоді недоступний, у цій розмові їх уже не буде. "
                     "Створи нову (/new), інакше агент казатиме «Unknown tool»." % ", ".join(gone))
        except Exception as exc:                      # noqa: BLE001 - a check must not break creation
            _common.log("mcp check: %s" % exc)
        return

    b = _records.binding(chat_id, thread)
    if not b:
        _notify.say2(chat_id, thread, "Цей чат ні до чого не привʼязаний. /new <задача> або /use <id>.")
        return
    cid = b["conversation_id"]
    try:
        _nudges.remember_instruction(_text.bkey(chat_id, thread), text)
    except Exception as e:                            # noqa: BLE001 - bookkeeping must not block a message
        _common.log("remember:", str(e)[:120])
    try:
        # the person's own words, kept as the sample of the language they write in (rig-i18n-28)
        _nudges.remember_user_prose(_text.bkey(chat_id, thread), text)
    except Exception as e:                            # noqa: BLE001 - bookkeeping must not block a message
        _common.log("мова:", str(e)[:120])
    try:
        if _nudges.looks_like_new_task(_text.bkey(chat_id, thread), text):
            _records._set_stage(_text.bkey(chat_id, thread), new_task_hinted=text.strip().lower()[:60])
            _notify.say2(chat_id, thread,
                 "Схоже на нове завдання, а не на продовження поточного. Якщо так — `/next <текст>`: "
                 "попрошу цю розмову передати справи й відкрию нову з чистою метою. "
                 "Інакше просто ігноруй це повідомлення.")
    except Exception as e:                            # noqa: BLE001 - a hint must not block a message
        _common.log("new-task hint:", str(e)[:120])
    # the first real instruction is what the topic should be called — the placeholder was only ever a
    # stand-in, and Canvas's own title came from "wait for instructions"
    if thread and str(_topics.topic_label(chat_id, thread) or "").startswith("🆕"):
        _topics.rename_topic(chat_id, thread, text)
    # a fresh instruction is a fresh task: let the plan/code/review ladder run for it too
    _records.clear_stage(_text.bkey(chat_id, thread))
    try:
        _records.remember_map_notes(_text.bkey(chat_id, thread), (_records.binding(chat_id, thread) or {}).get("projects") or [])
    except Exception as e:                            # noqa: BLE001 - bookkeeping must not block a message
        _common.log("map notes state:", str(e)[:120])
    try:
        _nudges.condense_for_new_task(_text.bkey(chat_id, thread), cid, chat_id, thread, text)
    except Exception as e:                            # noqa: BLE001 - compaction is a courtesy, not a gate
        _common.log("auto-condense:", str(e)[:120])
    # the tier follows the task, unless the topic is pinned with /tier
    moved = _lanes.auto_tier(_text.bkey(chat_id, thread), cid, text)
    if moved:
        _notify.say2(chat_id, thread, "Рівень: **%s** — під цю задачу. /tier <профіль> щоб закріпити інший."
             % str(moved).split("/")[-1])
    text = project_prefix(_text.bkey(chat_id, thread)) + text
    if not cid:
        # A topic nobody has started a conversation in — most often General, where people write first.
        _notify.say2(chat_id, thread,
             "Цей топік ще не привʼязаний до розмови, тому надсилати нема куди.%s"
             "`/new` — почати тут нову%s"
             "`/sync` — підхопити наявні розмови в окремі топіки%s"
             "`/use <id>` — привʼязати конкретну за її ідентифікатором" % (_common.NL, _common.NL, _common.NL))
        return
    try:
        try:
            _canvas.send_message(cid, text)
        except Exception as first:
            # a stopped sandbox answers 409 and the message is gone; wake it and try once more
            sandbox_id, sb_status = _canvas.sandbox_state(cid)
            if sb_status and sb_status != "RUNNING":
                _notify.say2(chat_id, thread, "Пісочниця спить — піднімаю і надсилаю ще раз…")
                if _canvas.resume_sandbox(sandbox_id):
                    for _ in range(20):
                        time.sleep(3)
                        if _canvas.sandbox_state(cid)[1] == "RUNNING":
                            break
                        _common.cache_drop("app:")
                    _canvas.send_message(cid, text)
                else:
                    raise first
            else:
                raise first
        _common.poll_now(_text.bkey(chat_id, thread))      # the reply is what you are waiting for
        _ask.clear_ask(_text.bkey(chat_id, thread), chat_id)
        _transport.tg("setMessageReaction", chat_id=chat_id, message_id=0)  # best effort, ignored
    except Exception as e:
        _notify.say2(chat_id, thread, "Не змогло надіслати: %s" % str(e)[:300])


def handle(chat_id, text, thread=None):
    text = (text or "").strip()
    if not text:
        return
    cmd = text.split()[0].lower().split("@")[0]
    rest = text[len(text.split()[0]):].strip()

    # act on *this* topic's backend: the process is long-lived and the previous update may have left
    # another one selected, which is how /new used to create conversations on the wrong server
    _records.binding(chat_id, thread)               # selects that topic's backend (or the default) as it reads the binding

    handler = COMMAND_HANDLERS.get(cmd)
    if handler is not None:
        handler(chat_id, text, thread, cmd, rest)
        return

    # The new-project prompt names /cancel as the way out: `relay_message` is where it is understood, so it must get there
    # (it is no command of its own, and every other unknown /word is refused just below).
    if cmd == "/cancel" and _ask.awaiting(_text.bkey(chat_id, thread)) == "new_project":
        relay_message(chat_id, text, thread, cmd)
        return

    if cmd.startswith("/"):
        _notify.say2(chat_id, thread, "Невідома команда.\n\n" + HELP)
        return

    relay_message(chat_id, text, thread, cmd)


__all__ = ['COMMAND_HANDLERS', 'HELP', '_known_projects_hint', 'cmd_check', 'cmd_dbreset', 'cmd_id', 'cmd_list', 'cmd_open', 'cmd_pair', 'cmd_start_help', 'cmd_unpair', 'handle', 'last_user_text', 'project_prefix', 'relay_message', 'rig_check_now', 'start_rig_check']
