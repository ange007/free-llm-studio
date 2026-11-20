"""`rigcore.telegram.poller` - the loop that reads what people send, and the sweep that runs on its slow tick.

`telegram_loop` long-polls `getUpdates` and hands each update to `commands.handle` or `callbacks.handle_callback` after the chat
and the person have been checked (a file or voice note is saved or transcribed first). `announce_orphans` is the slow tick the
events loop calls: it answers asks whose deadline passed, runs the host, stall and reviewer watches, and mentions a fresh
conversation that no topic is watching - once each.

Layer 12, the Telegram package.
"""
import json
import os
import threading
import time
import traceback
from datetime import datetime

import requests

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.state as _state
import rigcore.common.text as _text
from rigcore import notify as _notify
from rigcore import records as _records
import rigcore.supervise.stall as _stall
import rigcore.telegram.access as _access
import rigcore.telegram.ask as _ask
import rigcore.telegram.callbacks as _callbacks
import rigcore.telegram.commands as _commands
import rigcore.telegram.media as _media
import rigcore.telegram.topicgc as _topicgc
import rigcore.telegram.topicicons as _topicicons
import rigcore.telegram.transport as _transport


def telegram_loop():
    _notify._GATE["reply"] = threading.get_ident()          # rig-panel-2026-09-24: replies here are never gated
    while True:
        # the-panel-is-where-a-card-lives: switched off on a live rig - idle, do not spin on refusals.
        if _notify.telegram_off():
            time.sleep(10)
            continue
        try:
            offset = _state.STATE.get("tg_offset", 0)
            r = requests.get(_transport.TG + "/getUpdates",
                             params={"timeout": 25, "offset": offset + 1,
                                     "allowed_updates": json.dumps(["message", "callback_query"])},
                             timeout=40)
            d = r.json()
            for upd in (d.get("result") or []):
                with _state.LOCK:
                    _state.STATE["tg_offset"] = max(_state.STATE.get("tg_offset", 0), upd["update_id"])
                    _state.save_state(_state.STATE)
                if upd.get("callback_query"):
                    try:
                        _callbacks.handle_callback(upd["callback_query"])
                    except Exception:
                        _common.log("callback failed:", traceback.format_exc()[-500:])
                    continue
                msg = upd.get("message") or {}
                chat_id = str((msg.get("chat") or {}).get("id"))
                thread = _callbacks.inbound_thread(chat_id, msg.get("message_thread_id"))
                text = msg.get("text") or ""
                # A photo or document from the user no longer dies: the file lands in the inbox and the agent gets
                # the path in the text — after that it is an ordinary file it opens with its own tools.
                incoming = msg.get("document") or (msg.get("photo") or [{}])[-1]
                if incoming and incoming.get("file_id") and chat_id in _notify.allowed_chats():
                    try:
                        name, blob = _transport.tg_file(incoming.get("file_id"))
                        saved = _media.save_incoming(incoming.get("file_name") or name or "photo.jpg", blob)
                    except Exception as e:                   # noqa: BLE001
                        saved = None
                        _common.log("incoming file:", str(e)[:140])
                    if saved:
                        note = "Я надіслав файл, він лежить тут: %s" % saved
                        caption = (msg.get("caption") or "").strip()
                        text = (caption + "\n\n" + note) if caption else note
                        # A path inside the sandbox tells a person nothing — it is needed by the agent, and the
                        # agent gets it in the text. For the user the file's name is enough.
                        _notify.say(chat_id, "📎 файл прийнято: %s"
                            % (incoming.get("file_name") or os.path.basename(saved)), thread=thread)
                voice = msg.get("voice") or msg.get("audio") or msg.get("video_note")
                if voice and chat_id in _notify.allowed_chats():
                    try:
                        name, blob = _transport.tg_file(voice.get("file_id"))
                        if blob:
                            text = _media.transcribe(name, blob)
                            _notify.say(chat_id, "🎤 розпізнано:" + _common.NL + (text or "(тишина)"),
                                thread=thread)
                    except Exception as e:
                        _notify.say(chat_id, "Не розпізнав: %s" % str(e)[:200], thread=thread)
                        continue
                if not chat_id:
                    continue
                if chat_id not in _notify.allowed_chats():
                    # groups send "/pair@botname"; compare the bare command
                    first = (text.strip().split() or [""])[0].split("@")[0].lower()
                    if _access.pairing_open() and first == "/pair":
                        pass          # first /pair claims the bot
                    else:
                        _common.log("refused chat", chat_id)
                        if _access.pairing_open():
                            _notify.say(chat_id, "Надішли /pair, щоб привʼязати цей чат до агента.",
                                thread=thread)
                        else:
                            _notify.say(chat_id, "Цей чат не має доступу. chat_id: %s" % chat_id,
                                thread=thread)
                        continue
                if not _access.actor_may(msg, _access.command_is_privileged(text)):
                    _common.log("refused user", _access.actor_id(msg) or "?", "for", text.strip()[:40])
                    _notify.say(chat_id, _access.DENIED_TEXT, thread=thread)
                    continue
                try:
                    _commands.handle(chat_id, text, thread)
                except Exception:
                    _common.log("handler failed:", traceback.format_exc()[-600:])
                    _notify.say(chat_id, "Впало на обробці команди. Дивись логи містка.",
                        thread=thread)
        except Exception as e:
            _common.log("telegram loop:", str(e)[:200])
            time.sleep(3)


_ORPHAN_DUE = [0.0]


def bound_conversation_ids():
    """Every conversation some topic is already watching."""
    out = set()
    for _key, binding_row in _records.binding_rows():
        cid = (binding_row or {}).get("conversation_id")
        if cid:
            out.add(str(cid))
    return out


def announce_orphans():
    """Mention conversations that exist, are fresh, and belong to no topic — once each.

    Adoption is deliberately not automatic: the bridge has no way to know which topic a conversation belongs in, and a
    wrong guess buries someone's work in an unrelated thread. A line with the id costs one `/use` and never surprises.
    """
    now = time.time()
    if now < _ORPHAN_DUE[0]:
        return
    _ORPHAN_DUE[0] = now + _config.ORPHAN_EVERY
    # The topics of rooms the rig deleted (room-gc) or that were deleted earlier: FIRST on the tick (the passes below can take minutes), bounded per pass, its own gap (`topicgc.gc_tick`).
    try:
        _topicgc.gc_tick()
    except Exception as e:                                        # noqa: BLE001
        _common.log("topic-gc: pass failed: %s" % str(e)[:100])
    # The icon of each room's topic follows the room's state: only when it changes, bounded per pass (`topicicons.icon_tick`).
    try:
        _topicicons.icon_tick()
    except Exception as e:                                        # noqa: BLE001
        _common.log("topic-icons: pass failed: %s" % str(e)[:100])
    # The same tick: the sweep is rare, and a walk over the bindings is cheap.
    try:
        _ask.ask_deadlines()
    except Exception as e:                                        # noqa: BLE001
        _common.log("питання:", "перевірка термінів не вийшла: %s" % str(e)[:80])
    # And the host's memory: the question is cheap, and silence before a stall cost two outages.
    try:
        _stall.host_watch()
    except Exception as e:                                        # noqa: BLE001
        _common.log("памʼять:", "сторож не пройшов: %s" % str(e)[:80])
    # rig-canvas-2026-09-21: and the rooms themselves. It belongs on this tick rather than in the
    # per-binding loop for one reason: this sweep walks every room the canvas lists, and the room
    # this guard was written for was dispatched by the panel with no topic bound to it at all - the
    # per-binding loop would never have looked at it. Three minutes between passes is far finer than
    # the 45-minute threshold it measures against, so nothing is lost by sharing the rare tick.
    try:
        _stall.stall_watch()
    except Exception as e:                                        # noqa: BLE001
        _common.log("stall:", "прохід не вийшов: %s" % str(e)[:100])
    # rig-bridge-2026-09-22-a-reviewer-is-watched-by-nothing: the same tick, for the same reason -
    # a reviewer is never bound, so only a sweep over every conversation the canvas lists reaches it.
    try:
        _stall.reviewer_watch()
    except Exception as e:                                        # noqa: BLE001
        _common.log("рев'ю нагляд:", "прохід не вийшов: %s" % str(e)[:100])
    # The chats are taken where the rest of the bridge takes them: the env list plus those bound through /pair.
    # In this deployment the env one is empty, so a check against ALLOWED silently disabled the whole announcement.
    chats = _notify.allowed_chats() or set()
    if not chats:
        return
    known = bound_conversation_ids()
    told = set((_state.STATE.get("announced_conversations") or []))
    fresh = []
    for conversation in _canvas.all_conversations(12) or []:
        cid = str(conversation.get("id") or "")
        if not cid or cid in known or cid in told:
            continue
        # A reviewer needs no topic: it speaks in its task's topic.
        if (_records.recall_goal(str(conversation.get("id") or "")) or {}).get("review_of"):
            continue
        if conversation.get("parent_conversation_id"):
            continue
        # A hold-off: a conversation is created before it is bound to a topic and marked. Without this pause the
        # bridge announces in General what it has only just started creating — "untitled", because there is no name
        # yet. What was really started past the bridge stays ownerless three minutes later too.
        born = str(conversation.get("created_at") or "")
        if born:
            try:
                started = datetime.fromisoformat(born.replace("Z", "").split("+")[0])
                if (datetime.utcnow() - started).total_seconds() < _config.ORPHAN_GRACE:
                    continue
            except ValueError:
                pass
        stamp = str(conversation.get("updated_at") or conversation.get("created_at") or "")
        if stamp:
            try:
                # In this file `datetime` is already the class itself (`from datetime import datetime`), not the module.
                when = datetime.fromisoformat(stamp.replace("Z", "").split("+")[0])
                if (datetime.utcnow() - when).total_seconds() > _config.ORPHAN_FRESH_HOURS * 3600:
                    continue
            except ValueError:
                pass
        fresh.append(conversation)
    if not fresh:
        return
    chat_id, rig_thread_id = _notify.gate_destination()         # about the rig: its topic; the button then binds the topic it is pressed in
    for conversation in fresh[:3]:
        cid = str(conversation.get("id"))
        # The list returns a shortened object: it has no `parent_conversation_id`, so reviewers slipped into the
        # announcements of orphans. There are at most three candidates here, so the details are not expensive.
        detail = {}
        try:
            detail = _canvas.oh_get("/conversations/" + cid) or {}
        except Exception:                                        # noqa: BLE001
            detail = {}
        if detail.get("parent_conversation_id"):
            continue
        # We recognise a reviewer by the conversation's tag as well: our record of it is removed as soon as the
        # verdict is taken, while the conversation itself lives until the next cleanup — and in that gap it looks
        # like found lost work.
        if (detail.get("tags") or {}).get("reviewof"):
            continue
        # We do not announce our own. The sweep looks for work started past the bridge; our task has a record with
        # a goal, a branch and tags. A binding will not do for this: it is exactly what flickers, and while I was
        # cleaning old rooms both live tasks went into General as "lost work".
        own = _records.recall_goal(cid) or {}
        tags_now = detail.get("tags") or {}
        ours = bool(own.get("objective") or own.get("branch")
                    or tags_now.get("branch") or tags_now.get("projects"))
        if ours and cid in bound_conversation_ids():
            # rig-bridge-64: tags alone used to be enough to skip - but every properly
            # dispatched room carries them, so a room whose topic died (say_plain() already
            # popped its binding) passed this exact check forever. A fresh check against the
            # live bindings, not just the tags, is what actually answers whether this room
            # still has a way back - re-read here rather than trusted from the sweep-tick's
            # earlier snapshot, which a revive_topic() call moments ago could have changed.
            _common.log("сироти:", "%s - наша задача, привʼязка жива, не оголошую" % str(cid)[:8])
            continue
        if (_records.recall_goal(cid) or {}).get("review_of"):
            continue
        events = "?"
        try:
            raw = _canvas.oh_get("/conversations/%s/events/count" % cid) or {}
            events = raw.get("count") if isinstance(raw, dict) else raw
        except Exception:                                        # noqa: BLE001
            pass
        # An empty name is no reason to send empty quotes: we say what we know.
        title = _text.clean_title(conversation) or _text.clean_title(detail)
        row = _records.recall_goal(cid) or {}
        branch = row.get("branch") or ""
        projects = ", ".join(row.get("projects") or [])
        who = title[:60] if title else "без назви"
        lines = [
            "Знайшлась розмова, яку ніхто тут не веде: %s" % who,
            "id %s · стан %s · подій %s%s%s" % (
                cid[:8], detail.get("execution_status") or conversation.get("execution_status")
                or "?", events,
                (" · проекти %s" % projects) if projects else "",
                (" · гілка %s" % branch) if branch else ""),
            "",
            "Кнопка привʼяже її до того топіка, де ти натиснеш. Або /use %s там же." % cid[:8],
        ]
        _notify.say_kb(chat_id, _common.NL.join(lines),
               {"inline_keyboard": [[{"text": "▶️ вести тут", "callback_data": "use:" + cid[:8]}],
                                    [{"text": "прибрати", "callback_data": "drop:" + cid[:8]}]]},
               rig_thread_id)
        with _state.LOCK:
            _state.STATE.setdefault("announced_conversations", [])
            _state.STATE["announced_conversations"] = (_state.STATE["announced_conversations"] + [cid])[-50:]
            _state.save_state(_state.STATE)


__all__ = ['_ORPHAN_DUE', 'announce_orphans', 'bound_conversation_ids', 'telegram_loop']
