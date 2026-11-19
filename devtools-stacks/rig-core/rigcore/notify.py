"""`rigcore.notify` - the notice gate and the room/card speaker functions (design section 3.1, step
09, docs/research/2026-09-29-rig-core-module-design.md): `say`/`say2`/`say_conv`/`say_kb`/`say_all`,
`card_note`, `room_notice` and the notice gate (`gate_row`...`gate_flush`). `transport()` (below the
moved code) is the seam the design's own section 3.2 names: every call this module's own functions
make into Telegram goes through it, so a different chat surface - or `NullTransport`, when nothing
is registered - can stand in without changing any of the functions above."""
import contextlib
import hashlib
import json
import os
import re
import threading
import time
from datetime import datetime

from rigcore import common as _common
import rigcore.common.clock as _clock
import rigcore.common.config as _config
import rigcore.common.filestore as _fs
import rigcore.common.hooks as _hooks
import rigcore.common.i18n as _i18n
import rigcore.common.noticerules as _rules
import rigcore.common.settings as _settings
import rigcore.common.state as _state
import rigcore.common.text as _text
from rigcore import records as _records
from rigcore import topics as _topics


TG_LIMIT = 3900          # Telegram caps a message at 4096; leave room for prefixes


def allowed_chats():
    """Chats permitted to drive the agent: the env allowlist plus whatever paired."""
    return _config.ALLOWED | set(_state.STATE.get("paired") or [])


def telegram_off():
    if not _config.TOKEN or os.environ.get("TELEGRAM_OFF", "").strip().lower() in ("1", "on", "yes"):
        return True
    return os.path.exists(_config.TELEGRAM_OFF_FLAG)


# ---------------------------------------------------------------- rig-bridge-2026-09-24: every room is supervised
#
# A room is supervised whether or not a Telegram topic is bound to it. A bound room keeps its binding in
# STATE["bindings"]; every other room of ours gets an entry of the same shape in STATE["rooms"], keyed
# `room:<cid>`. `split_bkey()` turns that key into the pseudo-chat `room` and the thread `<cid>`, so the
# guards run unchanged and whatever they say reaches `room_say()` instead of a chat.
#
# `ROOM_CHAT` itself moved to `common.config` at step 09: `rigcore.canvas` (L1, `is_room_key()`) needs
# it too, and this module (L3) is not a level canvas may import from.
def gate_row(text, category, speaker):
    """A notice row in rig-notify's format - the same fields notice_gate() writes."""
    now = time.time()
    text = str(text or "")
    nid = "devtools-bridge-%d-%s" % (int(now * 1000), hashlib.sha256(text.encode("utf-8")).hexdigest()[:6])
    return {"v": 1, "id": nid, "at": round(now, 3), "iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
            "host": "devtools", "source": "bridge:" + (speaker or "bridge"), "category": category or "rooms",
            "severity": gate_severity(speaker or "bridge"), "kind": "bridge/" + (speaker or "bridge"),
            "dedup": hashlib.sha256(re.sub(r"\d+", "#", text)[:400].encode()).hexdigest()[:16],
            "event": category or "rooms", "text": text[:4000], "telegram": "pending"}


def room_notice(cid, text, outcome, detail):
    """What a guard said about a room, kept where the panel reads it (the notices block)."""
    category, speaker = gate_caller()
    body = "[%s] %s" % (str(cid)[:8], str(text or "")) if cid else str(text or "")
    row = gate_row(body, category or "rooms", speaker or "room")
    if cid:
        row["cid"] = str(cid)
    gate_record(row, outcome, detail)


def room_say(cid, text, quiet=False):
    """A guard speaking about a room with no binding: its own topic when Telegram is on, the panel always."""
    cid = str(cid or "")
    if telegram_off():
        room_notice(cid, text, "off", "Telegram is off on this rig - panel only")
        return None
    say_conv(cid, text)
    return None


def tg_off_record(method, params):
    """Telegram is off: an owner-facing message is recorded for the panel instead of vanishing."""
    if method not in GATE_METHODS or getattr(_GATE_LOCAL, "bypass", False):
        return
    try:
        category, speaker = gate_caller()
        if category is None:
            return                                                # the room's own relay: not a notice
        text = str(params.get("text") or params.get("caption") or "(a file)")
        gate_record(gate_row(text, category, speaker), "off", "Telegram is off on this rig - panel only")
    except Exception as e:                                        # noqa: BLE001
        _common.log("gate:", "not recorded - %s" % str(e)[:100])


GATE_METHODS = ("sendMessage", "sendPhoto", "sendDocument")
GATE_REVIEWS = ("send_card", "card_note", "say_verdict", "ask_merge", "say_conflict_card", "say_outcome",
                "take_reviews", "deliver_review", "publish_merge_gate", "drive_cards", "publish_findings",
                "collect_reviewer_verdicts", "collect_conflict_resolutions", "maybe_offer_merge")
GATE_ROOMS = ("say_conv", "report_finished", "report_sandbox", "push_unfinished", "push_goal",
              "tier_ladder", "commit_progress_recover", "rereading", "maybe_auto_handover",
              "maybe_redrive_goal", "recover_conversation", "announce_orphans", "capture_outcome",
              "note_test_result", "escalate_broken_tools", "offer_confirmation", "offer_asked", "offer_answer",
              "refusal_streak_recover", "reviewer_watch")
GATE_OTHER = {"budget_watch": "routing", "push_secrets": "security"}
_GATE = {"reply": None, "flusher": False}
_GATE_LOCAL = threading.local()
# rig-canvas-2026-09-29 (the bridge's own mirrored chatter): 2026-09-29 unread live count - 35
# bridge/say_conv, 25 bridge/card_note, 14 bridge/send_card of 143 unread `warn` notices (74, more
# than half). All three already say the same thing a second time: `say_conv` mirrors into the room's
# own topic, `card_note`/`send_card` write the review card directly - the panel's own primary surface.
# A real failure or escalation the owner has not seen anywhere else still needs `warn`/`action`; a
# notice whose content is already on the card the owner is looking at does not, so these three read
# `info` instead - kept, just no longer counted as actionable unread (`review-server`'s own
# `countable_unread` only counts `warn`/`action`).
GATE_INFO_SPEAKERS = ("say_conv", "card_note", "send_card")
_MERGER = _rules.Merger()                                   # what went out, so a repeat is counted into it (rigcore.common.noticerules)


@contextlib.contextmanager
def notice_as(key):
    """Name what the messages sent inside this block are, for the rule table (`rigcore.common.noticerules`): a finer key than
    the function that speaks - `send_card:merge` asks for a decision and rings, `send_card:automerge` only announces and does not."""
    before = getattr(_GATE_LOCAL, "hint", None)
    _GATE_LOCAL.hint = key
    try:
        yield
    finally:
        _GATE_LOCAL.hint = before


def gate_severity(speaker):
    return "info" if speaker in GATE_INFO_SPEAKERS else "warning"


def gate_quiet():
    """(inside quiet hours now?, "HH:MM-HH:MM <zone>"), from the settings registry's one reading of the window, in the owner's zone."""
    window = _settings.quiet_window()
    if not window:
        return False, ""
    try:
        start, end = [int(p.split(":")[0]) * 60 + int(p.split(":")[1]) for p in window]
    except (ValueError, IndexError):
        return False, ""
    local = _clock.display()
    here = local.hour * 60 + local.minute
    quiet = (here >= start or here < end) if start > end else (start <= here < end)
    return quiet, "%s-%s %s" % (window + (_clock.zone_name(),))


def gate_caller():
    """(category, the function that speaks) for an owner-facing message, or (None, "") for relay/replies."""
    import inspect
    frame = inspect.currentframe()
    goal_watch = False
    found = None
    while frame is not None:
        name = frame.f_code.co_name
        if frame.f_code.co_filename.endswith("goal-watch.py"):
            goal_watch = True
        if found is None:
            if name in GATE_REVIEWS:
                found = ("reviews", name)
            elif name in GATE_OTHER:
                found = (GATE_OTHER[name], name)
            elif name in GATE_ROOMS or name.startswith("nudge_"):
                found = ("rooms", name)
        frame = frame.f_back
    if found:
        return found
    if goal_watch:
        return "rooms", "goal-watch"
    return None, ""


def gate_record(row, outcome, detail=""):
    """rig-notify's two lines: the notice, then what the Telegram leg did. Trimmed past 512 KB."""
    path = _config.GATE_NOTICES
    try:
        with _fs.path_lock(path):                                  # the two lines stay together; rig-notify takes the same lock
            _fs.append_jsonl(path, row)
            _fs.append_jsonl(path, {"v": 1, "id": row["id"], "at": time.time(), "telegram": outcome, "detail": detail[:200]})
            if os.path.getsize(path) > 512 * 1024:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    lines = fh.read().splitlines(True)
                _fs.atomic_write(path, "".join(lines[len(lines) // 2:]))
    except OSError as e:
        _common.log("gate:", "notice not recorded - %s" % str(e)[:100])


_RIG_TRY = {"failed_at": 0.0}                                # a chat where the topic could not be made is not asked again for 10 min


def rig_thread(chat):
    """The thread of the rig topic in `chat`, made once; None for a chat with no topics or when none can be made.

    The rig topic is where everything about the rig itself goes (a digest, a guard, a stall with no task): a forum's
    General is not a place a message may land by accident. It lives in the registry under `rig:topic`, so it has the
    same lock, the same dead-topic handling and the same "made at most once" as a task's topic."""
    if chat is None or telegram_off() or not transport().is_forum(chat):
        return None

    def make(name):
        if str(_settings.get("platform")).lower() == "none" or time.time() - _RIG_TRY["failed_at"] < 600:
            return None
        thread = transport().room_topic(chat, name)
        if not thread:
            _RIG_TRY["failed_at"] = time.time()
            _common.log("gate:", "the rig topic cannot be made (is the bot an admin with Manage Topics?)")
            return None
        _common.log("gate:", "the rig topic made")
        return (chat, thread)
    try:
        got = _topics.topic_for(_topics.RIG_KEY, make=make, name="rig")
    except TimeoutError:
        return None
    return int(got[1]) if got and int(got[0]) == int(chat) else None


def gate_destination():
    """(chat, thread) of the one place about-the-rig messages go: the panel's notify_chat, else the group.

    In a forum the thread is always the rig topic - a thread-less `notify_chat` that is a forum means "the rig topic
    there", never its General. (chat, None) from a forum means the topic could not be made; the send then refuses
    and the refusal is recorded (`bridge.tg`), it does not fall into General."""
    chosen = str(_settings.get("notify_chat") or "").strip()
    chat, thread = None, None
    if chosen:
        part, _, rest = chosen.partition(":")
        try:
            chat, thread = int(part), (int(rest) if rest else None)
        except ValueError:
            chat, thread = None, None
    if chat is None:
        chat = main_chat()
    return chat, thread or rig_thread(chat)


def gate_held(change=None):
    """Read (and, with `change`, rewrite) the held list under a lock - the bridge and goal-watch share it."""
    if change is None:
        with _fs.path_lock(_config.GATE_HELD):
            return _fs.read_status(_config.GATE_HELD, [], list)[0]
    return _fs.update_json(_config.GATE_HELD, change, default=[], want=list, ensure_ascii=False)


def gate_flush():
    """Outside quiet hours: everything held goes out as ONE digest to the notify destination."""
    if gate_quiet()[0] or not os.path.exists(_config.GATE_HELD):
        return 0
    taken = []

    def take(items):
        taken.extend(items)
        return []
    try:
        gate_held(take)
    except OSError:
        return 0
    if not taken:
        return 0
    lines = ["Held during quiet hours (%d) - cards and their buttons are in the panel:" % len(taken)]
    for item in taken:
        lines.append("[%s UTC, %s] %s" % (time.strftime("%H:%M", time.gmtime(float(item.get("at") or 0))),
                                         item.get("category") or "rooms",
                                         " ".join(str(item.get("text") or "").split())[:300]))
    chat, thread = gate_destination()
    params = dict(chat_id=chat, text=_common.NL.join(lines)[:4000], link_preview_options={"is_disabled": True})
    _GATE_LOCAL.bypass = True
    try:
        got = transport().api("sendMessage", thread=thread, **params) or {}
    finally:
        _GATE_LOCAL.bypass = False
    if not got.get("ok"):
        gate_held(lambda items: taken + items)                    # not delivered: back in the queue
        return 0
    try:
        for item in taken:
            if item.get("nid"):
                _fs.append_jsonl(_config.GATE_NOTICES, {"v": 1, "id": item["nid"], "at": time.time(), "telegram": "sent",
                                                        "detail": "in the quiet-hours digest"})
    except OSError:
        pass
    _common.log("gate:", "quiet-hours digest: %d held message(s) in 1 Telegram message" % len(taken))
    return len(taken)


def _gate_flusher():
    while True:
        time.sleep(60)
        try:
            gate_flush()
        except Exception as e:                                    # noqa: BLE001
            _common.log("gate:", "digest failed - %s" % str(e)[:100])


def _topic_of(params):
    """(chat, thread) a send names: the one place that reads the thread the door put on it (receipt and merge key)."""
    return params.get("chat_id"), params.get("message_thread_id")


def _merge_edit(sent, count):
    """A repeat is not sent: the message already in the topic says how many times instead (an edit, which makes no sound).
    Nothing to edit - the first one is still waiting in quiet hours, or its id was not kept - leaves the count on the panel's row."""
    if not sent or not sent.get("message_id"):
        return
    params = {"chat_id": sent["chat_id"], "message_id": sent["message_id"], "text": _rules.merged_text(sent.get("text"), count),
              "link_preview_options": {"is_disabled": True}}
    for field in ("parse_mode", "reply_markup"):
        if sent.get(field):
            params[field] = sent[field]
    try:
        transport().api("editMessageText", **params)
    except Exception as e:                                        # noqa: BLE001
        _common.log("gate:", "a repeat was not folded into its first message - %s" % str(e)[:100])


GATE_ANSWERS = ("muted", "off", "dropped", "merged", "held")        # the keys `notice_gate` adds to its "ok, no message id" answer: the gate kept the message back


def notice_gate(method, params):
    """None to send as asked; otherwise the answer to give the caller instead of sending."""
    if method not in GATE_METHODS or getattr(_GATE_LOCAL, "bypass", False):
        return None
    if _GATE["reply"] is not None and threading.get_ident() == _GATE["reply"]:
        return None                                               # a reply to the owner's own command
    if not _GATE["flusher"] and _GATE["reply"] is not None:
        _GATE["flusher"] = True
        threading.Thread(target=_gate_flusher, daemon=True).start()
    quiet, window = gate_quiet()
    category, speaker = gate_caller()
    _GATE_LOCAL.merge = None
    if category is None:
        if quiet:
            params["disable_notification"] = True                 # the room's own relay: silent, not held
        return None
    text = str(params.get("text") or params.get("caption") or "(a file)")
    now = time.time()
    nid = "devtools-bridge-%d-%s" % (int(now * 1000), hashlib.sha256(text.encode("utf-8")).hexdigest()[:6])
    row = {"v": 1, "id": nid, "at": round(now, 3), "iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
           "host": "devtools", "source": "bridge:" + speaker, "category": category, "severity": gate_severity(speaker),
           "kind": "bridge/" + speaker, "dedup": hashlib.sha256(re.sub(r"\d+", "#", text)[:400].encode()).hexdigest()[:16],
           "event": category, "text": text[:4000], "telegram": "pending"}
    held = {"ok": True, "result": {"message_id": None}}
    if not _settings.notice_enabled(category):
        gate_record(row, "muted", "muted: the panel switched %s notices off (notify_%s)" % (category, category))
        return dict(held, muted=category)
    if str(_settings.get("platform")).lower() == "none":
        gate_record(row, "off", "the panel settings say platform none - notices file only")
        return dict(held, off="platform none")
    # Telegram rings only for what needs the owner (owner, 2026-10-20): the rule table decides, not this function.
    key = getattr(_GATE_LOCAL, "hint", None) or speaker
    verdict = _rules.notice_verdict(key, text, keyboard=bool(params.get("reply_markup")))
    row["ring"] = verdict.ring
    if verdict.drop:
        gate_record(row, "dropped", "empty: nothing to report (%s)" % key)
        return dict(held, dropped="empty")
    mkey = None
    if verdict.merge_s and method == "sendMessage":
        mkey = _rules.merge_key(key, verdict.merge_by, *_topic_of(params), row["dedup"])
        count = _MERGER.repeat(mkey, verdict.merge_s)
        if count > 1:
            gate_record(row, "merged", "repeat x%d of the message already in the topic (%s)" % (count, key))
            _merge_edit(_MERGER.sent(mkey), count)
            return dict(held, merged=count)
    if quiet and verdict.ring == _rules.SOUND:                    # a message that would ring waits for the morning; one that does not need not
        gate_held(lambda items: (items + [{"at": now, "category": category, "text": text[:1500], "nid": nid,
                                           "source": speaker}])[-300:])
        gate_record(row, "queued", "quiet hours %s" % window)
        return dict(held, held="quiet hours")
    if verdict.ring == _rules.SILENT:
        params["disable_notification"] = True
    _GATE_LOCAL.merge = mkey
    gate_record(row, "sent", "passed the gate")
    _GATE_LOCAL.nid, _GATE_LOCAL.severity = nid, row["severity"]  # the row this send belongs to: `gate_receipt` adds where it went
    return None


_RECEIPT_SEEN = {}                                           # (outcome, chat, thread) -> when a failure row for it was last written


def gate_receipt(method, params, answer):
    """What a send did, written beside the notice it belongs to: `outcome`, `chat`, `thread`, `message_id`.

    A send with a notice row (the gate wrote one) gets one more line for it - sent or not. A send with no row (a room's
    relay, a file) is recorded only when it did NOT arrive, and then once per (outcome, chat, thread) per 10 minutes: the
    panel must show that something was refused, not carry a row for every repeat of it."""
    nid = getattr(_GATE_LOCAL, "nid", None)
    _GATE_LOCAL.nid = None
    mkey, _GATE_LOCAL.merge = getattr(_GATE_LOCAL, "merge", None), None
    ok = bool(answer.get("ok"))
    what = "sent" if ok else "no-topic" if answer.get("no_topic") else "closed" if answer.get("closed") else "failed"
    if ok and not nid:
        return
    chat, thread = _topic_of(params)
    where = {"chat": chat, "thread": thread, "message_id": (answer.get("result") or {}).get("message_id")}
    if ok and mkey and where["message_id"]:                       # the message a repeat will be counted into (and edited)
        _MERGER.remember(mkey, chat_id=where["chat"], message_id=where["message_id"], text=params.get("text"),
                         parse_mode=params.get("parse_mode"), reply_markup=params.get("reply_markup"))
    detail = "" if ok else str(answer.get("description") or "not delivered")[:160]
    if not nid:
        seen_key = (what, str(where["chat"]), str(where["thread"]))
        if time.time() - _RECEIPT_SEEN.get(seen_key, 0) < 600:
            return
        _RECEIPT_SEEN[seen_key] = time.time()
        if len(_RECEIPT_SEEN) > 200:
            _RECEIPT_SEEN.clear()
        row = gate_row("%s: a %s was not delivered - %s" % (what, method, detail), "rooms", "tg")
        gate_record(row, what, detail)
        nid = row["id"]
    try:
        _fs.append_jsonl(_config.GATE_NOTICES, dict({"v": 1, "id": nid, "at": time.time(), "telegram": what,
                                                     "detail": detail or "delivered"}, **where))
    except OSError:
        pass


def topic_target(cid, name=None, make=None):
    """(chat, thread) of the topic this conversation speaks in: the ONE decision every path asks.

    A reviewer, hand-over heir, fix or clean round, conflict resolver, re-dispatch and a person's own /new all
    resolve to the same task key, and `topics.topic_for` answers with the task's topic - the registered one,
    else one its conversations already have (the oldest), else a new one made by `make(name)` at most once.
    A conversation with no task record is a side conversation: its own card's topic if it has one, never a new
    one. None when there is no topic and `make` is not allowed.
    """
    root, key = _records.task_key(cid)
    if key is None:
        got = _records.card_topic(cid)
        return (got["chat"], got["thread"]) if got else None
    got = _topics.topic_for(key, candidates=lambda: _records.topic_candidates(root, key), make=make, name=name)
    own = _records.card_topic(cid) if got else None
    if own and (own["chat"], own["thread"]) != tuple(got):
        # This conversation's card still names a topic the task no longer speaks in: that topic becomes an alias
        # (old messages and buttons keep resolving) and the card follows the task, once.
        _topics.topic_register(key, [own])
        _records.card_update(cid, lambda store: store.__setitem__(
            "topic", {"chat": got[0], "thread": got[1], "name": own.get("name") or ""}))
    return got


def topic_note(cid, chat, thread, name=""):
    """A topic was made or chosen for this conversation by something other than `topic_target` (a person's /new,
    a hand-over, a revived topic). It is recorded as the task's topic if the task has none, else as an alias, so
    the next path that asks finds one answer. Returns (chat, thread) of the task's topic, None for a side
    conversation or a chat with no thread."""
    if not thread:
        return None
    _root, key = _records.task_key(cid)
    if key is None:
        return None
    return _topics.topic_adopt(key, chat, thread, name=name)


def topic_alias(chat, thread):
    """(chat, thread) a message from an old topic of a task should be handled in: the task's current topic when
    `thread` is one of its aliases, otherwise unchanged."""
    got = _topics.topic_resolve(chat, thread) if thread else None
    return (got[0], got[1]) if got else (chat, thread)


def room_topic_target(cid, row):
    """(chat, thread) for a room no topic is bound to: its TASK's topic, made once, when first needed.

    One topic per task (owner, 2026-09-29). The topic comes from `topic_target`; this adds the rules of when
    Telegram may be asked to make one - a forum with the right to manage topics, no quiet hours, platform not
    none. A conversation with no task record, or a rig that may not make one, gets the notify destination.
    """
    root, key = _records.task_key(cid)
    group = main_chat()
    make = None
    if (key is not None and group is not None and not telegram_off() and not gate_quiet()[0]
            and str(_settings.get("platform")).lower() != "none"):
        def make(name):
            thread = transport().room_topic(group, name)
            if thread:
                _common.log("gate:", "%s: its own topic now" % str(root)[:8])
            return (group, thread)
    rec = (_records.recall_goal(root) or row or {}) if key is not None else {}
    name = " ".join(str(rec.get("title") or rec.get("objective") or ("room " + str(root)[:8])).split())[:100]
    got = topic_target(cid, name=name, make=make)
    if got:
        return int(got[0]), int(got[1])
    return gate_destination()


def say(chat_id, text, quiet=False, thread=None):
    """Send text; tables go as native rich tables, prose as HTML.

    A rich message cannot carry inline formatting, and an HTML message cannot carry a table,
    so a message containing both is split rather than losing one of them.
    """
    if str(chat_id) == _config.ROOM_CHAT:                              # every-room-is-supervised
        return room_say(thread, text, quiet)
    text = transport().clean_markup(text)
    card_seal(chat_id, thread, text)
    if _config.RICH_TABLES and "|" in (text or ""):
        parts = transport().split_tables(text)
        if any(kind == "table" for kind, _ in parts):
            for kind, payload in parts:
                if kind == "table":
                    if not transport().send_rich_table(chat_id, payload, thread):
                        say_plain(chat_id, transport().md_to_html_table_fallback(payload), quiet, thread)
                elif payload.strip():
                    say_plain(chat_id, payload, quiet, thread)
            return
    say_plain(chat_id, text, quiet, thread)


def say_plain(chat_id, text, quiet=False, thread=None):
    """Send text, split at line boundaries so code and lists survive the cut.

    thread is Telegram's topic of the chat: without it a reply lands in the group's
    General topic instead of the one being watched. A topic that is dead, closed or missing is handled where the
    send is made (`bridge.tg`: revive, reopen or refuse), once, for every method - not here. Returns the answer to the
    last part sent (None for empty text)."""
    text = text.rstrip()
    if not text:
        return None
    while text:
        if len(text) <= TG_LIMIT:
            chunk, text = text, ""
        else:
            cut = text.rfind("\n", 0, TG_LIMIT)
            if cut < TG_LIMIT // 2:
                cut = TG_LIMIT
            chunk, text = text[:cut], text[cut:].lstrip("\n")
        params = dict(chat_id=chat_id, disable_notification=quiet,
                      link_preview_options={"is_disabled": True})
        d = transport().api("sendMessage", text=transport().format(chunk), parse_mode="HTML", thread=thread, **params)
        if not d.get("ok"):
            # an unformatted message beats a missing one
            d = transport().api("sendMessage", text=chunk, thread=thread, **params)
        if not d.get("ok") and (d.get("no_topic") or d.get("closed") or DEAD_TOPIC.search(str(d.get("description") or ""))):
            return d                                    # no place to say it: `bridge.tg` handled and recorded it, the rest would only repeat
    return d                                            # the answer to the last part: what `spool_say` reports


def card_seal(chat_id, thread, text=""):
    """End the action card in this topic, so the next action starts a new one below the message.

    Skipped for the card's own kind of text: sealing on that would be circular.
    """
    if str(text or "").startswith("⚙️"):
        return
    try:
        transport().bubbles_clear(_text.bkey(chat_id, thread), chat_id)
    except Exception as e:
        _common.log("card seal:", str(e)[:120])


def say2(chat_id, thread, text, quiet=False):
    say(chat_id, text, quiet=quiet, thread=thread)


DEAD_TOPIC = re.compile(r"thread not found|TOPIC_DELETED|TOPIC_ID_INVALID|THREAD_NOT_FOUND"
                        r"|message thread|topic.*not found|topic.*invalid", re.I)
TOPIC_ALIVE_CACHE = {}


def other_bindings(cid, key):
    """Where else this conversation is being watched, so a duplicate notice is explainable."""
    out = []
    # rig-core-2026-09-29-step-09: through rigcore.records.bindings_matching(), not STATE["bindings"]
    # directly - only rigcore.records may (design 3.3, step 08), once this lived here in rigcore too.
    for k, b in _records.bindings_matching(cid):
        if k == key:
            continue
        chat, thread = _text.split_bkey(k)
        out.append(_i18n.t("notify.binding_topic", thread=thread) if thread else _i18n.t("notify.binding_chat", chat=chat))
    return out


def say_kb(chat_id, text, keyboard, thread=None):
    if str(chat_id) == _config.ROOM_CHAT:                              # every-room-is-supervised
        room_say(thread, text)
        return {}
    card_seal(chat_id, thread, text)
    params = dict(chat_id=chat_id, text=text, reply_markup=keyboard,
                  link_preview_options={"is_disabled": True})
    return transport().api("sendMessage", thread=thread, **params)


def main_chat():
    """Where to write what concerns the rig rather than a particular conversation.

    The group, not the private chat: that is where the topics are, where the work is done, and where more than
    one person sees it. The private one stays as a fallback — for when there is no group at all.

    Two places used to take "the first chat" from a set, and in a set the order is arbitrary: with two allowed
    chats some messages flew into the group, some into the bot, and the hash layout decided which.
    """
    chats = [str(c) for c in (allowed_chats() or [])]
    if not chats:
        return None
    groups = sorted(c for c in chats if c.startswith("-"))
    if groups:
        return int(groups[0])
    return int(sorted(chats)[0])


def say_all(text):
    """A short message about the rig itself: the rig topic (or the notify_chat override), one place, never a forum's General."""
    try:
        chat, thread = gate_destination()
        if chat:
            say(chat, text, thread=thread)
    except Exception as e:                                        # noqa: BLE001
        _common.log("notice:", str(e)[:100])


def conv_target(cid):
    """Where to write about this conversation: (chat, thread) of its topic, or (chat, None) as a fallback.

    A reviewer speaks in its task's topic, not in its own: it is part of that history, not a second history.
    The same goes for everything that continues or serves somebody (a successor after a hand-over, a "fixes
    from the review" child, a conflict resolver): `task_key` resolves them all to the root. One topic per task.
    """
    row = _records.recall_goal(cid) or {}
    root, _key = _records.task_key(cid)
    # A private chat binds a conversation without a thread; that is the one place a binding still decides.
    for key, val in _records.bindings_matching(root):
        chat, _, thread = str(key).partition(":")
        if not thread:
            try:
                return int(chat), None
            except ValueError:
                continue
    try:
        # without a topic of its own: the rig topic (see room_topic_target) - a visible choice, never the group's General
        return room_topic_target(cid, row)
    except Exception as e:                                       # noqa: BLE001
        _common.log("notice:", "where to write about %s - undecided: %s" % (str(cid)[:8], str(e)[:100]))
        return None, None                                        # say_conv records it as failed; there is no silent General


def card_note(cid, text, keyboard=None):
    """A note that replies under the room's card - so what came later is read where the decision is."""
    store = _records.card_load(cid)
    card = store.get("card") or {}
    chat, thread = card.get("chat"), card.get("thread")
    if not chat:
        chat, thread = conv_target(cid)
    # the-panel-is-where-a-card-lives: recorded in full, for the panel; Telegram is a mirror.
    note = None
    if chat is not None and not telegram_off():
        body = text if thread else "[%s] %s" % (str(cid)[:8], text)
        card_seal(chat, thread, body)
        params = dict(chat_id=chat, text=body[:4096], link_preview_options={"is_disabled": True})
        if card.get("msg"):
            params["reply_parameters"] = {"message_id": int(card["msg"]), "allow_sending_without_reply": True}
        if keyboard:
            params["reply_markup"] = keyboard
        got = transport().api("sendMessage", thread=thread, **params) or {}
        note = (got.get("result") or {}).get("message_id")

    def change(st):
        notes = st.get("notes") or []
        notes.append({"msg": note, "to": card.get("msg"), "at": datetime.utcnow().isoformat(),
                      "text": text[:2000], "sent": bool(note)})
        st["notes"] = notes[-20:]
    _records.card_update(cid, change)
    return note


def rig_pair():
    """(chat, thread) of the rig topic as registered, or None."""
    return _topics.topic_canonical(_topics.RIG_KEY)


def is_rig_place(chat, thread):
    """Is (chat, thread) where the rig itself speaks - the rig topic or the owner's notify_chat topic? Then a message about
    one conversation has to name it."""
    try:
        pair = (int(chat), int(thread))
    except (TypeError, ValueError):
        return False
    return pair == rig_pair() or str(_settings.get("notify_chat") or "").strip() == "%d:%d" % pair


def say_conv(cid, text, keyboard=None):
    """A message about a task goes into the task's topic. A conversation with no topic of its own speaks in the rig topic, named by its id. About the rig itself - through say_all."""
    chat, thread = conv_target(cid)
    if chat is None:
        _common.log("notice:", "nowhere to write about %s" % str(cid)[:8])
        room_notice(cid, text, "failed", "no chat to send to - panel only")   # every-room-is-supervised
        return False
    if thread is None or is_rig_place(chat, thread):
        text = "[%s] %s" % (str(cid)[:8], text)             # not in its own topic (a private chat, or the rig topic): say whose it is
    try:
        if keyboard:
            say_kb(chat, text, keyboard, thread)
        else:
            say2(chat, thread, text)
        return True
    except Exception as e:                                        # noqa: BLE001
        _common.log("notice:", str(e)[:120])
        return False


# ---------------------------------------------------------------- the spool: what host scripts say about a room or a task
#
# One door for Telegram, stage 3 (docs/research/2026-10-11-one-door-for-telegram.md section 3). `rig-notify --room/--task`
# on 109 cannot know a topic (the registry is the bridge's), so it leaves `{id, text, dest, kind, severity, at}` in
# `notify-spool/` and the bridge says it here, through `tg()`. Measured 2026-10-10: room-outcome-audit alone put 384 such
# notices into General in one day.
SPOOL_PER_PASS = 10               # files said per pass: the rest wait for the next (`_tg_pace` paces each send as well)
SPOOL_STALE = 3600                # a file the door has refused for this long is given up on, said once in the rig topic
SPOOL_RETRY = 60                  # a refused file is tried again no sooner than this
SPOOL_OUTCOMES = 2000             # lines of `outcomes.jsonl` kept (about 300 KB): rig-notify copies them out within 15 min
_SPOOL_TRIED = {}                 # file name -> when it was last refused


def spool_say(notice):
    """Say one spooled notice and report what happened: {outcome: sent|no-topic|closed|failed|off, chat, thread,
    message_id, detail}. A room goes to its task's topic (`conv_target`), a task to its registered topic; whatever has
    none goes to the rig topic, named by its id."""
    dest = notice.get("dest") or {}
    ident, text = str(dest.get("id") or ""), str(notice.get("text") or "")
    if telegram_off():
        return {"outcome": "off", "detail": "Telegram is off on this rig - panel only"}
    if dest.get("scope") == "room":
        chat, thread = conv_target(ident)
    else:
        chat, thread = _topics.topic_canonical(ident) or (None, None)
        if chat is None:
            chat, thread = gate_destination()
    if chat is None:
        return {"outcome": "failed", "detail": "no chat to send to"}
    if thread is None or is_rig_place(chat, thread):
        text = "[%s] %s" % (ident[:8] if dest.get("scope") == "room" else ident, text)
    # the notice row is rig-notify's (it checked the category and the quiet hours): no second row, no second gate. `info`
    # chatter must not reopen a closed topic - the severity rides along to `bridge.tg`.
    _GATE_LOCAL.bypass, _GATE_LOCAL.spool_severity = True, str(notice.get("severity") or "")
    try:
        # a host's notice about a room rings only when its sender says it is critical or urgent (noticerules); the rest is read in the topic
        got = say_plain(chat, text, quiet=_rules.ring_for(notice.get("kind"), notice.get("severity")) == _rules.SILENT,
                        thread=thread) or {}
    finally:
        _GATE_LOCAL.bypass, _GATE_LOCAL.spool_severity = False, ""
    what = "sent" if got.get("ok") else "no-topic" if got.get("no_topic") else "closed" if got.get("closed") else "failed"
    return {"outcome": what, "chat": chat, "thread": thread, "message_id": (got.get("result") or {}).get("message_id"),
            "detail": "" if what == "sent" else str(got.get("description") or "not delivered")[:160]}


def drain_spool(folder, now=None):
    """Say what is waiting in `folder`, oldest first, at most SPOOL_PER_PASS files; returns how many were settled. A file
    is settled once it has an outcome line in `outcomes.jsonl` (which rig-notify copies onto the notice's row) and is
    removed. A refusal (`failed`, `no-topic`) is retried every SPOOL_RETRY seconds until the file is SPOOL_STALE old; then
    it is settled as failed and the rig topic is told once how many were given up."""
    now = now or time.time()
    settled, given_up = 0, 0
    for name in [n for n in _fs.names(folder, ".json") if not n.startswith(".")][:SPOOL_PER_PASS]:
        path = os.path.join(folder, name)
        if now - _SPOOL_TRIED.get(name, 0) < SPOOL_RETRY:
            continue
        notice, status = _fs.read_status(path, None, dict)
        if status != "ok":
            _fs.discard(path)                                     # not a notice (the read kept a copy aside): never retried
            continue
        got = spool_say(notice)
        stale = now - float(notice.get("at") or now) >= SPOOL_STALE
        if got["outcome"] in ("failed", "no-topic") and not stale:
            _SPOOL_TRIED[name] = now
            continue
        if notice.get("id"):
            _fs.append_jsonl(os.path.join(folder, "outcomes.jsonl"), dict(got, id=notice["id"], at=round(time.time(), 6)),
                             keep=SPOOL_OUTCOMES)
        _fs.discard(path)
        _SPOOL_TRIED.pop(name, None)
        settled += 1
        given_up += got["outcome"] in ("failed", "no-topic")
    if given_up:
        say_all("%d notice(s) about rooms could not be delivered to their topic for %d min and were given up (the panel's "
                "notices list has them)" % (given_up, SPOOL_STALE // 60))
    return settled


__all__ = ['DEAD_TOPIC', 'GATE_ANSWERS', 'GATE_INFO_SPEAKERS', 'GATE_METHODS', 'GATE_OTHER', 'GATE_REVIEWS', 'GATE_ROOMS', 'TG_LIMIT', 'TOPIC_ALIVE_CACHE', '_GATE', '_GATE_LOCAL', '_gate_flusher', 'allowed_chats', 'card_note', 'card_seal', 'conv_target', 'gate_caller', 'gate_destination', 'gate_flush', 'gate_held', 'gate_quiet', 'gate_record', 'gate_row', 'gate_severity', 'main_chat', 'notice_gate', 'other_bindings', 'room_notice', 'room_say', 'room_topic_target', 'topic_alias', 'topic_note', 'topic_target', 'say', 'say2', 'say_all', 'say_conv', 'say_kb', 'say_plain', 'telegram_off', 'tg_off_record']


# ---------------------------------------------------------------- rig-core step 09: telegram becomes
# a transport
#
# Design section 3.2: the 31 upward call edges into Telegram (14 of them this module's own - the ones
# rewritten above to call `transport()` instead of a bridge global directly) become one interface,
# registered by whichever module owns the real chat surface (`bridge.py`'s `TelegramTransport`, at
# import time) through `common.hooks.set_transport()`. Without a registration - the default before
# bridge.py runs its own registration line, and every test that imports this module in isolation -
# `transport()` here returns `NullTransport`, which never makes a network call and records what it
# was asked to send the same way `tg_off_record()` above already does for a raw `tg()` call made while
# telegram is off.
#
# The interface is wider than the design's own seven named methods (`api`, `send`, `format`,
# `room_topic`, `bubbles_*`, `offer_retry`, `send_document`): `say()`/`say_plain()`'s existing control
# flow - which of several Telegram-specific operations to try, and in which order, on a dead topic or a
# rejected rich table - stays exactly as it was before this step (a move changes no behaviour), so the
# lower-level operations it already calls (`clean_markup`, `split_tables`, `send_rich_table`,
# `md_to_html_table_fallback`, `revive_topic`) are also reachable on the same object, alongside the
# seven the design names. A later step is free to fold these into `send()` itself, once nothing else
# needs to call them individually - not part of this one.
class Transport:
    """What a chat surface must implement to stand in for Telegram here. Every method mirrors an
    existing bridge.py function's own signature exactly, so wrapping one is never more than a single
    pass-through call - see `TelegramTransport` (bridge.py) for the real implementation and
    `NullTransport` below for what a caller gets when nothing is registered."""

    def api(self, method, **params):
        """The raw `tg(method, **params)` call - editing a message, answering a callback, anything
        with no dedicated method of its own here."""
        raise NotImplementedError

    def send(self, chat_id, text, quiet=False, thread=None):
        """A single, already-formatted message - the generic case a caller with no table/topic
        concerns of its own can reach for. `say()`/`say_plain()` do not call this: they need the finer
        control the methods below give them."""
        raise NotImplementedError

    def format(self, md):
        """Markdown to this surface's own markup - `md_to_html()` for Telegram."""
        raise NotImplementedError

    def clean_markup(self, text):
        raise NotImplementedError

    def split_tables(self, text):
        raise NotImplementedError

    def send_rich_table(self, chat_id, rows, thread=None):
        raise NotImplementedError

    def md_to_html_table_fallback(self, rows):
        raise NotImplementedError

    def revive_topic(self, chat_id, thread):
        raise NotImplementedError

    def room_topic(self, chat_id, title):
        """A room's own topic id, created now if this surface supports one and the caller may make
        one - `None` if it cannot or should not (no forum, no right to manage topics, or this surface
        has no notion of a topic at all)."""
        raise NotImplementedError

    def is_forum(self, chat_id):
        """Does this chat have topics? In one, a message with no thread is General - which no message may land in by accident."""
        raise NotImplementedError

    def bubbles_clear(self, key, chat_id, keep_summary=True):
        """Take down the tool-call "bubbles" under a message - `tools_clear()` for Telegram."""
        raise NotImplementedError

    def offer_retry(self, key, chat_id, mid):
        """Not called by this module today (the design's own edge count: 0 of notify's 14) - kept on
        the interface now so the modules that do call it (`supervise`, step 15) have it to reach for
        without widening the interface again later. Signature matches bridge.py's own
        `retry_offered(key, chat_id, mid)` exactly - the one concrete function this stands in for."""
        raise NotImplementedError

    def send_document(self, chat_id, path, *args, **kwargs):
        raise NotImplementedError

    # bridge slim 2: the topic, binding, keyboard and ask calls the modules above `notify` used to reach through `_legacy`.
    def can_manage_topics(self, chat_id):
        """Is the bot an administrator allowed to make topics in this chat?"""
        raise NotImplementedError

    def create_topic(self, chat_id, name):
        """A new topic named `name`; its thread id, or None."""
        raise NotImplementedError

    def ensure_topic(self, chat_id, thread, name, complain=True):
        """The thread to work in: `thread` if it is a real place, else a topic made now (None outside a forum)."""
        raise NotImplementedError

    def bind(self, chat_id, cid, last_ts=None, thread=None, named=False):
        """Bind a chat or topic to a conversation."""
        raise NotImplementedError

    def kb_retry(self):
        """The one-button keyboard of a retry offer."""
        raise NotImplementedError

    def tools_apply(self, key, chat_id, thread, events, **kwargs):
        """Show the tool calls of `events` on the action card of `key`; how many lines were added."""
        raise NotImplementedError

    def tools_forget(self, key):
        """Forget the stored action card of `key`."""
        raise NotImplementedError

    def panel_answers_ask(self, cid, payload):
        """The panel's answer to a room's question, delivered like the Telegram buttons: `(state, text)`."""
        raise NotImplementedError


class NullTransport(Transport):
    """The default before anything registers a real transport (`common.hooks.transport()` returns
    `None` until `bridge.py` runs its own registration line, and every test that imports this module
    on its own never runs it at all). Records to the notice feed the same way a real `tg()` call
    already does while telegram is off (`tg_off_record()`, above) - never a network call, never a
    raised exception, so a caller reaches the same shape of answer either way."""

    def api(self, method, **params):
        tg_off_record(method, params)
        return {"ok": False, "description": "telegram is off on this rig"}

    def send(self, chat_id, text, quiet=False, thread=None):
        return self.api("sendMessage", chat_id=chat_id, text=text, disable_notification=quiet,
                        thread=thread)

    def format(self, md):
        return md

    def clean_markup(self, text):
        return text

    def split_tables(self, text):
        return [("text", text)]

    def send_rich_table(self, chat_id, rows, thread=None):
        return False

    def md_to_html_table_fallback(self, rows):
        return _common.NL.join(" | ".join(str(c) for c in row) for row in rows)

    def revive_topic(self, chat_id, thread):
        return None

    def room_topic(self, chat_id, title):
        return None

    def is_forum(self, chat_id):
        return False

    def bubbles_clear(self, key, chat_id, keep_summary=True):
        return None

    def offer_retry(self, key, chat_id, mid):
        return None

    def send_document(self, chat_id, path, *args, **kwargs):
        return None

    def can_manage_topics(self, chat_id):
        return False

    def create_topic(self, chat_id, name):
        return None

    def ensure_topic(self, chat_id, thread, name, complain=True):
        return None

    def bind(self, chat_id, cid, last_ts=None, thread=None, named=False):
        return None

    def kb_retry(self):
        return {"inline_keyboard": []}

    def tools_apply(self, key, chat_id, thread, events, **kwargs):
        return 0

    def tools_forget(self, key):
        return None

    def panel_answers_ask(self, cid, payload):
        return "refused", "no chat surface is registered"


def transport():
    """The registered transport (`bridge.py`'s `TelegramTransport`, live) - `common.hooks.transport()`
    itself never returns `None` (its own minimal `_NullTransport` covers the modules, like
    `rigcore.canvas`, that cannot import this one to reach `NullTransport` above). Every one of this
    module's own 14 Telegram edges calls this, never the bridge's globals, from here on."""
    return _hooks.get_transport()


__all__ += ['Transport', 'NullTransport', 'transport', 'rig_thread', 'rig_pair', 'is_rig_place', 'gate_receipt', 'notice_as']
