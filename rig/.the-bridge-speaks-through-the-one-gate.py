#!/usr/bin/env python3
"""The bridge's owner-facing messages obey the panel's switches, quiet hours and destination.

THE MEASUREMENT (2026-09-24, devtools LXC 109, bridge.py c0fd75ea; relayed by the coordinator, counts only)

  * The panel's settings.json has quiet_hours on and category switches set, yet review cards kept arriving
    at night: the bridge sends its cards, the notes under them, room nudges and merge outcomes straight
    through its own `tg()` -> sendMessage. None of rig-notify's gating (category, quiet hours, one
    destination) reached it, and the bridge's container cannot even see /var/lib/review-server.
  * Cards for panel-dispatched rooms landed in the group's General: such a room is bound to no topic, so
    `conv_target()` fell back to `main_chat(), None` - the group root.

WHAT THIS ADDS (self-contained hunks; each anchor must occur exactly once or nothing is written)

  * A gate in `tg()`, before anything is sent. Only sendMessage/sendPhoto/sendDocument, and only from the
    code that speaks TO the owner - found on the call stack (send_card, card_note, say_verdict, ask_merge,
    the nudges, report_finished, budget_watch, ... and anything goal-watch.py sends). Replies to the owner's
    own command or button (the telegram_loop thread) are never gated. The room's own conversation relay is
    not a notice: it is never held, it is only sent silently (disable_notification) inside quiet hours.
  * Category: reviews (cards, notes, verdicts, merge outcomes), rooms (status, nudges, hand-overs), routing
    (budget), security (secrets). `notify_<category>: false` mutes it; quiet hours (`quiet_hours`,
    `quiet_from`/`quiet_to` Europe/Kyiv, defaults 23:00-08:00) hold it in /data/held-notices.json, and the
    first moment outside them it goes out as ONE digest to the notify destination. A held or muted message
    answers the caller `ok` with no message id, so no caller retries it every pass.
  * Every gated message is recorded in /data/notices-bridge.jsonl in rig-notify's format (host devtools,
    source bridge:<function>), which the panel's notices block reads. The settings come from
    /data/panel-settings.json, which review-server writes on every save (and litellm-usage-push every 15 min).
  * A room with no topic gets one: `conv_target()` creates a forum topic named after the task (the bridge's
    own `create_topic`) the first time something is said about the room, keeps it in the room's card record
    (`topic`), and uses it from then on. Not a forum, or no right to manage topics: the notify destination,
    not the group root. No topic is created inside quiet hours or with platform none.

Idempotent (marker); ast.parse before install; mode kept; temp + os.replace; `.bak-<slug>`.
Run on 109:  python3 this.py [/opt/stacks/oh-telegram/bridge.py]
"""
import ast
import hashlib
import os
import shutil
import sys

SLUG = "the-bridge-speaks-through-the-one-gate"
MARK = "rig-panel-2026-09-24: the one gate"
LIVE = sys.argv[1] if len(sys.argv) > 1 else "/opt/stacks/oh-telegram/bridge.py"

GATE = r'''# ---------------------------------------------------------------- rig-panel-2026-09-24: the one gate
#
# The owner-facing half of what this bridge sends obeys the same panel settings rig-notify obeys on every
# host: the category switches (`notify_<category>`), the quiet hours (Europe/Kyiv) and the one destination
# for a digest. Replies to the owner's own command are never gated; the room's own conversation relay is
# never held, only sent silently inside quiet hours. Everything gated is recorded where the panel reads it.
GATE_DIR = os.path.dirname(os.environ.get("STATE_PATH", "/data/state.json")) or "/data"
GATE_SETTINGS = os.environ.get("GATE_SETTINGS", os.path.join(GATE_DIR, "panel-settings.json"))
GATE_NOTICES = os.environ.get("GATE_NOTICES", os.path.join(GATE_DIR, "notices-bridge.jsonl"))
GATE_HELD = os.environ.get("GATE_HELD", os.path.join(GATE_DIR, "held-notices.json"))
GATE_METHODS = ("sendMessage", "sendPhoto", "sendDocument")
GATE_QUIET_DEFAULT = ("23:00", "08:00")
GATE_REVIEWS = ("send_card", "card_note", "say_verdict", "ask_merge", "say_conflict_card", "say_outcome",
                "take_reviews", "deliver_review", "publish_merge_gate", "drive_cards", "publish_findings",
                "collect_reviewer_verdicts", "collect_conflict_resolutions", "maybe_offer_merge")
GATE_ROOMS = ("say_conv", "report_finished", "report_sandbox", "push_unfinished", "push_goal",
              "tier_ladder", "commit_progress_recover", "rereading", "maybe_auto_handover",
              "maybe_redrive_goal", "recover_conversation", "announce_orphans", "capture_outcome",
              "note_test_result", "escalate_broken_tools", "offer_confirmation", "offer_asked", "offer_answer")
GATE_OTHER = {"budget_watch": "routing", "push_secrets": "security"}
_GATE = {"reply": None, "flusher": False, "settings": (None, {})}
_GATE_LOCAL = threading.local()


def gate_settings():
    """The panel's settings as last mirrored into /data, re-read only when the file changed."""
    try:
        stamp = os.stat(GATE_SETTINGS).st_mtime
    except OSError:
        return {}
    if _GATE["settings"][0] != stamp:
        try:
            with open(GATE_SETTINGS, encoding="utf-8") as fh:
                found = json.load(fh)
            _GATE["settings"] = (stamp, found if isinstance(found, dict) else {})
        except Exception:                                         # noqa: BLE001 - half-written: keep the last
            return _GATE["settings"][1]
    return _GATE["settings"][1]


def gate_quiet(settings):
    """(inside quiet hours now?, "HH:MM-HH:MM Europe/Kyiv")."""
    if not settings.get("quiet_hours"):
        return False, ""
    window = (settings.get("quiet_from") or GATE_QUIET_DEFAULT[0], settings.get("quiet_to") or GATE_QUIET_DEFAULT[1])
    try:
        start, end = [int(p.split(":")[0]) * 60 + int(p.split(":")[1]) for p in window]
    except (ValueError, IndexError):
        return False, ""
    try:
        from zoneinfo import ZoneInfo
        local = datetime.now(ZoneInfo("Europe/Kyiv"))
    except Exception:                                             # noqa: BLE001
        return False, ""
    here = local.hour * 60 + local.minute
    quiet = (here >= start or here < end) if start > end else (start <= here < end)
    return quiet, "%s-%s Europe/Kyiv" % window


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
    import fcntl
    try:
        with open(GATE_NOTICES + ".lock", "a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            with open(GATE_NOTICES, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + NL)
                fh.write(json.dumps({"v": 1, "id": row["id"], "at": time.time(), "telegram": outcome,
                                     "detail": detail[:200]}, ensure_ascii=False) + NL)
            if os.path.getsize(GATE_NOTICES) > 512 * 1024:
                with open(GATE_NOTICES, encoding="utf-8", errors="replace") as fh:
                    lines = fh.read().splitlines(True)
                with open(GATE_NOTICES + ".tmp", "w", encoding="utf-8") as fh:
                    fh.writelines(lines[len(lines) // 2:])
                os.replace(GATE_NOTICES + ".tmp", GATE_NOTICES)
    except OSError as e:
        log("gate:", "notice not recorded - %s" % str(e)[:100])


def gate_destination():
    """(chat, thread) of the one notify destination: the panel's notify_chat, else the group."""
    chosen = str(gate_settings().get("notify_chat") or "").strip()
    if chosen:
        chat, _, thread = chosen.partition(":")
        try:
            return int(chat), (int(thread) if thread else None)
        except ValueError:
            pass
    return main_chat(), None


def gate_held(change=None):
    """Read (and, with `change`, rewrite) the held list under a lock - the bridge and goal-watch share it."""
    import fcntl
    with open(GATE_HELD + ".lock", "a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            with open(GATE_HELD, encoding="utf-8") as fh:
                items = json.load(fh)
        except Exception:                                         # noqa: BLE001
            items = []
        items = items if isinstance(items, list) else []
        if change is not None:
            items = change(items)
            with open(GATE_HELD + ".tmp", "w", encoding="utf-8") as fh:
                json.dump(items, fh, ensure_ascii=False)
            os.replace(GATE_HELD + ".tmp", GATE_HELD)
        return items


def gate_flush():
    """Outside quiet hours: everything held goes out as ONE digest to the notify destination."""
    settings = gate_settings()
    if gate_quiet(settings)[0] or not os.path.exists(GATE_HELD):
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
    params = dict(chat_id=chat, text=NL.join(lines)[:4000], link_preview_options={"is_disabled": True})
    if thread:
        params["message_thread_id"] = thread
    _GATE_LOCAL.bypass = True
    try:
        got = tg("sendMessage", **params) or {}
    finally:
        _GATE_LOCAL.bypass = False
    if not got.get("ok"):
        gate_held(lambda items: taken + items)                    # not delivered: back in the queue
        return 0
    try:
        with open(GATE_NOTICES, "a", encoding="utf-8") as fh:
            for item in taken:
                if item.get("nid"):
                    fh.write(json.dumps({"v": 1, "id": item["nid"], "at": time.time(), "telegram": "sent",
                                         "detail": "in the quiet-hours digest"}) + NL)
    except OSError:
        pass
    log("gate:", "quiet-hours digest: %d held message(s) in 1 Telegram message" % len(taken))
    return len(taken)


def _gate_flusher():
    while True:
        time.sleep(60)
        try:
            gate_flush()
        except Exception as e:                                    # noqa: BLE001
            log("gate:", "digest failed - %s" % str(e)[:100])


def notice_gate(method, params):
    """None to send as asked; otherwise the answer to give the caller instead of sending."""
    if method not in GATE_METHODS or getattr(_GATE_LOCAL, "bypass", False):
        return None
    if _GATE["reply"] is not None and threading.get_ident() == _GATE["reply"]:
        return None                                               # a reply to the owner's own command
    if not _GATE["flusher"] and _GATE["reply"] is not None:
        _GATE["flusher"] = True
        threading.Thread(target=_gate_flusher, daemon=True).start()
    settings = gate_settings()
    quiet, window = gate_quiet(settings)
    category, speaker = gate_caller()
    if category is None:
        if quiet:
            params["disable_notification"] = True                 # the room's own relay: silent, not held
        return None
    text = str(params.get("text") or params.get("caption") or "(a file)")
    now = time.time()
    nid = "devtools-bridge-%d-%s" % (int(now * 1000), hashlib.sha256(text.encode("utf-8")).hexdigest()[:6])
    row = {"v": 1, "id": nid, "at": round(now, 3), "iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
           "host": "devtools", "source": "bridge:" + speaker, "category": category, "severity": "warning",
           "kind": "bridge/" + speaker, "dedup": hashlib.sha256(re.sub(r"\d+", "#", text)[:400].encode()).hexdigest()[:16],
           "event": category, "text": text[:4000], "telegram": "pending"}
    held = {"ok": True, "result": {"message_id": None}}
    if settings.get("notify_" + category) is False:
        gate_record(row, "muted", "muted: the panel switched %s notices off (notify_%s)" % (category, category))
        return dict(held, muted=category)
    if str(settings.get("platform") or "telegram").lower() == "none":
        gate_record(row, "off", "the panel settings say platform none - notices file only")
        return dict(held, off="platform none")
    if quiet:
        gate_held(lambda items: (items + [{"at": now, "category": category, "text": text[:1500], "nid": nid,
                                           "source": speaker}])[-300:])
        gate_record(row, "queued", "quiet hours %s" % window)
        return dict(held, held="quiet hours")
    gate_record(row, "sent", "passed the gate")
    return None


def room_topic_target(cid, row):
    """(chat, thread) for a room no topic is bound to: its own topic, made the first time it is needed.

    Measured 2026-09-24: cards for panel-dispatched rooms landed in the group's General, because such a room
    has no binding. The topic is kept in the room's card record, not in STATE's bindings, so binding a room
    here does not also switch on the per-binding guards for it. Not a forum, or no right to manage topics,
    or quiet hours / platform none (a new topic is itself a notification): the notify destination.
    """
    kept = (card_load(cid).get("topic") or {})
    if kept.get("chat") and kept.get("thread"):
        return int(kept["chat"]), int(kept["thread"])
    group = main_chat()
    settings = gate_settings()
    if (group is not None and not telegram_off() and not gate_quiet(settings)[0]
            and str(settings.get("platform") or "telegram").lower() != "none"
            and is_forum(group) and can_manage_topics(group)):
        name = " ".join(str(row.get("title") or row.get("objective") or ("room " + str(cid)[:8])).split())[:100]
        thread = create_topic(group, name)
        if thread:
            card_update(cid, lambda store: store.__setitem__("topic", {"chat": group, "thread": thread,
                                                                      "name": name}))
            log("gate:", "%s: its own topic now" % str(cid)[:8])
            return int(group), int(thread)
    return gate_destination()


def tg(method, **params):
    if telegram_off():
        return {"ok": False, "description": "telegram is off on this rig"}
    gated = notice_gate(method, params)
    if gated is not None:
        return gated
'''

HUNKS = [
    ("gate + tg", '''def tg(method, **params):
    if telegram_off():
        return {"ok": False, "description": "telegram is off on this rig"}
''', GATE),
    ("reply thread", '''def telegram_loop():
    while True:
''', '''def telegram_loop():
    _GATE["reply"] = threading.get_ident()          # rig-panel-2026-09-24: replies here are never gated
    while True:
'''),
    ("conv_target", '''    try:
        # Without a topic — into the group, not wherever a set happens to point.
        return main_chat(), None
    except Exception:                                            # noqa: BLE001
        return None, None
''', '''    try:
        # rig-panel-2026-09-24: without a topic - its own topic, else the notify destination; never the
        # group's General (see room_topic_target).
        return room_topic_target(cid, row)
    except Exception:                                            # noqa: BLE001
        try:
            return main_chat(), None
        except Exception:                                        # noqa: BLE001
            return None, None
'''),
]


def main():
    text = open(LIVE, encoding="utf-8").read()
    if MARK in text:
        print("already in place in %s (%s)" % (LIVE, hashlib.md5(text.encode()).hexdigest()))
        return
    for name, old, new in HUNKS:
        if text.count(old) != 1:
            sys.exit("MISS %s: occurs %d times: %r" % (name, text.count(old), old[:70]))
    for _name, old, new in HUNKS:
        text = text.replace(old, new, 1)
    ast.parse(text, LIVE)
    for needle in (MARK, "def notice_gate(", "def room_topic_target(", "gated = notice_gate(method, params)",
                   '_GATE["reply"] = threading.get_ident()', "return room_topic_target(cid, row)"):
        if needle not in text:
            sys.exit("POST: %r missing" % needle)
    mode = os.stat(LIVE).st_mode & 0o7777
    shutil.copy2(LIVE, LIVE + ".bak-" + SLUG)
    tmp = LIVE + ".tmp-" + SLUG
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, LIVE)
    print("patched %s: %d hunks, mode %o, md5 %s" % (LIVE, len(HUNKS), mode,
                                                    hashlib.md5(open(LIVE, "rb").read()).hexdigest()))


if __name__ == "__main__":
    main()
