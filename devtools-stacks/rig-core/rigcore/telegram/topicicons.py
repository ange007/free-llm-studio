"""`rigcore.telegram.topicicons` - the icon of a room's topic says the room's state.

A forum topic shows a letter by default. Here the bridge's slow tick sets a custom-emoji icon (`editForumTopic`, `icon_custom_emoji_id`; the name is
not sent, so it stays) from the state the panel already judges - the one state vocabulary of `rigcore.panel.states` (`/api/now`, a row per live room
with `state`), and, for a room the page no longer lists, the panel's `merged` flag (`/api/dash/rooms`). Telegram allows only the icons of
`getForumTopicIconStickers`; that set is fetched once a day and cached, and a state whose emoji is not in it keeps whatever icon the topic has.

ONE table, `ICONS`: icon key -> the emoji to look for, best first (the first one the set has is used). `STATE_ICON` maps the panel's states to a key.
The icon is set only when it CHANGES (the last icon per topic is kept in `topic-icons.json` beside the task registry): no edit on a tick that
changes nothing, `ICON_PASS_LIMIT` edits per pass, a 429 ends the pass and the next waits `retry_after`. Only topics the rig made for a live room
(the binding's `topic_name`, a group chat, not General, not the rig or owner topic); the colour of an icon cannot be changed after creation and is left.

Layer 12, the Telegram package.
"""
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
import rigcore.telegram.transport as _transport

# icon key -> emoji to look for in the allowed set, best first. The chosen one is the first the set has; none of them: that state leaves the icon alone.
ICONS = {
    "queued": ("\U0001F550", "\u23f3", "\U0001F4E5"),         # clock, hourglass, inbox: waiting its turn
    "working": ("\u26a1", "\U0001F6E0", "\U0001F528"),        # lightning, tools, hammer: the rig is at work
    "owner": ("\u2753", "\U0001F64B", "\u2757"),              # question mark, raised hand: the owner's turn (a question, a decision)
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

_ICON_DUE = [0.0]
_SET = {"at": 0.0, "icons": {}}                # emoji (no variation selector) -> custom_emoji_id
_ICON_FAILED = {}


def icon_store_path():
    return _config.SNAP_DIR + "/" + STORE_NAME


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
    """`(by_cid8, by_task, merged8)`: the panel's state of each live room by the room's first 8 characters, the state of each task
    (the first, most urgent row: `/api/now` sorts needs first), and the rooms the panel says are merged. None when the panel gave no `/api/now`."""
    now = icon_panel_json("/api/now")
    if not isinstance(now, dict):
        return None
    by_cid, by_task = {}, {}
    for row in now.get("rooms") or []:
        if not isinstance(row, dict) or row.get("review_of") or not row.get("cid"):
            continue
        by_cid[str(row["cid"])[:8]] = row.get("state")
        if row.get("task"):
            by_task.setdefault((str(row.get("project") or ""), str(row["task"])), row.get("state"))
    merged = set()
    rooms = icon_panel_json("/api/dash/rooms")
    for row in ((rooms or {}).get("rows") or []) if isinstance(rooms, dict) else []:
        if isinstance(row, dict) and _mergetruth.tags_merged(row) and row.get("cid"):
            merged.add(str(row["cid"])[:8])
    return by_cid, by_task, merged


def icon_state_of(cid, states):
    """The panel's state word for the room `cid` (a binding's conversation), or None: its own row, else its task's, else merged."""
    by_cid, by_task, merged = states
    got = by_cid.get(str(cid)[:8])
    if got is None:
        row = _records.recall_goal(str(cid)) or {}
        got = by_task.get((str(row.get("project") or row.get("projects") or ""), str(row.get("task") or ""))) if row.get("task") else None
    if got is None and str(cid)[:8] in merged:
        got = "merged"
    return got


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
    for key, chat, thread, cid in icon_targets(live_ids, _gc.protected_pairs()):
        if done["set"] >= limit:
            break
        icon = icon_for(STATE_ICON.get(icon_state_of(cid, states)), allowed)
        if icon is None:
            done["skipped"] += 1                                 # no state, or no emoji of it in the set: the topic keeps its icon
            continue
        if (store.get(key) or {}).get("icon") == icon or stamp - _ICON_FAILED.get(key, 0) < ICON_RETRY_GAP:
            done["same"] += 1
            continue
        answer = _transport.tg("editForumTopic", quiet=("TOPIC_NOT_MODIFIED", "not modified"), chat_id=chat, thread=thread, icon_custom_emoji_id=icon)
        text = str(answer.get("description") or "")
        if answer.get("error_code") == 429:
            done["limited"] = _gc._gc_retry_after(answer)
            break
        if answer.get("ok") or "not modified" in text.lower():
            store[key] = {"icon": icon, "at": stamp}
            done["set"] += 1
            continue
        _ICON_FAILED[key] = stamp
        if _notify.DEAD_TOPIC.search(text):
            store.pop(key, None)
        _common.log("topic-icons: %s:%s refused: %s" % (chat, thread, text[:100]))
    if store != before:
        _fs.update_json(icon_store_path(), lambda current: (current.clear(), current.update(store)) and None, default={}, want=dict)
    return done


def icon_tick():
    """The bridge's slow tick (`poller.announce_orphans`): a pass every `ICON_SWEEP_GAP` seconds, later after a 429."""
    now = time.time()
    if now < _ICON_DUE[0]:
        return None
    _ICON_DUE[0] = now + ICON_SWEEP_GAP
    done = icon_sweep()
    if done["limited"]:
        _ICON_DUE[0] = now + done["limited"] + 1
    return done


__all__ = ['ICONS', 'ICON_PASS_LIMIT', 'STATE_ICON', 'allowed_icons', 'icon_for', 'icon_room_states', 'icon_state_of', 'icon_sweep', 'icon_targets', 'icon_tick']
