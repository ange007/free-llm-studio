"""`rigcore.telegram.media` - files and pictures between the agent and the chat.

Out: the screenshots that appeared in an agent's observations (`relay_screenshots`, once each, a few per task) and whatever the
agent left in its outbox, each file into its task's topic or - unclaimed - the rig topic (`drain_outbox`, `outbox_caption`). In: a
file or voice note the person sent (`save_incoming`, `transcribe`). `browser_shot` is the `/shot` command's one browser session.

Layer 12, the Telegram package.
"""
import os
import re
import time
from datetime import datetime

import requests

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.filestore as _fs
import rigcore.common.state as _state
from rigcore import gateway as _gateway
from rigcore import notify as _notify
from rigcore import records as _records
from rigcore import room as _room
import rigcore.telegram.transport as _transport


OUTBOX = "/canvas/outbox"

INBOX = "/canvas/inbox"

_SHOT_TIMES = {}                             # binding key -> [timestamps]

SHOTS_PER_MINUTE = 3

SHOT_MIN_BYTES = 2048


def _image_payloads(observation):
    """Base64 images inside an observation, whatever shape the tool used to put them there."""
    found = []

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in ("data", "image", "image_data") and isinstance(value, str) and len(value) > 500:
                    found.append(value)
                elif key in ("image_url", "url") and isinstance(value, str) and value.startswith("data:image"):
                    found.append(value.split(",", 1)[-1])
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(observation)
    return found


def shot_seen_persist(cid):
    """Hashes of screenshots already sent for this conversation, kept in state across restarts."""
    with _state.LOCK:
        store = _state.STATE.setdefault("screenshots_sent", {})
        return store.setdefault(str(cid), {})


def shot_remember(cid, digest):
    with _state.LOCK:
        store = _state.STATE.setdefault("screenshots_sent", {})
        row = store.setdefault(str(cid), {})
        row[digest] = True
        if len(row) > 200:
            for key in list(row)[:-200]:
                row.pop(key, None)
        _state.save_state(_state.STATE)


def relay_screenshots(key, cid, chat_id, thread, evs):
    """Send images that appeared in these events, once each and not too many at a time."""
    import base64
    import hashlib

    # The list of what has already been sent lives in the state, not only in the process's memory: otherwise
    # every restart of the bridge turned the same snapshots into fresh spam.
    seen = shot_seen_persist(cid)
    # A budget per task, not per minute: snapshots arrive in a batch during one check, not in an even stream.
    # We count from the user's last message, and the next message resets the count.
    asked_at = ""
    try:
        asked_at = _room.last_user_stamp(cid) or ""
    except Exception:                                        # noqa: BLE001
        asked_at = ""
    budget_row = _records._stage(key).get("shot_budget") or ""
    stamp, used = (budget_row.split("|") + ["0"])[:2] if budget_row else ("", "0")
    if stamp != asked_at:
        stamp, used = asked_at, "0"
    used = int(used or 0)
    if used >= _config.SHOTS_PER_TASK:
        if used == _config.SHOTS_PER_TASK:
            _records._set_stage(key, shot_budget="%s|%d" % (asked_at, used + 1))
            _notify.say2(chat_id, thread,
                 _i18n.t("tg.media.shots_budget", n=_config.SHOTS_PER_TASK))
        return 0
    times = _SHOT_TIMES.setdefault(key, [])
    now = time.time()
    times[:] = [t for t in times if now - t < 60]
    sent = 0
    for event in evs or []:
        if str(event.get("kind")) != "ObservationEvent":
            continue
        for payload in _image_payloads(event.get("observation") or {}):
            if len(times) >= SHOTS_PER_MINUTE:
                return sent
            try:
                blob = base64.b64decode(payload, validate=False)
            except Exception:                                # noqa: BLE001
                continue
            if len(blob) < SHOT_MIN_BYTES:
                continue                                     # an empty or single-colour frame
            digest = hashlib.sha1(blob).hexdigest()
            if digest in seen:
                continue
            shot_remember(cid, digest)
            caption = "🖼 %s" % (event.get("tool_name") or _i18n.t("tg.media.shot_default_name"))
            if _transport.send_photo(chat_id, payload, caption, thread):
                times.append(now)
                sent += 1
                used += 1
                _records._set_stage(key, shot_budget="%s|%d" % (asked_at, used))
                if used >= _config.SHOTS_PER_TASK:
                    return sent
    return sent


def outbox_has_files():
    """Cheap check before any Telegram call: is there anything to send at all?"""
    try:
        for name in os.listdir(OUTBOX):
            if name != "sent" and not name.startswith(".") and os.path.isfile(os.path.join(OUTBOX, name)):
                return True
    except OSError:
        return False
    return False


def outbox_caption(name):
    """One line about what this file is and whom it is from.

    Files used to arrive as bare documents: no task name, no reason, no what to do with them. A file without
    that line is work shifted onto whoever received it.
    """
    low = name.lower()
    kind = _i18n.t("tg.media.kind_file")
    if low.endswith((".diff", ".patch")):
        kind = _i18n.t("tg.media.kind_diff")
    elif low.endswith((".png", ".jpg", ".jpeg", ".webp")):
        kind = _i18n.t("tg.media.kind_screenshot")
    elif low.endswith((".md", ".txt")):
        kind = _i18n.t("tg.media.kind_text")
    elif low.endswith((".log", ".json", ".yml", ".yaml")):
        kind = _i18n.t("tg.media.kind_log")
    who = ""
    try:
        for _cid, row in _records.iter_goals():
            if row.get("review_of"):
                continue
            title = str(row.get("title") or "").strip()
            if title:
                who = title[:60]
    except Exception:                                            # noqa: BLE001
        pass
    tail = _i18n.t("tg.media.from_task", who=who) if who else ""
    return "%s: %s%s" % (kind, name, tail)


# Appended to a file that arrived without an owner, so the next one arrives with one.
def unclaimed_hint():
    """The text appended to a file that arrived without an owner, in the language in effect when it is sent."""
    return _i18n.t("tg.media.unclaimed_hint")


def __getattr__(name):
    # `UNCLAIMED_HINT` stays an attribute (pinned bridge global) but is read per access, so a `/lang` change applies at once.
    if name == "UNCLAIMED_HINT":
        return unclaimed_hint()
    raise AttributeError(name)


def drain_outbox():
    """Send whatever the agent left in its outbox, once each: `outbox/<id8>/file` into its task's topic, a file nobody
    claimed into the rig topic (never a task's - it could be about any of them - and never a forum's General).

    A file is the natural way to hand over a screenshot, a diff or a log: describing it costs more words than it saves,
    and the user cannot open something that only exists inside the agent's sandbox.
    """
    sent_dir = os.path.join(OUTBOX, "sent")
    try:
        names = sorted(os.listdir(OUTBOX))
    except OSError:
        return 0
    moved = 0
    # First the directories named after a conversation: `outbox/<id8>/file` goes into that task's topic. The
    # directory is shared by everyone, so the author has to be in the path — otherwise it is guesswork, and with
    # two tasks guesswork is bound to be wrong. That is how one task's diff arrived in another's topic.
    for name in names:
        if name in ("sent",) or name.startswith("."):
            continue
        folder = os.path.join(OUTBOX, name)
        if not os.path.isdir(folder):
            continue
        owners = list(_records.goal_ids(prefix=name[:8]))
        owner = owners[-1] if owners else None
        if not owner:
            _common.log("outbox:", "folder %s is not bound to anything - leaving it" % name)
            continue
        where_chat, where_thread = _notify.conv_target(owner)
        if not where_chat:
            continue
        for fname in sorted(os.listdir(folder)):
            path = os.path.join(folder, fname)
            if not os.path.isfile(path):
                continue
            try:
                if os.path.getsize(path) == 0:
                    os.remove(path)
                    _common.log("outbox:", "%s/%s is empty - not sending" % (name, fname))
                    continue
            except OSError:
                pass
            caption = outbox_caption(fname)
            if _transport.send_file_to_chat(where_chat, path, caption, where_thread):
                try:
                    _fs.move(path, os.path.join(sent_dir, name), fname)
                except OSError as e:
                    _common.log("outbox move:", str(e)[:120])
                moved += 1
    for name in names:
        if name == "sent" or name.startswith("."):
            continue
        path = os.path.join(OUTBOX, name)
        if not os.path.isfile(path):
            continue
        # Telegram will not take an empty file ("file must be non-empty"), and the retries gave twenty refusals
        # a minute. We move it aside once.
        try:
            if os.path.getsize(path) == 0:
                _fs.move(path, sent_dir, name)
                _common.log("outbox:", "%s is empty - not sending" % name)
                continue
        except OSError:
            pass
        # Nobody claimed this file: it sits at the root of a directory every task shares, so there is no
        # honest way to say which task produced it. It goes to the rig topic instead of a task's
        # thread - a screenshot from vicus in the pie-js topic (2026-09-07) is worse than a screenshot
        # with no topic, because the first one is read as evidence about the wrong work.
        rig_chat, rig_topic_id = _notify.gate_destination()
        if rig_chat and _transport.send_file_to_chat(rig_chat, path, outbox_caption(name) + unclaimed_hint(), rig_topic_id):
            try:
                _fs.move(path, sent_dir, name)
            except OSError as e:
                _common.log("outbox move:", str(e)[:120])
            moved += 1
    return moved


def save_incoming(name, blob):
    """Put a file the user sent where the agent can open it, and return the path the agent will see."""
    try:
        os.makedirs(INBOX, exist_ok=True)
    except OSError as e:
        _common.log("inbox:", str(e)[:120])
        return None
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", name or "file")[-80:]
    stamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(INBOX, "%s-%s" % (stamp, safe))
    try:
        _fs.atomic_write(path, blob)
    except OSError as e:
        _common.log("inbox write:", str(e)[:120])
        return None
    return "/home/openhands/.openhands/inbox/%s" % os.path.basename(path)


def browser_shot(url, wait_ms=1200):
    """Navigate and screenshot in one MCP session, and bring back what the console said.

    One session for both calls: with `--isolated` a second session is a second browser, and the screenshot would be of a
    blank page — which is exactly what this returned before, 5672 bytes for every URL.
    """
    session = _canvas.McpSession(_config.PLAYWRIGHT_MCP)
    session.call("browser_navigate", {"url": url})
    try:
        session.call("browser_wait_for", {"time": max(0.2, wait_ms / 1000.0)})
    except Exception:                                        # noqa: BLE001 — the wait is optional
        pass
    res = session.call("browser_take_screenshot", {"type": "png"})
    shot = ""
    for c in (res.get("content") or []):
        if isinstance(c, dict) and c.get("type") == "image" and c.get("data"):
            shot = c["data"]
            break
    errors = ""
    try:
        console = session.call("browser_console_messages", {})
        errors = " ".join(str((c or {}).get("text") or "") for c in (console.get("content") or []))[:1500]
    except Exception:                                        # noqa: BLE001
        errors = ""
    return shot, errors


def transcribe(name, blob):
    """Speech to text through LiteLLM. Groq's whisper is free, so dictate freely."""
    if not _config.LITELLM_KEY:
        raise RuntimeError(_i18n.t("tg.media.no_litellm_key"))
    files = {"file": (name or "voice.ogg", blob, "application/octet-stream")}
    r = requests.post(_config.LITELLM_URL + "/v1/audio/transcriptions",
                      headers=dict({"Authorization": "Bearer " + _config.LITELLM_KEY},
                                   # This is the bridge speaking for itself, not for a room: a voice
                                   # note is nobody's task. It is also the bridge's only direct call
                                   # that writes a spend row - `/spend/logs` and `/model/info` are
                                   # management reads and write none.
                                   **_gateway.spend_metadata("bridge", task="transcribe")),
                      data={"model": _config.TRANSCRIBE_MODEL}, files=files, timeout=120)
    if not r.ok:
        raise RuntimeError(_i18n.t("tg.media.transcribe_failed", status=r.status_code, body=r.text[:200]))
    return (r.json() or {}).get("text", "").strip()


__all__ = ['INBOX', 'OUTBOX', 'SHOTS_PER_MINUTE', 'SHOT_MIN_BYTES', '_SHOT_TIMES', '_image_payloads', 'browser_shot', 'drain_outbox', 'outbox_caption', 'outbox_has_files', 'relay_screenshots', 'save_incoming', 'shot_remember', 'shot_seen_persist', 'transcribe', 'UNCLAIMED_HINT', 'unclaimed_hint']
