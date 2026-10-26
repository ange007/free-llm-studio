#!/usr/bin/env python3
"""One topic per task - merge the topic maps of tasks that have several. Dry run by default.

Where the maps live (all under the bridge's data directory):
  run-snapshots/task-topics.json     the registry: task key -> its topic + aliases (rigcore.topics)
  run-snapshots/cards/<cid>.json     each conversation's card; "topic" is where its notices went
  state.json  "bindings"             "<chat>:<thread>" -> the conversation a topic relays to

A task can end up in several of them at once: every conversation of a task made its own topic before the
registry existed (2026-10-03), and heirs, reviewers and a hand-over's binding still made extra ones after it.
This script reads the three maps, groups the topics by task (a reviewer, heir or resolver counts for the
task it serves), keeps the OLDEST LIVE topic of each task as its topic and records the others as aliases,
so an old message or button still resolves to it. It never talks to Telegram and never deletes a topic.

    topic-merge-20261005.py [--data-dir D] [--dead FILE ...] [--earlier FILE] [--json]      dry run
    topic-merge-20261005.py --data-dir D ... --apply            registry + cards (safe while the bridge runs)
    topic-merge-20261005.py --data-dir D ... --apply --bindings also state.json bindings (STOP THE BRIDGE FIRST)

--apply refuses to run without --data-dir spelled out: nothing that writes may default to a live directory.

--apply backs up everything it will change under <data-dir>/backups/topic-merge-<stamp>/ first, and a second
run finds nothing to do. "Live" means not known dead: --dead takes a JSON list of "chat:thread" strings or a
topic-cleanup inventory (its progress.deleted_keys). Topics deleted by hand in Telegram are not known here;
when the bridge next finds one dead (`topic_dead`) the oldest alias takes over by itself.

Telegram ids are never printed in full: a topic shows as t..NNN#hash (last three digits and a short hash).
"""
import argparse
import fcntl
import hashlib
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for _cand in reversed((os.path.join(HERE, "..", "devtools-stacks", "rig-core"), "/usr/local/lib/free-llm")):   # a checkout beside the script wins
    if os.path.isdir(os.path.join(_cand, "rigcore")) and _cand not in sys.path:
        sys.path.insert(0, _cand)

DEFAULT_DATA = "/opt/stacks/studio-bridge/data"
DEFAULT_DEAD = ["/root/topic-cleanup-20260929.json"]
LINEAGE_KEYS = ("review_of", "inherit_of", "conflict_of", "task_of")   # rigcore.records.LINEAGE_KEYS


def _topics():
    from rigcore import topics            # imported late so a bad path says so in main(), not at import
    return topics


def mask(chat, thread):
    return "t..%s#%s" % (str(thread)[-3:], hashlib.sha1(("%s:%s" % (chat, thread)).encode()).hexdigest()[:5])


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:                                             # noqa: BLE001
        return default


# ------------------------------------------------------------------------------------------------ reading

def load_goals(snap):
    """cid -> goal record, a live record winning over a retired one."""
    goals = {}
    try:
        names = sorted(os.listdir(snap))
    except OSError:
        return goals
    for suffix in (".goal.json.closed", ".goal.json.gone", ".goal.json"):          # later suffix overrides
        for name in names:
            if name.endswith(suffix):
                row = _load(os.path.join(snap, name), None)
                if isinstance(row, dict):
                    goals[name[: -len(suffix)]] = row
    return goals


def task_key(goals, cid):
    """(root, key) exactly as rigcore.records.task_key: lineage to the root, then `task`, else room:<root>."""
    seen, cid = set(), str(cid or "")
    row = goals.get(cid) or {}
    while True:
        parent = next((row.get(k) for k in LINEAGE_KEYS if row.get(k)), None)
        if not parent or str(parent) in seen:
            break
        seen.add(str(parent))
        cid = str(parent)
        row = goals.get(cid) or {}
    if cid not in goals:
        return cid, None
    task = str(row.get("task") or "").strip()
    if task:
        return cid, task
    if row.get("objective") or row.get("title"):
        return cid, "room:" + cid
    return cid, None


def load_cards(snap):
    cards = {}
    base = os.path.join(snap, "cards")
    try:
        names = os.listdir(base)
    except OSError:
        return cards
    for name in names:
        if name.startswith(".") or not name.endswith(".json"):
            continue
        topic = (_load(os.path.join(base, name), {}) or {}).get("topic") or {}
        if topic.get("chat") and topic.get("thread"):
            cards[name[:-5]] = {"chat": int(topic["chat"]), "thread": int(topic["thread"]),
                                "name": topic.get("name") or ""}
    return cards


def read_dead(paths):
    dead = set()
    for path in paths:
        got = _load(path, None)
        if isinstance(got, list):
            dead.update(str(x) for x in got)
        elif isinstance(got, dict):
            dead.update(str(x) for x in ((got.get("progress") or {}).get("deleted_keys") or []))
            dead.update(str(x) for x in (got.get("dead") or []))
    return dead


def survey(data_dir, dead_files):
    """Everything the plan needs, read once. Nothing is written."""
    snap = os.path.join(data_dir, "run-snapshots")
    goals = load_goals(snap)
    cards = load_cards(snap)
    state = _load(os.path.join(data_dir, "state.json"), {}) or {}
    registry = _topics().registry_load(snap)
    dead = read_dead(dead_files)
    card_by_topic = {"%s:%s" % (v["chat"], v["thread"]): cid for cid, v in cards.items()}
    family, holders, orphans = {}, {}, []
    for cid, t in cards.items():
        root, key = task_key(goals, cid)
        item = {"chat": t["chat"], "thread": t["thread"], "name": t["name"], "src": "card", "cid": cid}
        if key is None:
            orphans.append(dict(item, why="card of a conversation with no task record"))
            continue
        family.setdefault(key, []).append(item)
    bind_rows = (state.get("bindings") or {})
    for bkey, row in bind_rows.items():
        chat_s, _, thread_s = str(bkey).partition(":")
        if not thread_s.lstrip("-").isdigit():
            continue
        cid = (row or {}).get("conversation_id") or card_by_topic.get(bkey)
        item = {"chat": int(chat_s), "thread": int(thread_s), "name": (row or {}).get("topic_name") or "",
                "src": "binding", "cid": cid or "", "key": bkey}
        if not cid:
            orphans.append(dict(item, why="binding with no conversation"))
            continue
        root, key = task_key(goals, cid)
        if key is None:
            orphans.append(dict(item, why="binding of a conversation with no task record"))
            continue
        family.setdefault(key, []).append(item)
        holders[bkey] = (key, cid)
    return {"snap": snap, "goals": goals, "cards": cards, "state": state, "registry": registry, "dead": dead,
            "family": family, "holders": holders, "orphans": orphans}


# ------------------------------------------------------------------------------------------------ planning

def make_plan(sv):
    """The registry entries to write, the cards to repoint and the bindings to move or drop. Pure."""
    topics = _topics()
    merge = topics.topic_merge_plan(sv["registry"], sv["family"], dead=sv["dead"])
    by_key = {m["key"]: m for m in merge}
    card_changes, binding_moves, binding_drops = [], [], []
    for key, items in sv["family"].items():
        m = by_key.get(key)
        if not m:
            continue
        head = m["canonical"]
        for it in items:
            if it["src"] != "card":
                continue
            pair = (it["chat"], it["thread"])
            if head is None:
                card_changes.append({"cid": it["cid"], "key": key, "to": None, "from": pair})
            elif pair != head:
                card_changes.append({"cid": it["cid"], "key": key, "to": head, "from": pair})
        # bindings: the canonical topic's binding belongs to the task's newest bound conversation
        bound = [it for it in items if it["src"] == "binding"]
        if head is None:
            for it in bound:
                binding_drops.append({"key": it["key"], "task": key, "cid": it["cid"], "why": "topic is dead"})
            continue
        off_head = [it for it in bound if (it["chat"], it["thread"]) != head]
        if not off_head:
            continue
        newest = max(bound, key=lambda it: str((sv["goals"].get(it["cid"]) or {}).get("created") or ""))
        head_key = "%s:%s" % head
        if (newest["chat"], newest["thread"]) != head:
            binding_moves.append({"from": newest["key"], "to": head_key, "task": key, "cid": newest["cid"]})
        for it in bound:
            if it["key"] != newest["key"] and (it["chat"], it["thread"]) != head:
                binding_drops.append({"key": it["key"], "task": key, "cid": it["cid"],
                                      "why": "an older conversation of the task; the topic stays as an alias"})
    return {"merge": merge, "cards": card_changes, "binding_moves": binding_moves, "binding_drops": binding_drops}


# ------------------------------------------------------------------------------------------------ applying

def _backup_dir(data_dir, stamp):
    path = os.path.join(data_dir, "backups", "topic-merge-%s" % stamp)
    os.makedirs(path, exist_ok=True)
    return path


def _write_json(path, obj, indent=None):
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=indent)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def apply_plan(data_dir, sv, plan, with_bindings=False, now=None, stamp=None):
    topics = _topics()
    stamp = stamp or time.strftime("%Y%m%d-%H%M%S")
    now = now or time.time()
    snap = sv["snap"]
    backup = _backup_dir(data_dir, stamp)
    done = {"registry": 0, "cards": 0, "bindings_moved": 0, "bindings_dropped": 0, "backup": backup}
    if os.path.exists(topics.registry_path(snap)):
        shutil.copy2(topics.registry_path(snap), os.path.join(backup, topics.REGISTRY_NAME))
    with topics.registry_lock(snap):
        reg = topics.registry_load(snap)
        for m in plan["merge"]:
            if m["canonical"] is None:
                reg.pop(m["key"], None)
                done["registry"] += 1
                continue
            old = reg.get(m["key"]) if isinstance(reg.get(m["key"]), dict) else {}
            names = {tuple(topics._pair(i)): i.get("name") or "" for i in sv["family"].get(m["key"], [])}
            keep_at = old.get("at") or now

            def entry(pair):
                return {"chat": pair[0], "thread": pair[1], "name": names.get(tuple(pair)) or "", "at": keep_at}
            head = entry(m["canonical"])
            head["name"] = head["name"] or old.get("name") or m.get("name") or ""
            head["aliases"] = [entry(p) for p in m["aliases"]]
            reg[m["key"]] = head
            done["registry"] += 1
        topics.registry_save(reg, snap)
    base = os.path.join(snap, "cards")
    if plan["cards"]:
        os.makedirs(os.path.join(backup, "cards"), exist_ok=True)
        with open(os.path.join(base, ".lock"), "a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                for ch in plan["cards"]:
                    path = os.path.join(base, ch["cid"] + ".json")
                    store = _load(path, None)
                    if not isinstance(store, dict):
                        continue
                    shutil.copy2(path, os.path.join(backup, "cards", ch["cid"] + ".json"))
                    if ch["to"] is None:
                        store.pop("topic", None)
                    else:
                        old = store.get("topic") or {}
                        store["topic"] = {"chat": ch["to"][0], "thread": ch["to"][1], "name": old.get("name") or ""}
                    _write_json(path, store)
                    done["cards"] += 1
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    if with_bindings and (plan["binding_moves"] or plan["binding_drops"]):
        spath = os.path.join(data_dir, "state.json")
        shutil.copy2(spath, os.path.join(backup, "state.json"))
        state = _load(spath, None)
        if not isinstance(state, dict):
            raise SystemExit("state.json is unreadable - bindings left alone")
        rows = state.setdefault("bindings", {})
        removed = state.setdefault("removed", {})
        for mv in plan["binding_moves"]:
            src = rows.get(mv["from"])
            if not src:
                continue
            entry = dict(src)
            entry["last_ts"] = src.get("last_ts") or ""
            entry.pop("topic_name", None)       # the old topic's name must not be applied to this one (a probe renames)
            for field, value in (rows.get(mv["to"]) or {}).items():
                if field not in ("conversation_id", "last_ts"):
                    entry[field] = value
            rows[mv["to"]] = entry
            rows.pop(mv["from"], None)
            removed["bindings:%s" % mv["from"]] = now
            done["bindings_moved"] += 1
        for dr in plan["binding_drops"]:
            if rows.pop(dr["key"], None) is not None:
                removed["bindings:%s" % dr["key"]] = now
                done["bindings_dropped"] += 1
        _write_json(spath, state, indent=2)
    return done


# ------------------------------------------------------------------------------------------------ report

def deletion_candidates(sv, plan):
    """Telegram topics the owner may delete: aliases (the task has another topic now), orphans, and the dead
    records that still point somewhere. Nothing here is ever deleted by this script."""
    out = []
    for m in plan["merge"]:
        for pair in m["aliases"]:
            out.append({"topic": pair, "why": "alias of task '%s' (kept topic %s)" % (m["key"][:50], mask(*m["canonical"]))})
    # Topics of a task that already have one topic and are still recorded nowhere else need no action.
    for o in sv["orphans"]:
        out.append({"topic": (o["chat"], o["thread"]), "why": o["why"]})
    seen, uniq = set(), []
    for c in out:
        if c["topic"] in seen or "%s:%s" % c["topic"] in sv["dead"]:
            continue
        seen.add(c["topic"])
        uniq.append(c)
    return uniq


def report(sv, plan, earlier=None, as_json=False):
    cands = deletion_candidates(sv, plan)
    dead_pairs = {tuple(int(x) for x in d.split(":")) for d in sv["dead"] if d.count(":") == 1}
    tasks_before = set()
    for k in set(sv["family"]) | set(sv["registry"]):
        reg = sv["registry"].get(k) if isinstance(sv["registry"].get(k), dict) else {}
        pairs = {(i["chat"], i["thread"]) for i in sv["family"].get(k, [])}
        for item in [reg] + list(reg.get("aliases") or []):
            if item.get("chat") and item.get("thread"):
                pairs.add((int(item["chat"]), int(item["thread"])))
        if len(pairs - dead_pairs) > 1:
            tasks_before.add(k)
    summary = {
        "tasks_with_topics": len(sv["family"]),
        "tasks_with_more_than_one_live_topic": len(tasks_before),
        "registry_entries_to_write": len(plan["merge"]),
        "cards_to_repoint": len(plan["cards"]),
        "bindings_to_move": len(plan["binding_moves"]),
        "bindings_to_drop": len(plan["binding_drops"]),
        "topics_becoming_aliases": sum(len(m["aliases"]) for m in plan["merge"]),
        "dead_references_dropped": sum(len(m["dead"]) for m in plan["merge"]),
        "orphan_topics": len(sv["orphans"]),
        "deletion_candidates": len(cands),
    }
    if earlier:
        old = _load(earlier, {}) or {}
        old_keys = {it["key"] for bucket in (old.get("delete") or {}).values() for it in bucket}
        now_keys = {"%s:%s" % c["topic"] for c in cands}
        summary["earlier_list"] = {"size": len(old_keys), "still_candidates": len(old_keys & now_keys),
                                   "no_longer_candidates": len(old_keys - now_keys),
                                   "new_since": len(now_keys - old_keys)}
    if as_json:
        return json.dumps({"summary": summary,
                           "tasks": [{"task": m["key"], "keep": mask(*m["canonical"]) if m["canonical"] else None,
                                      "aliases": [mask(*p) for p in m["aliases"]],
                                      "dead_dropped": [mask(*p) for p in m["dead"]]} for m in plan["merge"]],
                           "candidates": [{"topic": mask(*c["topic"]), "why": c["why"]} for c in cands]},
                          ensure_ascii=False, indent=2)
    lines = ["summary:"] + ["  %s: %s" % kv for kv in summary.items()]
    lines.append("tasks to merge (kept topic first, then its new aliases):")
    for m in plan["merge"]:
        lines.append("  %-52s keep %s  aliases %s%s" % (
            m["key"][:52], mask(*m["canonical"]) if m["canonical"] else "-",
            " ".join(mask(*p) for p in m["aliases"][:6]) + (" ..+%d" % (len(m["aliases"]) - 6) if len(m["aliases"]) > 6 else ""),
            ("  dead dropped %d" % len(m["dead"])) if m["dead"] else ""))
    lines.append("deletion candidates (for the owner; this script deletes nothing):")
    for c in cands:
        lines.append("  %s  %s" % (mask(*c["topic"]), c["why"]))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default=None,
                    help="the bridge data directory; a dry run defaults to %s, --apply never does" % DEFAULT_DATA)
    ap.add_argument("--dead", action="append", default=None, help="JSON list of chat:thread, or a cleanup inventory")
    ap.add_argument("--earlier", help="an earlier topic-cleanup inventory to reconcile the candidate list with")
    ap.add_argument("--apply", action="store_true", help="write the registry and the cards")
    ap.add_argument("--bindings", action="store_true", help="with --apply, also move state.json bindings (bridge stopped)")
    ap.add_argument("--force", action="store_true", help="--bindings even if state.json changed in the last 10 s")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        _topics()
    except ImportError as exc:
        raise SystemExit("rigcore.topics is not importable (%s) - install the rigcore release that carries it first" % exc)
    if args.apply and not args.data_dir:
        raise SystemExit("--apply needs --data-dir spelled out: it writes there, and a default must never be a live directory")
    args.data_dir = args.data_dir or DEFAULT_DATA
    dead_files = args.dead if args.dead is not None else [p for p in DEFAULT_DEAD if os.path.exists(p)]
    sv = survey(args.data_dir, dead_files)
    plan = make_plan(sv)
    print(report(sv, plan, earlier=args.earlier, as_json=args.json))
    if not args.apply:
        print("dry run: nothing written. --apply writes the registry and the cards; add --bindings (bridge stopped) for state.json.")
        return 0
    empty = not (plan["merge"] or plan["cards"] or (args.bindings and (plan["binding_moves"] or plan["binding_drops"])))
    if empty:
        print("nothing to do (already merged).")
        return 0
    if args.bindings and not args.force:
        age = time.time() - os.path.getmtime(os.path.join(args.data_dir, "state.json"))
        if age < 10:
            raise SystemExit("state.json changed %.0f s ago - the bridge is running; stop it first (or --force)" % age)
    done = apply_plan(args.data_dir, sv, plan, with_bindings=args.bindings)
    print("applied: %s" % json.dumps(done))
    return 0


if __name__ == "__main__":
    sys.exit(main())
