"""`rigcore.telegram.topicicons` - the icon of a room's topic says the room's state.

A forum topic shows a letter by default. Here the bridge's topic thread sets a custom-emoji icon (`editForumTopic`, `icon_custom_emoji_id`; the name is
not sent, so it stays) from the state the panel already judges - the one state vocabulary of `rigcore.panel.states` (`/api/now`, a row per live room
with `state`), and, for a room the page no longer lists, the panel's `merged` flag (`/api/dash/rooms`). Telegram allows only the icons of
`getForumTopicIconStickers`; that set is fetched once a day and cached, and a state whose emoji is not in it keeps whatever icon the topic has.

ONE table, `ICONS`: icon key -> the emoji to look for, best first (the first one the set has is used). `STATE_ICON` maps the panel's states to a key.
The icon is set only when it CHANGES (the last icon per topic is kept in `topic-icons.json` beside the task registry): no edit on a tick that
changes nothing, `ICON_PASS_LIMIT` edits per pass, a 429 ends the pass and the next waits `retry_after`. Only topics the rig made for a live room
(the binding's `topic_name`, a group chat, not General, not the rig or owner topic); the colour of an icon cannot be changed after creation and is left.

Layer 12, the Telegram package.

An icon comes ONLY from the room's OWN row of `/api/now` (never a sibling attempt's state of the same task); a room with no own row is `merged` when the panel says so,
else its icon is left alone: an absence for a moment (heir hand-over, model switch) changes nothing. A change is DEBOUNCED: it applies when the room's own state
was the same on two consecutive passes (the store keeps the pending state); `merged` and `mergeable` apply at once. Every change appends a line to
`topic-icons-audit.jsonl` beside the store (last `AUDIT_KEEP` lines), so a wrong icon can be traced.

Two kinds of topic. A ROOM topic (a binding the rig made for a live room) takes its icon from the room's own row. A TASK topic (an entry of the task registry,
`rigcore.topics`, key = the task's name; one topic per task, whatever its attempts) takes the task's own state: its row in `/api/now`, which is one per task
(an old attempt is left to the task). The same debounce and audit. The passes go round-robin from where the last stopped, so the per-pass limit never starves a topic.
"""
import os
import time

import requests

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.filestore as _fs
import rigcore.common.mergetruth as _mergetruth
from rigcore import notify as _notify
from rigcore import records as _records
import rigcore.telegram.topicgc as _gc
import rigcore.topics as _registry
import rigcore.telegram.transport as _transport

# icon key -> emoji to look for in the allowed set, best first. The chosen one is the first the set has; none of them: that state leaves the icon alone.
ICONS = {
    "queued": ("\U0001F550", "\u23f3", "\U0001F4E5"),         # clock, hourglass, inbox: waiting its turn
    "working": ("\u26a1", "\U0001F6E0", "\U0001F528"),        # lightning, tools, hammer: the rig is at work
    "owner": ("\u2753", "\U0001F64B"),                           # question mark, raised hand: the owner's turn (a question, a decision); no emoji is shared with another key
    "review": ("\U0001F440", "\U0001F50D", "\U0001F9D0"),     # eyes, magnifier: in review / checking
    "ready": ("\u2705", "\U0001F197", "\U0001F44D"),          # check mark: ready to merge
    "merged": ("\U0001F3C1", "\U0001F3C6", "\U0001F389"),     # chequered flag, trophy: merged, done
    "paused": ("\U0001F4A4", "\U0001F319", "\U0001F634"),     # zzz, moon: paused or parked
    "failed": ("\u2757", "\U0001F525", "\u26d4"),             # exclamation, fire: failed, blocked, given up
}
# the panel's states (`rigcore.panel.states.STATES`) -> icon key. A state not named here keeps the icon the topic has.
STATE_ICON = {"queued": "queued", "waiting": "queued", "working": "working", "deciding": "working", "reviewing": "review",
              "mergeable": "ready", "merged": "merged", "needs": "owner", "gaveup": "failed", "paused": "paused"}

ICON_PASS_LIMIT = 15                                # icon edits per pass
ICON_SWEEP_GAP = 120                                # seconds between passes
STICKER_KEEP = 86400                            # seconds the allowed set is trusted
ICON_RETRY_GAP = 3600                               # seconds before a topic Telegram refused is tried again
STORE_NAME = "topic-icons.json"
AUDIT_NAME = "topic-icons-audit.jsonl"
AUDIT_KEEP = 500                                   # audit lines kept
IMMEDIATE_STATES = ("merged", "mergeable")         # applied on the first pass they are seen

_ICON_DUE = [0.0]
_SET = {"at": 0.0, "icons": {}}                # emoji (no variation selector) -> custom_emoji_id
_ICON_FAILED = {}
_CURSOR = [0]                                      # where the next pass starts in the (sorted) list of topics


def icon_store_path():
    return _config.SNAP_DIR + "/" + STORE_NAME


def audit_path():
    return os.path.join(os.path.dirname(icon_store_path()), AUDIT_NAME)


def _icon_plain(emoji):
    return str(emoji or "").replace("\ufe0f", "")


def allowed_icons(now=None):
    """`{emoji: custom_emoji_id}` of `getForumTopicIconStickers`, cached for `STICKER_KEEP`; {} when Telegram gave none."""
    now = time.time() if now is None else now
    if _SET["icons"] and now - _SET["at"] < STICKER_KEEP:
        return _SET["icons"]
    answer = _transport.tg("getForumTopicIconStickers")
    found = {_icon_plain(s.get("emoji")): str(s.get("custom_emoji_id")) for s in (answer.get("result") or []) if s.get("custom_emoji_id") and s.get("emoji")}
    if found:
        _SET.update(at=now, icons=found)
    return _SET["icons"]


def icon_for(key, allowed):
    """The `custom_emoji_id` for icon `key` from the allowed set, or None when the set has none of its emoji."""
    for emoji in ICONS.get(key, ()):
        if _icon_plain(emoji) in allowed:
            return allowed[_icon_plain(emoji)]
    return None


def icon_panel_json(path, token=True):
    url = _config.PANEL_BASE_URL
    if not url:
        return None
    headers = {}
    if token:
        try:
            with open(_config.PANEL_TOKEN_FILE, encoding="utf-8") as handle:
                headers["X-Panel-Token"] = handle.read().strip()
        except OSError:
            pass
    try:
        got = requests.get(url.rstrip("/") + path, timeout=30, headers=headers)
        return got.json() if got.status_code < 300 else None
    except Exception as error:                                   # noqa: BLE001
        _common.log("topic-icons: the panel gave no %s: %s" % (path, str(error)[:80]))
        return None


def icon_room_states():
    """`(by_cid8, by_task, merged8)`: the panel's state of each live room by the room's first 8 characters, the state of each task by its name (its first, most
    urgent row; what only a TASK topic reads), and the rooms the panel says are merged. None when the panel gave no `/api/now`. A room never takes its task's state."""
    now = icon_panel_json("/api/now")
    if not isinstance(now, dict):
        return None
    by_cid, by_task = {}, {}
    for row in now.get("rooms") or []:
        if not isinstance(row, dict) or row.get("review_of") or not row.get("cid"):
            continue
        by_cid[str(row["cid"])[:8]] = row.get("state")
        if row.get("task"):
            by_task.setdefault(str(row["task"]), row.get("state"))
    merged = set()
    rooms = icon_panel_json("/api/dash/rooms")
    for row in ((rooms or {}).get("rows") or []) if isinstance(rooms, dict) else []:
        if isinstance(row, dict) and _mergetruth.tags_merged(row) and row.get("cid"):
            merged.add(str(row["cid"])[:8])
    return by_cid, by_task, merged


def icon_state_of(cid, states):
    """`(state, source)` for the room `cid`: its OWN row ("own row"), else "merged" when the panel says so, else `(None, None)` - no task fallback."""
    by_cid, _by_task, merged = states
    got = by_cid.get(str(cid)[:8])
    if got is not None:
        return got, "own row"
    if str(cid)[:8] in merged:
        return "merged", "merged"
    return None, None


def icon_task_state_of(task, states):
    """`(state, "task row")` for a TASK topic: the task's own state in `/api/now`, else `(None, None)`."""
    got = states[1].get(str(task))
    return (got, "task row") if got is not None else (None, None)


def icon_audit(key, cid, old, new, state, source, allowed, stamp, kind="room"):
    """One line per icon change in `topic-icons-audit.jsonl` (rotated to `AUDIT_KEEP`); never raises. A room row carries `cid8`, a task row `task` (the task name)."""
    names = {v: k for k, v in allowed.items()}
    try:
        _fs.append_jsonl(audit_path(), {"at": stamp, "topic": key, ("cid8" if kind == "room" else "task"): str(cid)[:8] if kind == "room" else str(cid), "from": names.get(old, old), "to": names.get(new, new),
                                        "state": state, "source": source}, keep=AUDIT_KEEP)
    except Exception as error:                                   # noqa: BLE001
        _common.log("topic-icons: the audit line was not written: %s" % str(error)[:80])


def icon_targets(live_ids, keep):
    """`[(key, chat, thread, cid)]`: the topics the rig made for a LIVE room (`topicgc.orphans`' own filter, inverted)."""
    out = []
    for key, binding in _records.binding_rows():
        chat, _, thread = str(key).partition(":")
        cid = str((binding or {}).get("conversation_id") or "")
        pair = _gc._pair_of({"chat": chat, "thread": thread})
        if not cid or not pair or pair[1] == _gc.GENERAL or not str(chat).startswith("-") or not (binding or {}).get("topic_name"):
            continue
        if pair in keep or _gc._gc_norm(cid) not in live_ids:
            continue
        out.append((key, pair[0], pair[1], cid))
    return out


def icon_task_targets(keep):
    """`[(key, chat, thread, task)]`: the topics of the task registry (`rigcore.topics`) - a forum topic the rig made for a task, not the rig topic nor a `room:` key."""
    out = []
    for task, entry in sorted(_registry.registry_load().items()):
        pair = _gc._pair_of(entry) if isinstance(entry, dict) else None
        if not pair or task == _registry.RIG_KEY or str(task).startswith("room:") or pair[1] == _gc.GENERAL or not str(pair[0]).startswith("-") or pair in keep:
            continue
        out.append(("%s:%s" % pair, pair[0], pair[1], str(task)))
    return out


def icon_work(live_ids, keep):
    """`[(key, chat, thread, ident, kind)]` in a fixed order: the task topics, then the room topics no task topic already is."""
    work = [(key, chat, thread, task, "task") for key, chat, thread, task in icon_task_targets(keep)]
    taken = {item[0] for item in work}
    work += [(key, chat, thread, cid, "room") for key, chat, thread, cid in icon_targets(live_ids, keep) if "%s:%s" % (chat, thread) not in taken]
    return sorted(work, key=lambda item: (item[0], item[4]))


def icon_sweep(limit=ICON_PASS_LIMIT, now=None):
    """One pass: `{"set": n, "same": n, "skipped": n, "limited": retry_after or 0}`. Nothing without the panel's states, the allowed set, or while Telegram is off."""
    done = {"set": 0, "same": 0, "skipped": 0, "limited": 0}
    if _notify.telegram_off():
        return done
    states = icon_room_states()
    allowed = allowed_icons(now)
    if states is None or not allowed:
        return done
    try:
        live_ids = {_gc._gc_norm(room.get("id")) for room in _canvas.conversations(None)}
    except Exception as error:                                   # noqa: BLE001
        _common.log("topic-icons: the canvas list cannot be read, no pass: %s" % str(error)[:100])
        return done
    store = _fs.read_status(icon_store_path(), {}, dict)[0]
    before = dict(store)
    stamp = time.time() if now is None else now
    work = icon_work(live_ids, _gc.protected_pairs())
    start = _CURSOR[0] % len(work) if work else 0
    broke = False
    for visited, (key, chat, thread, cid, kind) in enumerate(work[start:] + work[:start]):
        if done["set"] >= limit:
            _CURSOR[0], broke = start + visited, True            # the next pass goes on from here: no topic is starved
            break
        state, source = icon_state_of(cid, states) if kind == "room" else icon_task_state_of(cid, states)
        icon = icon_for(STATE_ICON.get(state), allowed)
        if icon is None:
            done["skipped"] += 1                                 # no own row, or no emoji of it in the set: the topic keeps its icon
            continue
        entry = store.get(key) or {}
        if entry.get("icon") == icon or stamp - _ICON_FAILED.get(key, 0) < ICON_RETRY_GAP:
            if entry.get("pending"):
                store[key] = {k: v for k, v in entry.items() if k != "pending"}
            done["same"] += 1
            continue
        wrong_failed = entry.get("icon") and entry.get("icon") == icon_for("failed", allowed) and source in ("own row", "task row") and state != "gaveup"
        if state not in IMMEDIATE_STATES and not wrong_failed and entry.get("pending") != state:
            store[key] = dict(entry, pending=state)              # first sight of this state: wait for the next pass
            done["pending"] = done.get("pending", 0) + 1
            continue
        answer = _transport.tg("editForumTopic", quiet=("TOPIC_NOT_MODIFIED", "not modified"), chat_id=chat, thread=thread, icon_custom_emoji_id=icon)
        text = str(answer.get("description") or "")
        if answer.get("error_code") == 429:
            done["limited"] = _gc._gc_retry_after(answer)
            _CURSOR[0], broke = start + visited, True            # this topic first on the next pass
            break
        if answer.get("ok") or "not modified" in text.lower():
            store[key] = {"icon": icon, "at": stamp, "state": state}
            icon_audit(key, cid, entry.get("icon"), icon, state, source, allowed, stamp, kind)
            done["set"] += 1
            continue
        _ICON_FAILED[key] = stamp
        if _notify.DEAD_TOPIC.search(text):
            store.pop(key, None)
        _common.log("topic-icons: %s:%s refused: %s" % (chat, thread, text[:100]))
    if not broke:
        _CURSOR[0] = 0
    if store != before:
        _fs.update_json(icon_store_path(), lambda current: (current.clear(), current.update(store)) and None, default={}, want=dict)
    return done


def icon_tick():
    """The bridge's `loop.topic_loop` thread: a pass every `ICON_SWEEP_GAP` seconds, later after a 429."""
    now = time.time()
    if now < _ICON_DUE[0]:
        return None
    _ICON_DUE[0] = now + ICON_SWEEP_GAP
    done = icon_sweep()
    if done["limited"]:
        _ICON_DUE[0] = now + done["limited"] + 1
    return done


__all__ = ['ICONS', 'ICON_PASS_LIMIT', 'STATE_ICON', 'AUDIT_KEEP', 'allowed_icons', 'audit_path', 'icon_for', 'icon_room_states', 'icon_audit', 'icon_state_of', 'icon_task_state_of', 'icon_task_targets', 'icon_work', 'icon_sweep', 'icon_targets', 'icon_tick']
