#!/usr/bin/env python3
"""The topic liveness probe logs its own success as an error, and re-asks it every poll.

Measurement (2026-09-27, bridge fe40807a): 99 of 101 lines matching error|traceback in 30 min of
`docker logs oh-telegram` read `telegram editForumTopic -> {'ok': False, 'error_code': 400,
'description': 'Bad Request: TOPIC_NOT_MODIFIED'}`. `topic_alive()` (bridge.py ~4469) renames a topic
to its own name on purpose - TOPIC_NOT_MODIFIED *is* its "alive" answer - but the generic `tg()` wrapper
logs every non-ok answer, so the probe's own success fills the log at about 3 probes a minute
(`prune_dead_topics()` calls it once per binding, once per poll, per chat).

Two changes:
- `tg()` takes a `quiet` set of description substrings; a non-ok answer that matches one is not logged.
  `topic_alive()`'s self-rename passes `quiet=("NOT_MODIFIED",)`.
- `topic_alive()` caches a positive answer per (chat_id, thread) for `TOPIC_ALIVE_TTL` (600 s = 10 min),
  so most calls in that window cost nothing. `say_plain()`'s own DEAD_TOPIC detection - a real send
  discovering a topic gone, not this probe - invalidates that chat/thread's cache entry, so a topic that
  dies inside the window is still caught on the very next real send, and `topic_alive()` itself never
  caches a negative answer.

Run on devtools as root: python3 this.py [/opt/stacks/oh-telegram/bridge.py]
bridge.py is a single-file bind mount: this writes it in place (no os.replace), then the caller must
`docker restart oh-telegram` and check `docker logs --since 2m oh-telegram`.
"""
import ast
import hashlib
import os
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else "/opt/stacks/oh-telegram/bridge.py"
BAK = PATH + ".bak-rig-bridge-2026-09-27-topic-alive-quiet-and-cached"
MARK = "rig-bridge-2026-09-27-topic-alive-quiet-and-cached"

EDITS = [
    # 1) tg() accepts a quiet set and does not log a non-ok answer that matches one of its substrings.
    (
        '''def tg(method, **params):''',
        '''def tg(method, quiet=(), **params):''',
    ),
    (
        '''                r = requests.post(TG + "/" + method, json=params, timeout=40)
                return r.json()
            log("telegram", method, "->", str(d)[:200])
        return d''',
        '''                r = requests.post(TG + "/" + method, json=params, timeout=40)
                return r.json()
            # rig-bridge-2026-09-27-topic-alive-quiet-and-cached: a caller that expects one particular
            # non-ok answer (topic_alive()'s self-rename expects TOPIC_NOT_MODIFIED) says so, and that
            # answer is not logged as a failure - it is the question being answered, not a fault.
            desc = str(d.get("description") or "")
            if not (quiet and any(s in desc for s in quiet)):
                log("telegram", method, "->", str(d)[:200])
        return d''',
    ),
    # 2) topic_alive(): a cache, and the probe call passes quiet=("NOT_MODIFIED",).
    (
        '''def topic_alive(chat_id, thread, name=None):
    """Is this topic still there? Nothing about it changes either way.

    Telegram has no read-only topic API, and it validates a thread id only when the call actually
    changes something — an empty editForumTopic or a sendChatAction answers ok=True for a thread that
    was deleted. So the probe renames the topic to the name it already has: TOPIC_NOT_MODIFIED means
    it exists, TOPIC_ID_INVALID means it is gone, and nothing moves in the chat.

    A topic bound before names were recorded has none, and guessing one would rename it. Those are
    probed with a silent message, deleted straight away.
    """
    if not thread:
        return True
    known = name or topic_label(chat_id, thread)
    if known:
        d = tg("editForumTopic", chat_id=chat_id, message_thread_id=int(thread),
               name=topic_name(known))
        desc = str(d.get("description") or "")
        if d.get("ok") or "NOT_MODIFIED" in desc.upper():
            return True
        return not DEAD_TOPIC.search(desc)
    d = tg("sendMessage", chat_id=chat_id, message_thread_id=int(thread), text="⌛",
           disable_notification=True)
    if d.get("ok"):
        tg("deleteMessage", chat_id=chat_id,
           message_id=(d.get("result") or {}).get("message_id"))
        return True
    return not DEAD_TOPIC.search(str(d.get("description") or ""))''',
        '''# rig-bridge-2026-09-27-topic-alive-quiet-and-cached: a positive answer holds for this long before
# the next call re-probes. Bounded, not permanent: prune_dead_topics() still finds a topic that died
# inside the window, through say_plain()'s own DEAD_TOPIC detection invalidating the entry below - a
# real send always tells the truth, whatever this cache believes.
TOPIC_ALIVE_TTL = 600
TOPIC_ALIVE_CACHE = {}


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
    seen = TOPIC_ALIVE_CACHE.get(key)
    if seen and now - seen < TOPIC_ALIVE_TTL:
        return True
    known = name or topic_label(chat_id, thread)
    if known:
        d = tg("editForumTopic", chat_id=chat_id, message_thread_id=int(thread),
               name=topic_name(known), quiet=("NOT_MODIFIED",))
        desc = str(d.get("description") or "")
        if d.get("ok") or "NOT_MODIFIED" in desc.upper():
            TOPIC_ALIVE_CACHE[key] = now
            return True
        TOPIC_ALIVE_CACHE.pop(key, None)
        return not DEAD_TOPIC.search(desc)
    d = tg("sendMessage", chat_id=chat_id, message_thread_id=int(thread), text="⌛",
           disable_notification=True)
    if d.get("ok"):
        tg("deleteMessage", chat_id=chat_id,
           message_id=(d.get("result") or {}).get("message_id"))
        TOPIC_ALIVE_CACHE[key] = now
        return True
    TOPIC_ALIVE_CACHE.pop(key, None)
    return not DEAD_TOPIC.search(str(d.get("description") or ""))''',
    ),
    # 3) say_plain(): a real send finding DEAD_TOPIC is the ground truth: drop any cached "alive" for
    #    this (chat, thread) so the next topic_alive() call re-probes instead of trusting the cache.
    (
        '''        if not d.get("ok") and DEAD_TOPIC.search(str(d.get("description") or "")):
            # rig-bridge-64: the topic was deleted - recreate one and resend, rather than only
            # cleaning up and losing the message that found this out
            rest = (chunk + (NL + text if text else "")).strip()''',
        '''        if not d.get("ok") and DEAD_TOPIC.search(str(d.get("description") or "")):
            # rig-bridge-2026-09-27-topic-alive-quiet-and-cached: this send just proved the topic
            # gone - a cached "alive" from a probe inside the last ten minutes must not outlive it.
            TOPIC_ALIVE_CACHE.pop((str(chat_id), int(thread)), None) if thread else None
            # rig-bridge-64: the topic was deleted - recreate one and resend, rather than only
            # cleaning up and losing the message that found this out
            rest = (chunk + (NL + text if text else "")).strip()''',
    ),
]


def main():
    text = open(PATH, encoding="utf-8").read()
    if MARK in text:
        print("already installed, nothing to do (md5 %s)" % hashlib.md5(text.encode()).hexdigest()[:8])
        return
    for old, _new in EDITS:
        if text.count(old) != 1:
            sys.exit("anchor miss (%d matches): %r" % (text.count(old), old[:90]))
    for old, new in EDITS:
        text = text.replace(old, new, 1)
    ast.parse(text)
    if not os.path.exists(BAK):
        with open(PATH, encoding="utf-8") as src, open(BAK, "w", encoding="utf-8") as out:
            out.write(src.read())
    # bridge.py is a single-file bind mount: write in place, never os.replace (rig-change skill).
    with open(PATH, "r+", encoding="utf-8", newline="\n") as f:
        f.seek(0)
        f.write(text)
        f.truncate()
        f.flush()
        os.fsync(f.fileno())
    check = open(PATH, encoding="utf-8").read()
    if not check.count(MARK) or "TOPIC_ALIVE_CACHE" not in check or "TOPIC_ALIVE_TTL" not in check:
        sys.exit("post-install assertion failed")
    ast.parse(check)
    print("installed, md5 %s" % hashlib.md5(check.encode()).hexdigest()[:8])


if __name__ == "__main__":
    main()
