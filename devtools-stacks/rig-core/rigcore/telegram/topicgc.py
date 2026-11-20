"""`rigcore.telegram.topicgc` - the Telegram topic of a room the rig deleted goes with it.

`room-superseded-close` (room-gc) deletes ended rooms on the devtools host; the topics and their bindings live in the bridge, which is
the one writer of its state, so the topics are removed here, in the bridge's own thread (`loop.topic_loop`), by what the canvas says: a binding whose
conversation the canvas no longer has is an orphan, and its topic is deleted (`deleteForumTopic`; closed instead when the bot lacks the
right; the binding and the registry/cards entries are dropped either way). One rule covers a room deleted a minute ago and one deleted
a month ago (the first sweep after this shipped finds that backlog, `GC_PASS_LIMIT` topics per pass).

A room the bridge sees gone (`room.conversation_gone`) releases its binding at once, so it first queues the topic (`topics.grave_add`,
`topic-gc-pending.json`); the pass takes those too, and the orphan bindings of a room that went while the bridge was down.

Only topics the rig made for a room are touched: the binding carries the label `create_topic`/`rename_topic` give a topic of the rig's
own (`topic_name`), has a conversation, sits in a group chat (a thread other than General). Never: the rig topic, the owner's
`notify_chat` topic, a topic that another live room still speaks in (its binding, its card, or its task's registry entry - one topic per
task, so a deleted attempt does not take the topic its heir or reviewer uses), a conversation the canvas still lists, or one it did not
answer a clean 404 for. A Telegram 429 ends the pass and the next one waits `retry_after`. One line per topic in `topic-gc.jsonl` (the
bridge's actions log: the daily summary counts the `deleted` ones); no notice.

Layer 12, the Telegram package.
"""
import time

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.filestore as _fs
import rigcore.common.settings as _settings
import rigcore.common.text as _text
from rigcore import notify as _notify
from rigcore import records as _records
import rigcore.topics as _registry
import rigcore.telegram.topics as _topics
import rigcore.telegram.transport as _transport

GC_PASS_LIMIT = 20                                # topics acted on per pass: a backlog is taken in steps, not in one burst at Telegram
GC_SWEEP_GAP = 600                                # seconds between passes of the bridge's tick
GC_RETRY_GAP = 3600                               # seconds before a topic that could be neither deleted nor closed is tried again
LOG_NAME = "topic-gc.jsonl"
GC_LOG_KEEP = 5000
WHY = "room-gc"
GENERAL = 1                                    # a forum's General topic id

_GC_DUE = [0.0]
_GC_IDLE = {}                                  # binding key -> when a binding with no conversation was first seen
GC_IDLE_GRACE = 600                            # seconds such a binding stands before its topic goes: a topic is made a moment before it is bound
_GC_FAILED = {}                                # binding key -> when it could be neither deleted nor closed


def gc_log_path():
    return _config.SNAP_DIR + "/" + LOG_NAME


def _gc_norm(cid):
    return str(cid or "").replace("-", "").strip().lower()


def _pair_of(item):
    try:
        chat, thread = int(item["chat"]), int(item["thread"])
    except (KeyError, TypeError, ValueError):
        return None
    return (chat, thread) if thread else None


def protected_pairs():
    """`{(chat, thread)}` that is never deleted: the rig topic and the owner's notify topic."""
    out = set()
    try:
        rig = _notify.rig_pair()
    except Exception:                                            # noqa: BLE001
        rig = None
    if rig:
        out.add((int(rig[0]), int(rig[1])))
    chat, _, thread = str(_settings.get("notify_chat") or "").strip().partition(":")
    if chat.lstrip("-").isdigit() and thread.lstrip("-").isdigit():
        out.add((int(chat), int(thread)))
    return out


def room_pairs(cid, registry):
    """`{(chat, thread)}` the room `cid` speaks in: its bindings, its card, and its task's registry topic with the aliases."""
    out = set()
    for key, _binding in _records.bindings_matching(cid):
        chat, thread = _text.split_bkey(key)
        pair = _pair_of({"chat": chat, "thread": thread})
        if pair:
            out.add(pair)
    card = _records.card_topic(cid)
    if card:
        out.add((int(card["chat"]), int(card["thread"])))
    _root, task = _records.task_key(cid)
    entry = registry.get(task) if task else None
    if isinstance(entry, dict):
        for item in [entry] + list(entry.get("aliases") or []):
            pair = _pair_of(item) if isinstance(item, dict) else None
            if pair:
                out.add(pair)
    return out


def live_pairs(live_ids, registry):
    """Every topic a live room speaks in (reviewers and sub-agents resolve to their task's topic like the rest)."""
    out = set()
    for cid in live_ids:
        out |= room_pairs(cid, registry)
    return out


def gc_orphans(live_ids, live, keep):
    """`[(binding key, chat, thread, cid)]`: the bindings of topics the rig made for a room the canvas no longer lists (`live_ids`, normalised ids),
    and the topics bound to no conversation that stood `GC_IDLE_GRACE` seconds, leaving out what is `live` (a live room's topics) or in `keep` (never touched) and a topic that failed lately."""
    now, out = time.time(), []
    for key, binding in _records.binding_rows():
        chat, thread = _text.split_bkey(key)
        cid = str((binding or {}).get("conversation_id") or "")
        pair = _pair_of({"chat": chat, "thread": thread})
        if not pair or pair[1] == GENERAL or str(chat).lstrip("-") == str(chat):
            continue                                             # no topic, General, or a private chat
        if not (binding or {}).get("topic_name"):
            continue                                             # not made by the rig: a person's own topic bound by hand
        if pair in keep or pair in live or (cid and _gc_norm(cid) in live_ids):
            continue
        if not cid:                                              # a topic of the rig's own bound to no conversation (what was left when its room went)
            if _gc_norm((binding or {}).get("prev_conversation_id")) in live_ids or now - _GC_IDLE.setdefault(key, now) < GC_IDLE_GRACE:
                continue
        if now - _GC_FAILED.get(key, 0) < GC_RETRY_GAP:
            continue
        out.append((key, pair[0], pair[1], cid))
    return out


def gc_graves(live_ids, live, keep):
    """`[(key, chat, thread, cid)]` queued by `room.conversation_gone` (`topics.grave_add`), the same exclusions as `gc_orphans`."""
    now, out = time.time(), []
    for key, item in list(_registry.grave_load().items()):
        pair = _pair_of(item) if isinstance(item, dict) else None
        cid = str((item or {}).get("cid") or "")
        if not pair or pair[1] == GENERAL or pair in keep or pair in live or _gc_norm(cid) in live_ids:
            if pair and (pair in live or _gc_norm(cid) in live_ids):
                _registry.grave_drop(*pair)                          # a live room speaks there after all: forget the queue entry, never the topic
            continue
        if now - _GC_FAILED.get(key, 0) < GC_RETRY_GAP:
            continue
        out.append((key, pair[0], pair[1], cid))
    return out


def canvas_says_gone(cid):
    """True only on a clean 404 for the conversation: an error of any other kind is "unknown", never "gone"."""
    try:
        _canvas.oh_get("/conversations/" + str(cid))
    except RuntimeError as error:
        return "-> 404" in str(error)
    except Exception:                                            # noqa: BLE001
        return False
    return False


def _gc_retry_after(answer):
    try:
        return float(((answer or {}).get("parameters") or {}).get("retry_after") or 30)
    except (TypeError, ValueError):
        return 30.0


def _drop(chat, thread):
    """Forget the topic: the binding (tombstoned), the registry entry and the cards that name it."""
    _topics.unbind(chat, thread)
    _records.topic_forget(chat, thread)
    _notify.TOPIC_ALIVE_CACHE.pop((str(chat), int(thread)), None)


def gc_remove_topic(chat, thread):
    """`(result, answer)`: `deleted`, `closed` (no right to delete), `gone` (Telegram has no such topic), `limited` (a 429; `answer` has the
    `retry_after`) or `failed`. The caller drops the binding for the first three."""
    answer = _transport.tg("deleteForumTopic", quiet=("not found", "TOPIC"), chat_id=chat, thread=thread)
    if answer.get("ok"):
        return "deleted", answer
    if answer.get("error_code") == 429:
        return "limited", answer
    if _notify.DEAD_TOPIC.search(str(answer.get("description") or "")):
        return "gone", answer
    closing = _transport.tg("closeForumTopic", quiet=("TOPIC_NOT_MODIFIED", "not modified"), chat_id=chat, thread=thread)
    if closing.get("ok") or "not modified" in str(closing.get("description") or "").lower():
        return "closed", closing
    if closing.get("error_code") == 429:
        return "limited", closing
    if _notify.DEAD_TOPIC.search(str(closing.get("description") or "")):
        return "gone", closing
    return "failed", closing


def gc_sweep(limit=GC_PASS_LIMIT, now=None):
    """One pass. `{"deleted": n, "closed": n, "gone": n, "failed": n, "limited": retry_after or 0}`; nothing at all when the canvas list cannot be
    read, or Telegram is off."""
    done = {"deleted": 0, "closed": 0, "gone": 0, "failed": 0, "limited": 0}
    if _notify.telegram_off():
        return done
    try:
        live_raw = [str(room.get("id") or "") for room in _canvas.conversations(None)]
    except Exception as error:                                   # noqa: BLE001 - no list, nothing proven: nothing is deleted
        _common.log("topic-gc: the canvas list cannot be read, no pass: %s" % str(error)[:100])
        return done
    registry = _registry.registry_load()
    live_ids = {_gc_norm(cid) for cid in live_raw if cid}
    live = live_pairs([cid for cid in live_raw if cid], registry)          # the records are keyed by the id as the canvas spells it
    acted, asked = 0, 0
    keep = protected_pairs()
    for key, chat, thread, cid in gc_orphans(live_ids, live, keep) + gc_graves(live_ids, live, keep):
        if acted >= limit or asked >= limit * 3:
            break
        asked += 1
        if cid and not canvas_says_gone(cid):
            continue
        result, answer = gc_remove_topic(chat, thread)
        if result == "limited":
            done["limited"] = _gc_retry_after(answer)
            break
        acted += 1
        if result == "failed":
            _GC_FAILED[key] = time.time() if now is None else now
            done["failed"] += 1
            _common.log("topic-gc: %s:%s of room %s could be neither deleted nor closed: %s" % (chat, thread, cid[:8], str(answer.get("description") or "")[:100]))
            continue
        _drop(chat, thread)
        _registry.grave_drop(chat, thread)
        done[result] += 1
        _fs.append_jsonl(gc_log_path(), {"at": time.time() if now is None else now, "chat": chat, "thread": thread, "cid": cid[:8],
                                      "result": result, "why": WHY}, keep=GC_LOG_KEEP)
        _common.log("topic-gc: %s topic %s:%s of room %s" % (result, chat, thread, cid[:8]))
    return done


def gc_tick():
    """The bridge's `loop.topic_loop` thread: a pass every `GC_SWEEP_GAP` seconds, later after a 429."""
    now = time.time()
    if now < _GC_DUE[0]:
        return None
    _GC_DUE[0] = now + GC_SWEEP_GAP
    done = gc_sweep()
    if done["limited"]:
        _GC_DUE[0] = now + done["limited"] + 1
    return done


__all__ = ['LOG_NAME', 'gc_graves', 'GC_PASS_LIMIT', 'WHY', 'canvas_says_gone', 'live_pairs', 'gc_log_path', 'gc_orphans', 'protected_pairs', 'gc_remove_topic', 'room_pairs', 'gc_sweep', 'gc_tick']
