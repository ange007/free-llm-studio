"""`rigcore.telegram.topics` - the chat topics of a forum chat and what a chat or topic is bound to.

A topic is made (`create_topic`, `ensure_topic`), probed (`topic_alive`), recreated when it dies (`revive_topic`) and swept
(`prune_dead_topics`); a binding ties a chat or topic to a conversation (`bind`, `unbind`, `prune_duplicate_bindings`). The
binding table is read and written through `rigcore.records` (`binding_rows`, `put_binding`, `discard_binding`), never as
`STATE["bindings"]`. The bot's command menu (`COMMANDS`, `set_commands`) is here because asking for the right to manage topics
refreshes it.

Layer 12, the Telegram package: nothing below it imports it - the lower modules reach `bind`, `ensure_topic`, `create_topic` and
`can_manage_topics` through `rigcore.notify.transport()`.
"""
import re
import time
from datetime import datetime, timedelta

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.backend as _backend
import rigcore.common.config as _config
import rigcore.common.state as _state
import rigcore.common.text as _text
from rigcore import notify as _notify
from rigcore import records as _records
import rigcore.telegram.transport as _transport


def topic_name(text, limit=110):
    """Telegram allows 128 characters; keep it short and single-line."""
    name = re.sub(r"\s+", " ", (text or "").strip())
    return (name[:limit] or "розмова")


_FORUM = {}                                    # chat -> (is it a forum, when we learned it)


def is_forum(chat_id):
    """Does this chat have topics? Asked of every thread-less send (`_no_general`), so an answer holds for an hour;
    a failed question is not remembered."""
    key, now = str(chat_id), time.time()
    hit = _FORUM.get(key)
    if hit and now - hit[1] < 3600:
        return hit[0]
    d = _transport.tg("getChat", chat_id=chat_id).get("result") or {}
    if not d:
        return False
    _FORUM[key] = (bool(d.get("is_forum")), now)
    return _FORUM[key][0]


def can_manage_topics(chat_id):
    """Creating topics needs admin rights; say so plainly instead of failing later."""
    set_commands()      # so the chat shows what the bot can do
    me = _transport.tg("getMe").get("result") or {}
    if not me.get("id"):
        return False
    m = _transport.tg("getChatMember", chat_id=chat_id, user_id=me["id"]).get("result") or {}
    if m.get("status") != "administrator":
        return False
    return bool(m.get("can_manage_topics"))


def topic_label(chat_id, thread):
    """The name we last gave this topic, or None if we never named it."""
    key = _text.bkey(chat_id, thread)
    b = (_records._bindings_of(key) or {}).get(key) or {}
    return b.get("topic_name")


def set_topic_label(chat_id, thread, name):
    """Remember a topic's name: it is what makes an invisible liveness probe possible."""
    if not thread or not name:
        return
    with _state.LOCK:
        key = _text.bkey(chat_id, thread)
        entry = (_records._bindings_of(key) or {}).get(key) or {}
        entry["topic_name"] = topic_name(name)
        _records.put_binding(key, entry)
        _state.save_state(_state.STATE)


def create_topic(chat_id, name):
    r = _transport.tg("createForumTopic", chat_id=chat_id, name=topic_name(name))
    thread = ((r.get("result") or {}).get("message_thread_id")) if r.get("ok") else None
    if thread:
        set_topic_label(chat_id, thread, name)
    return thread


def rename_topic(chat_id, thread, name):
    if not thread:
        return False
    d = _transport.tg("editForumTopic", chat_id=chat_id, thread=thread, name=topic_name(name))
    ok = bool(d.get("ok"))
    if ok:
        set_topic_label(chat_id, thread, name)
    elif _notify.DEAD_TOPIC.search(str(d.get("description") or "")):
        # rig-bridge-2026-10-03: a topic that is gone is dropped once (binding, registry, cards), not retried.
        _notify.TOPIC_ALIVE_CACHE.pop((str(chat_id), int(thread)), None)
        with _state.LOCK:
            _state.forget_key(_state.STATE, "bindings", _text.bkey(chat_id, thread))
            _state.save_state(_state.STATE)
        _records.topic_forget(chat_id, thread)
        _common.log("topic", thread, "зник — привʼязку прибрано")
    return ok


def task_topic_or_new(chat_id, cid, name, avoid=None):
    """The thread this conversation's task already speaks in, else a new topic (None outside a forum). Every
    path that would make a topic for an existing conversation asks this first: one topic per task."""
    try:
        spot = _notify.topic_target(cid)
    except Exception:                                            # noqa: BLE001
        spot = None
    if spot and avoid and str(spot[1]) == str(avoid):
        _records.topic_forget(chat_id, avoid)                              # the dead one, found again through the dead binding
        spot = None
    if spot and str(spot[0]) == str(chat_id) and spot[1]:
        return spot[1]
    return ensure_topic(chat_id, None, name, complain=False)


def ensure_topic(chat_id, thread, name, complain=True):
    """Return the thread to work in: the current one, or a freshly created topic.

    Falls back to General with an explanation rather than failing, because a missing
    admin right should not block the actual work. The rig topic is not a place to work in: asked there, it
    makes a topic like General does."""
    if thread and not _notify.is_rig_place(chat_id, thread):
        return thread
    if not is_forum(chat_id):
        return None
    if not can_manage_topics(chat_id):
        if complain:
            _notify.say(chat_id, "Щоб я створював топіки сам, зроби мене адміністратором групи"
                         " з правом Manage Topics. Поки веду розмову тут.")
        return None
    return create_topic(chat_id, name)


# rig-bridge-2026-09-27-topic-alive-quiet-and-cached: a positive answer holds for this long before
# the next call re-probes. Bounded, not permanent: prune_dead_topics() still finds a topic that died
# inside the window, through say_plain()'s own DEAD_TOPIC detection invalidating the entry below - a
# real send always tells the truth, whatever this cache believes.
TOPIC_ALIVE_TTL = 600


def topic_alive(chat_id, thread, name=None):
    """Is this topic still there? Nothing about it changes either way.

    Telegram has no read-only topic API, and it validates a thread id only when the call actually
    changes something — an empty editForumTopic or a sendChatAction answers ok=True for a thread that
    was deleted. So the probe renames the topic to the name it already has: TOPIC_NOT_MODIFIED means
    it exists, TOPIC_ID_INVALID means it is gone, and nothing moves in the chat.

    A topic bound before names were recorded has none, and guessing one would rename it. Those are
    probed with a silent message, deleted straight away.

    A positive answer is cached for TOPIC_ALIVE_TTL: prune_dead_topics() asks about every binding on
    every poll, and re-probing a topic that answered "alive" a few seconds ago only spends an API call
    to log the same TOPIC_NOT_MODIFIED again.
    """
    if not thread:
        return True
    key = (str(chat_id), int(thread))
    now = time.time()
    seen = _notify.TOPIC_ALIVE_CACHE.get(key)
    if seen and now - seen < TOPIC_ALIVE_TTL:
        return True
    known = name or topic_label(chat_id, thread)
    if known:
        d = _transport.tg("editForumTopic", chat_id=chat_id, thread=thread,
               name=topic_name(known), quiet=("NOT_MODIFIED",))
        desc = str(d.get("description") or "")
        if d.get("ok") or "NOT_MODIFIED" in desc.upper():
            _notify.TOPIC_ALIVE_CACHE[key] = now
            return True
        _notify.TOPIC_ALIVE_CACHE.pop(key, None)
        return not _notify.DEAD_TOPIC.search(desc)
    d = _transport.tg("sendMessage", chat_id=chat_id, thread=thread, text="⌛",
           disable_notification=True)
    if d.get("ok"):
        _transport.tg("deleteMessage", chat_id=chat_id,
           message_id=(d.get("result") or {}).get("message_id"))
        _notify.TOPIC_ALIVE_CACHE[key] = now
        return True
    _notify.TOPIC_ALIVE_CACHE.pop(key, None)
    return not _notify.DEAD_TOPIC.search(str(d.get("description") or ""))


def revive_topic(chat_id, thread):
    """Recreate a topic that just died and rebind its conversation to the new one.

    say_plain() calls this the moment a send discovers DEAD_TOPIC, so the room regains a
    visible topic before some unrelated event happens to touch it instead (rig-bridge-64) -
    mirrors /reload's own recreate-and-rebind (find_conversation() for the title, ensure_topic()
    to create, bind() to reattach) rather than only cleaning up the way this code used to.

    Returns the new thread id, or None if there is nothing to revive (no conversation on this
    binding) or nothing could be created (not a forum, no Manage Topics right).
    """
    key = _text.bkey(chat_id, thread)
    entry = dict((_records._bindings_of(key) or {}).get(key) or {})
    cid = entry.get("conversation_id")
    if not cid:
        return None
    try:
        conv = _canvas.find_conversation(cid[:8]) or {}
    except Exception as e:                                        # noqa: BLE001
        _common.log("topic", thread, "заміну не назвав:", str(e)[:100])
        conv = {}
    name = entry.get("topic_name") or _text.clean_title(conv) or cid[:8]
    # The dead topic was just dropped from the registry (the oldest alias, if there is one, took over): the
    # task goes back to that, and only a task with no other topic gets a new one.
    new_thread = task_topic_or_new(chat_id, cid, name, avoid=thread)
    if not new_thread:
        return None
    # forget_key(), not unbind()'s bare pop: this is rig-bridge-40's own tombstone, and for the
    # same reason - a bare pop leaves a binding with a conversation_id still sitting in the file
    # from this key's last save, and save_state()'s own "fuller wins" merge (a few lines below,
    # inside bind()) reads that file and hands the popped entry straight back into STATE before
    # this function returns. Measured live: without the tombstone the old topic's binding came
    # back and bind()'s own duplicate-topic guard then kept it over the new one, silently
    # discarding the revive.
    with _state.LOCK:
        _state.forget_key(_state.STATE, "bindings", key)
        _state.save_state(_state.STATE)
    bind(chat_id, cid, thread=new_thread, named=bool(entry.get("named")))
    with _state.LOCK:
        key2 = _text.bkey(chat_id, new_thread)
        e2 = (_records._bindings_of(key2) or {}).get(key2) or {}
        for field in BINDING_PREFS:
            if field not in e2 and entry.get(field) not in (None, [], ""):
                e2[field] = entry[field]
        _records.put_binding(key2, e2)
        _state.save_state(_state.STATE)
    return new_thread


def topic_for_conversation(chat_id, cid):
    """A topic in this chat that already belongs to this conversation, current or former."""
    for key, b in _records.binding_rows():
        chat, thread = _text.split_bkey(key)
        if chat != str(chat_id) or not thread:
            continue
        if cid in (b.get("conversation_id"), b.get("prev_conversation_id")):
            return thread
    return None


def idle_topics(chat_id):
    """Topics bound to nothing: leftovers the user may want to close."""
    out = []
    for key, b in _records.binding_rows():
        chat, thread = _text.split_bkey(key)
        if chat == str(chat_id) and thread and not b.get("conversation_id"):
            out.append(thread)
    return out


def prune_dead_topics(chat_id):
    """Drop bindings whose topic no longer exists. Returns how many went."""
    if not can_manage_topics(chat_id):
        return 0      # cannot probe without the right; leave state alone
    gone = 0
    for key, b in _records.binding_rows():
        chat, thread = _text.split_bkey(key)
        if chat != str(chat_id) or not thread:
            continue
        if not topic_alive(chat_id, thread):
            with _state.LOCK:
                # rig-bridge-40: forget_key, not pop - it leaves the tombstone `_merge_state`
                # recognises. A bare pop made a binding with no conversation, which the merge's own
                # "fuller wins" rule then restored from the copy still on disk, on the very save
                # meant to persist the removal. Measured: the same three topics were swept away on
                # seven consecutive starts and were in the state file after every one of them.
                _state.forget_key(_state.STATE, "bindings", key)
                _state.save_state(_state.STATE)
            _records.topic_forget(chat_id, thread)
            _common.log("topic", thread, "зник — привʼязку прибрано")
            gone += 1
    return gone


def bound_conversations(chat_id, backend=None):
    """Conversation ids already bound in this chat, for one backend.

    A conversation belongs to the backend that created it, so dedupe has to be per backend: without that,
    /sync compared Canvas ids against legacy ones and pulled the other server's conversations into new
    topics. `backend=None` keeps the old behaviour for callers that genuinely want every binding.
    """
    out = {}
    for key, b in _records.binding_rows():
        chat, thread = _text.split_bkey(key)
        if chat != str(chat_id):
            continue
        if backend and (b.get("backend") or _config.DEFAULT_BACKEND) != backend:
            continue
        out[b.get("conversation_id")] = thread
    return out


COMMANDS = [
    ("new", "почати розмову (у форумі — у власному топіку)"),
    ("active", "привʼязати наявну розмову; без id — список"),
    ("list", "розмови, які є в інтерфейсі"),
    ("sync", "підтягнути наявні розмови, кожну у свій топік"),
    ("reload", "перестворити топік і залити історію повністю"),
    ("history", "показати останні повідомлення"),
    ("profile", "модель/профіль розмови; без імені — список"),
    ("confirm", "підтвердження дій: never | risky | always"),
    ("yes", "підтвердити дію, на яку агент чекає"),
    ("no", "відмовити в дії"),
    ("shot", "скриншот сторінки: /shot http://адреса"),
    ("subs", "розмови субагентів"),
    ("stop", "зупинити агента"),
    ("pause", "пауза"),
    ("resume", "продовжити"),
    ("diff", "змінені файли; /diff <шлях> — сам diff"),
    ("branch", "гілка задачі: без імені — показати, <назва> — приєднатись, master — відпустити"),
    ("branches", "усі гілки задач і хто їх тримає"),
    ("cost", "витрати і токени цієї розмови"),
    ("tools", "набір інструментів топіка: full/backend/frontend/lite"),
    ("backend", "який бекенд у цьому топіку: app або canvas"),
    ("project", "проекти цієї розмови: /project <назви через пробіл>"),
    ("tier", "рівень моделі для цього топіка"),
    ("plan", "показати PLAN.md або інший файл робочої теки"),
    ("todo", "список задач агента"),
    ("status", "модель, профіль, тека, токени, стан пісочниці"),
    ("models", "рівні моделей: платні зі стелею і безкоштовні"),
    ("check", "позапланова перевірка ланій і провайдерів"),
    ("who", "до чого привʼязаний цей чат"),
    ("orphans", "розмови, яких немає в інтерфейсі"),
    ("close", "закрити топік"),
    ("delete", "видалити топік"),
    ("unbind", "відвʼязати чат від розмови"),
    ("open", "відкрити парування ще для одного чату"),
    ("id", "показати chat_id і топік"),
    ("help", "довідка"),
]


def set_commands():
    """Without this Telegram shows no command menu and the bot looks featureless."""
    _transport.tg("setMyCommands", commands=[{"command": c, "description": d} for c, d in COMMANDS])


# set per topic and meant to outlive any single conversation
BINDING_PREFS = ("tools", "projects", "tier", "topic_name", "user_prose")


def bind_recap(chat_id, thread, cid):
    """Show a newly bound topic what this conversation was asked to do.

    A binding starts the stream from now, so a conversation created earlier arrives mid-sentence: its answers appear
    without the task they answer. The first user message is that task, and it is worth one message to show it.
    """
    try:
        events = _canvas.fetch_events(cid, limit=20) or []
    except Exception as e:                                   # noqa: BLE001
        _common.log("recap:", str(e)[:120])
        return
    first = ""
    for event in events:
        if str(event.get("source") or "") == "user":
            first = (_canvas.message_text(event) or "").strip()
            if first:
                break
    if not first:
        return
    # We do not truncate: `say_plain` splits a long text on line boundaries, so the task arrives whole.
    # Truncating here cost exactly what it sounds like — half a task in the chat.
    _notify.say2(chat_id, thread, "Задача цієї розмови:\n\n%s" % first)


def prune_duplicate_bindings():
    """One conversation, one topic. Extra bindings send every message two or three times.

    They came from a button that was not one-shot: each press opened another topic for the same conversation. The newest
    topic wins because it is the one the user was looking at when they pressed it last.
    """
    with _state.LOCK:
        rows = dict(_records.binding_rows())
        seen, drop = {}, []
        for key in sorted(rows, key=lambda k: int(str(k).split(":")[-1] or 0)):
            cid = (rows.get(key) or {}).get("conversation_id")
            if not cid:
                continue
            if cid in seen:
                drop.append(seen[cid])            # старіший топік поступається новішому
            seen[cid] = key
        for key in drop:
            # rig-bridge-40: the same tombstone as the topic sweep above, for the same reason - the
            # older topic loses here on purpose, and without a mark the next merge reads that as our
            # thinner record and hands the duplicate back. Safe to bury: the conversation keeps its
            # newer binding, so nothing is left with no topic (which is why `bind()`'s own duplicate
            # removal, where two writers race to create one, still deliberately does not do this).
            _state.forget_key(_state.STATE, "bindings", key)
        if drop:
            _state.save_state(_state.STATE)
    for key in drop:
        _common.log("привʼязку прибрано як дубль:", key)
    return drop


def bind(chat_id, cid, last_ts=None, thread=None, named=False):
    # We do not bind a reviewer to a topic: it speaks in its task's topic, and a topic of its own would only split
    # one history into two. I used to remove such bindings from my own process — and the bridge overwrote them with
    # its copy of the state, because there is one writer of state.json: it.
    try:
        if (_records.recall_goal(str(cid)) or {}).get("review_of"):
            _common.log("привʼязка:", "%s - це рев'ювер, топіка не даю" % str(cid)[:8])
            return
    except Exception:                                            # noqa: BLE001
        pass
    with _state.LOCK:
        key = _text.bkey(chat_id, thread)
    # One conversation, one topic. Twice in a night a conversation ended up in two: the topic was created by the
    # bridge and by the hand-over both, and `conv_target` takes the first in the list — so the question with the
    # buttons flew into one room while the person was looking at another. We remove other bindings to this same conversation.
    # We remove them plainly, without a tombstone: a tombstone is for a deliberate removal by a person, and here
    # two processes are agreeing about the same thing. With tombstones they destroyed each other's bindings, and
    # the conversation was left with no topic at all — worse than the duplicate this was meant to fix.
    for other in [k for k, v in _records.binding_rows()
                  if k != key and str((v or {}).get("conversation_id") or "") == str(cid)]:
        mine = (_records._bindings_of(key) or {}).get(key) or {}
        theirs = (_records._bindings_of(other) or {}).get(other) or {}
        # A named topic beats an auto-named one; otherwise the one created earlier wins — the person is already reading it.
        keep_theirs = bool(theirs.get("named")) and not bool(mine.get("named"))
        if keep_theirs:
            _common.log("тема:", "%s лишаю в %s (названа), нову не займаю" % (str(cid)[:8], other))
            return
        _records.discard_binding(other)
        _common.log("тема:", "%s була ще й у %s - прибрав другу привʼязку" % (str(cid)[:8], other))
        try:
            chat_part, _, thread_part = str(other).partition(":")
            if thread_part:
                _transport.tg("closeForumTopic", chat_id=int(chat_part),
                   thread=thread_part)
        except Exception:                                          # noqa: BLE001
            pass
    prev = (_records._bindings_of(key) or {}).get(key) or {}
    entry = {
        "conversation_id": cid,
        "last_ts": last_ts or (datetime.utcnow() - timedelta(seconds=1)).isoformat(),
        "named": named,
        # remember which backend this conversation lives on
        "backend": _backend.cur_backend(),
    }
    # the topic keeps what the user chose for it, not just for the previous conversation
    for field in BINDING_PREFS:
        if prev.get(field) not in (None, [], ""):
            entry[field] = prev[field]
    _records.put_binding(key, entry)
    _state.save_state(_state.STATE)
    # One topic per task: a topic chosen here for a conversation is the task's topic if it has none yet,
    # else an alias of it (the caller that wants the task's own topic asks `topic_target` first).
    if thread:
        try:
            _notify.topic_note(cid, chat_id, thread)
        except Exception as exc:                                  # noqa: BLE001
            _common.log("тема:", "не записав тему задачі: %s" % str(exc)[:100])


def unbind(chat_id, thread=None):
    # forget_key(), not a bare pop: rig-bridge-40 and rig-bridge-64 hit the identical failure
    # shape here first (prune_dead_topics(), revive_topic()) - a bare pop leaves a binding with a
    # conversation_id still sitting in the file from this key's last save, and save_state()'s own
    # "fuller wins" merge in _merge_state() then hands the popped entry straight back into STATE
    # on the very next save (e.g. the bind() a caller like /reload makes right after), silently
    # undoing the unbind. forget_key() pops the same way and additionally tombstones the key so
    # _apply_tombstones() strips it back out regardless of what disk still says.
    with _state.LOCK:
        _state.forget_key(_state.STATE, "bindings", _text.bkey(chat_id, thread))
        _state.save_state(_state.STATE)


__all__ = ['BINDING_PREFS', 'COMMANDS', 'TOPIC_ALIVE_TTL', '_FORUM', 'bind', 'bind_recap', 'bound_conversations', 'can_manage_topics', 'create_topic', 'ensure_topic', 'idle_topics', 'is_forum', 'prune_dead_topics', 'prune_duplicate_bindings', 'rename_topic', 'revive_topic', 'set_commands', 'set_topic_label', 'task_topic_or_new', 'topic_alive', 'topic_for_conversation', 'topic_label', 'topic_name', 'unbind']
