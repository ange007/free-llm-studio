"""`rigcore.topics` - the one place that decides which chat topic a task speaks in.

A task has exactly one topic for its whole life. Attempts, hand-over heirs, fix and clean rounds, reviewers,
conflict resolvers and sub-agents all resolve to the task's key and read the same answer; the key is the
task's name, or `room:<root conversation>` for work that has none. Nothing here knows a provider, a project
or a chat product: a "topic" is a `(chat, thread)` pair of integers and `make` is whatever the caller uses to
create one.

The registry (`task-topics.json` in the snapshot directory) is `{key: {chat, thread, name, at, aliases}}`.
`aliases` are the other topics the same task once had. They are kept so that an old message or a button in
one of them still resolves to the task's current topic (`topic_resolve`). Nothing in this module deletes a
topic in the chat; it only records which one is the task's and which are its aliases.

Layer 1: it imports `common` only. The things a caller knows (goal records, cards, bindings) reach it as
arguments, so a host script can use it without the bridge.
"""
import contextlib
import os
import time

import rigcore.common.config as _config
import rigcore.common.filestore as _fs

REGISTRY_NAME = "task-topics.json"
RIG_KEY = "rig:topic"          # the rig topic: where messages about the rig itself go (not a task: nothing registers a task under it)


def _snap(snap):
    return snap if snap is not None else _config.SNAP_DIR


def registry_path(snap=None):
    return os.path.join(_snap(snap), REGISTRY_NAME)


@contextlib.contextmanager
def registry_lock(snap=None, wait=30.0):
    """One lock for "does this task have a topic, and if not make one": `filestore.path_lock` on the registry, which
    holds across this process's threads and across the bridge and goal-watch (two processes); re-entrant per thread.
    A lock that cannot be had in `wait` seconds raises TimeoutError."""
    with _fs.path_lock(registry_path(snap), wait):
        yield


def registry_load(snap=None):
    return _fs.read_status(registry_path(snap), {}, dict)[0]


def registry_save(reg, snap=None):
    _fs.write_json(registry_path(snap), reg, ensure_ascii=False)


def _pair(item):
    """(chat, thread) as ints, or None for something that is not a topic."""
    try:
        chat, thread = int(item["chat"]), int(item["thread"])
    except (KeyError, TypeError, ValueError):
        return None
    return (chat, thread) if thread else None


def topic_id(chat, thread):
    return "%s:%s" % (int(chat), int(thread))


def topic_oldest(items, dead=frozenset()):
    """The oldest topic of `items` that is not known dead. Thread ids only grow within a chat, so the lowest
    one is the first made. None when nothing is left."""
    best = None
    for item in items or []:
        pair = _pair(item)
        if pair is None or topic_id(*pair) in dead:
            continue
        if best is None or pair < _pair(best):
            best = item
    return best


def _clean(item, **extra):
    pair = _pair(item)
    out = {"chat": pair[0], "thread": pair[1], "name": str(item.get("name") or ""),
           "at": item.get("at") or time.time()}
    out.update(extra)
    return out


def topic_register(key, found, name="", snap=None, dead=frozenset(), prefer_oldest=False):
    """Make `found` (an iterable of {chat, thread, name}) part of the task's entry and return the entry.

    The topic already registered stays the task's topic - a runtime caller must not move a task under a
    reader - unless it is known dead, or `prefer_oldest` (the one-off migration) asks for the oldest live one.
    Every other topic becomes an alias. A topic known dead is dropped, not aliased: nobody can open it.
    """
    with registry_lock(snap):
        reg = registry_load(snap)
        entry = reg.get(key) if isinstance(reg.get(key), dict) else None
        pool = []
        seen = set()
        for item in ([entry] if entry and _pair(entry) else []) + list((entry or {}).get("aliases") or []) + list(found or []):
            pair = _pair(item)
            if pair is None or pair in seen:
                continue
            seen.add(pair)
            pool.append(item)
        live = [i for i in pool if topic_id(*_pair(i)) not in dead]
        if not live:
            reg.pop(key, None)
            registry_save(reg, snap)
            return None
        head = None
        if entry and not prefer_oldest and _pair(entry) and topic_id(*_pair(entry)) not in dead:
            head = entry
        head = head or topic_oldest(live)
        out = _clean(head)
        if not out["name"]:
            out["name"] = str(name or "")
        out["aliases"] = [_clean(i) for i in live if _pair(i) != _pair(head)]
        if reg.get(key) != out:
            reg[key] = out
            registry_save(reg, snap)
        return out


def topic_adopt(key, chat, thread, name="", snap=None):
    """A topic made somewhere else (a person's /new, a hand-over, a revived topic) for this task. The first
    one is the task's topic; later ones become aliases. Returns (chat, thread) of the task's topic."""
    if not key or not chat or not thread:
        return None
    entry = topic_register(key, [{"chat": chat, "thread": thread, "name": name}], name=name, snap=snap)
    return _pair(entry) if entry else None


def topic_canonical(key, snap=None):
    """The task's own topic, or None. The hot path: one read of the registry."""
    entry = registry_load(snap).get(key)
    return _pair(entry) if isinstance(entry, dict) else None


def topic_for(key, candidates=None, make=None, name="", snap=None):
    """(chat, thread) the task speaks in - the one decision every path asks.

    1. the registered topic; 2. otherwise `candidates()` - topics the task's conversations already have
    (cards, bindings), the oldest becoming the task's and the rest its aliases; 3. otherwise `make(name)`
    -> (chat, thread), called at most once for the task however many callers ask at the same moment.
    None when the task has no topic and nothing may make one.
    """
    if not key:
        return None
    with registry_lock(snap):
        got = topic_canonical(key, snap)
        if got:
            return got
        found = list(candidates() if candidates else [])
        if found:
            entry = topic_register(key, found, name=name, snap=snap)
            if entry:
                return _pair(entry)
        if make is None:
            return None
        made = make(name)
        if not made or not made[0] or not made[1]:
            return None
        return topic_adopt(key, made[0], made[1], name=name, snap=snap)


def topic_resolve(chat, thread, snap=None):
    """(chat, thread, key) of the task's current topic for any topic the task ever had - the canonical one
    or an alias - so an old message or button still lands on the task. None if no task owns it."""
    if not chat or not thread:
        return None
    want = (int(chat), int(thread))
    for key, entry in registry_load(snap).items():
        if not isinstance(entry, dict):
            continue
        if _pair(entry) == want or any(_pair(a) == want for a in (entry.get("aliases") or [])):
            head = _pair(entry)
            return (head[0], head[1], key) if head else None
    return None


def topic_dead(chat, thread, snap=None):
    """A topic is gone: drop it from the registry. When it was a task's topic the oldest alias takes over, so
    the task keeps one topic without anybody making another. Returns how many entries changed."""
    if not chat or not thread:
        return 0
    gone = (int(chat), int(thread))
    changed = 0
    with registry_lock(snap):
        reg = registry_load(snap)
        for key in list(reg):
            entry = reg[key]
            if not isinstance(entry, dict):
                continue
            aliases = [a for a in (entry.get("aliases") or []) if _pair(a) != gone]
            if _pair(entry) == gone:
                nxt = topic_oldest(aliases)
                if nxt is None:
                    reg.pop(key)
                else:
                    new = _clean(nxt)
                    new["aliases"] = [_clean(a) for a in aliases if _pair(a) != _pair(nxt)]
                    reg[key] = new
                changed += 1
            elif len(aliases) != len(entry.get("aliases") or []):
                entry["aliases"] = aliases
                changed += 1
        if changed:
            registry_save(reg, snap)
    return changed


def topic_merge_plan(registry, family, dead=frozenset()):
    """What the one-off migration would do, as data. `registry` is the current `task-topics.json`; `family`
    is `{key: [{chat, thread, name, src}, ...]}` - every topic the task's records (cards, bindings) point at.
    A task with one live topic and no stray records is left out. Nothing is written here."""
    plan = []
    for key in sorted(set(registry) | set(family)):
        entry = registry.get(key) if isinstance(registry.get(key), dict) else None
        pool = ([entry] if entry and _pair(entry) else []) + list((entry or {}).get("aliases") or []) + list(family.get(key) or [])
        uniq = {}
        for item in pool:
            pair = _pair(item)
            if pair is not None and pair not in uniq:
                uniq[pair] = item
        live = [i for p, i in uniq.items() if topic_id(*p) not in dead]
        gone = [i for p, i in uniq.items() if topic_id(*p) in dead]
        head = topic_oldest(live)
        if head is None:
            if entry:
                plan.append({"key": key, "canonical": None, "aliases": [], "dead": [_pair(i) for i in gone],
                             "was": _pair(entry)})
            continue
        aliases = sorted(_pair(i) for i in live if _pair(i) != _pair(head))
        # only a card that points elsewhere needs rewriting; a binding on another topic is just an alias
        stray = [i for i in (family.get(key) or []) if i.get("src", "card") == "card" and _pair(i) and _pair(i) != _pair(head)]
        was = _pair(entry) if entry else None
        known = sorted(_pair(a) for a in ((entry or {}).get("aliases") or []))
        if was == _pair(head) and known == aliases and not stray and not gone:
            continue
        plan.append({"key": key, "canonical": _pair(head), "aliases": aliases, "dead": sorted(_pair(i) for i in gone),
                     "was": was, "name": str(head.get("name") or "")})
    return plan


GRAVE_NAME = "topic-gc-pending.json"


def grave_path(snap=None):
    return os.path.join(_snap(snap), GRAVE_NAME)


def grave_add(chat, thread, cid, snap=None):
    """A room is gone and its topic was the rig's own: remember the topic for `telegram.topicgc` (the binding is about to be released, and
    with it the only record that the topic exists - a bot cannot list a chat's topics). `{"chat:thread": {chat, thread, cid}}`."""
    entry = {"chat": int(chat), "thread": int(thread), "cid": str(cid)}
    _fs.update_json(grave_path(snap), lambda graves: graves.__setitem__("%s:%s" % (chat, thread), entry), default={}, want=dict)


def grave_load(snap=None):
    return _fs.read_status(grave_path(snap), {}, dict)[0]


def grave_drop(chat, thread, snap=None):
    _fs.update_json(grave_path(snap), lambda graves: graves.pop("%s:%s" % (chat, thread), None) and None, default={}, want=dict)


__all__ = ['GRAVE_NAME', 'grave_path', 'grave_add', 'grave_load', 'grave_drop', 'REGISTRY_NAME', 'RIG_KEY', 'registry_path', 'registry_lock', 'registry_load', 'registry_save', 'topic_id',
           'topic_oldest', 'topic_register', 'topic_adopt', 'topic_canonical', 'topic_for', 'topic_resolve',
           'topic_dead', 'topic_merge_plan']
