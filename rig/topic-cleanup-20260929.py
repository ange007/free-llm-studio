#!/usr/bin/env python3
"""One-off cleanup: a Telegram topic must be a task, not an attempt.

Owner decision 2026-09-29: reviewers, sub-agents, fix rounds and handover
continuations must not have their own forum topics. Delete every duplicate
and everything that no longer traces back to a live task, keeping exactly
one topic per task (its latest attempt, or the topic of a currently
running room).

Run on devtools 109, inside the studio-bridge container's data volume
(state.json, run-snapshots/*.goal.json live there), with network access
to api.telegram.org (the container already has it - it's the bridge's own
bot). Reads TG_BOT_TOKEN from the bridge's own .env; never prints it.

Modes (see docs/TASKS for the run log):
  inventory       read-only. Classify every binding, write --out (default
                  /root/topic-cleanup-20260929.json), print counts.
  delete          read --out, call deleteForumTopic for everything still
                  classified DELETE and not yet marked done. Throttled,
                  honours 429 retry_after, resumable (progress lives in
                  --out itself), treats TOPIC_ID_INVALID/not-found as
                  already gone.
  prune-bindings  read --out, drop the DELETE-classified binding keys
                  (only ones the delete pass marked done or already-gone)
                  from state.json. Run this only while the bridge is
                  stopped; it writes a timestamped backup first.

Classification. The owner's plan describes resolving a topic's conversation
from STATE["bindings"][key]["conversation_id"] alone. Measured live (this run,
956 bindings): only 3 of 955 topic bindings actually carry conversation_id -
bind() sets it, but create_topic() (via set_topic_label()) does not, and most
rooms today are panel-dispatched: room_topic_target() creates their topic and
records the (chat, thread) in the room's own *card* record
(run-snapshots/cards/<cid>.json -> "topic": {"chat", "thread"}), never in
STATE["bindings"]. Trusting bindings alone would classify ~650 live task
topics as "no_cid" and delete them. So a topic's conversation_id here is
bindings[key]["conversation_id"] OR the reverse of card "topic" (whichever
resolves); this was checked against a sample of the "genuinely no cid either
way" bucket - 658/669 are bot-generated "room <8hex>" placeholders that were
created and never bound to anything, the rest are stale reviewer/duplicate
topics whose task is separately kept under another key. See the run's actual
printed counts for this pass, not the figures in the owner's evidence (that
snapshot is hours old and this rig had ~50 rooms turn over since).

  bindings keyed "<chat>" (no ":")        -> KEEP  (chat root/General, not
                                                      a forum topic at all)
  bindings keyed "<chat>:<thread>", resolved cid = binding.conversation_id or
  reverse-card-lookup:
    no resolved cid                         -> DELETE (no_cid)
    resolved cid has no *.goal.json         -> DELETE (no_record: reviewer,
    (i.e. only a .goal.json.gone, or none)     sub-agent, fix round, dead
                                                room, or a continuation that
                                                got its own topic)
    resolved cid's goal record has no
    project/title                           -> DELETE (untitled: alive but
                                                no task identity to group by)
    otherwise: group by (project, title).
      keep the one bound to the task's running room (state["rooms"],
      why in {"running","new"}, most recent "adopted"); else the one that
      /var/lib/review-server/actions.log's "room branch continues prior
      attempt X -> continuing TASK's own branch (previous attempt Y)" lines
      show as the newest attempt for that task; else the one whose goal
      record has the newest mtime (last resort - no goal record carries an
      explicit created_at, and not every task has a logged continuation).
      -> KEEP exactly one, DELETE the rest (dup)
"""
import argparse
import json
import os
import sys
import time
import urllib.request
import urllib.error
from collections import defaultdict

DATA_DIR = "/opt/stacks/studio-bridge/data"
ENV_FILE = "/opt/stacks/studio-bridge/.env"
STATE_FILE = os.path.join(DATA_DIR, "state.json")
SNAP_DIR = os.path.join(DATA_DIR, "run-snapshots")
CARD_DIR = os.path.join(SNAP_DIR, "cards")
ACTIONS_LOG = "/var/lib/review-server/actions.log"
DEFAULT_OUT = "/root/topic-cleanup-20260929.json"


def load_env(path):
    env = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            env[k.strip()] = v.strip()
    return env


def task_key(row):
    proj = row.get("project") or (row.get("projects") or [None])[0]
    title = row.get("title") or row.get("task")
    if not title:
        return None
    return (proj, title)


def load_goals():
    goals = {}
    for name in os.listdir(SNAP_DIR):
        if not name.endswith(".goal.json"):
            continue
        cid = name[: -len(".goal.json")]
        path = os.path.join(SNAP_DIR, name)
        with open(path, encoding="utf-8") as fh:
            row = json.load(fh)
        row["_mtime"] = os.path.getmtime(path)
        goals[cid] = row
    return goals


def load_card_topic_map():
    """(chat, thread) -> cid, for rooms room_topic_target() gave their own topic without ever

    going through bind() - the card record is the only place that association lives."""
    out = {}
    if not os.path.isdir(CARD_DIR):
        return out
    for name in os.listdir(CARD_DIR):
        if not name.endswith(".json"):
            continue
        cid = name[: -len(".json")]
        try:
            with open(os.path.join(CARD_DIR, name), encoding="utf-8") as fh:
                row = json.load(fh)
        except (json.JSONDecodeError, OSError):
            continue
        topic = row.get("topic") or {}
        chat, thread = topic.get("chat"), topic.get("thread")
        if chat and thread:
            out["%s:%s" % (chat, thread)] = cid
    return out


def load_attempt_chain():
    """cid[:8] -> timestamp string, for every cid actions.log logged as the newer side of a

    'continues prior attempt' branch link (the log only ever names the 8-char prefix).
    Higher timestamp = later attempt."""
    out = {}
    if not os.path.isfile(ACTIONS_LOG):
        return out
    with open(ACTIONS_LOG, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if "continues prior attempt" not in line:
                continue
            ts, _, rest = line.partition(" room branch continues prior attempt ")
            if not rest:
                continue
            cid8 = rest.split(None, 1)[0].strip()
            ts = ts.strip()
            if cid8 and (cid8 not in out or ts > out[cid8]):
                out[cid8] = ts
    return out


def running_cid_by_task(state, goals):
    rooms = state.get("rooms", {})
    out = {}
    for rv in rooms.values():
        if rv.get("why") not in ("running", "new"):
            continue
        cid = rv.get("conversation_id")
        if not cid:
            continue
        row = goals.get(cid)
        tk = task_key(row) if row else None
        if not tk:
            title = rv.get("title")
            proj = (rv.get("projects") or [None])[0]
            tk = (proj, title) if title else None
        if not tk:
            continue
        adopted = rv.get("adopted") or ""
        cur = out.get(tk)
        if cur is None or adopted > cur[1]:
            out[tk] = (cid, adopted)
    return {k: v[0] for k, v in out.items()}


def classify(state, goals):
    bindings = state.get("bindings", {})
    card_topic_map = load_card_topic_map()
    attempt_chain = load_attempt_chain()
    root_keep, no_cid, no_record, untitled = [], [], [], []
    task_bound = []
    for key, b in bindings.items():
        if ":" not in key:
            root_keep.append({"key": key, "topic_name": b.get("topic_name")})
            continue
        cid = b.get("conversation_id") or card_topic_map.get(key)
        topic_name = b.get("topic_name")
        if not cid:
            no_cid.append({"key": key, "topic_name": topic_name})
            continue
        row = goals.get(cid)
        if row is None:
            no_record.append({"key": key, "topic_name": topic_name, "conversation_id": cid})
            continue
        tk = task_key(row)
        item = {"key": key, "topic_name": topic_name, "conversation_id": cid,
                "task_key": tk, "goal_mtime": row.get("_mtime")}
        if tk is None:
            untitled.append(item)
        else:
            task_bound.append(item)

    by_task = defaultdict(list)
    for it in task_bound:
        by_task[it["task_key"]].append(it)

    running = running_cid_by_task(state, goals)
    keep_topics, dup_delete = [], []
    for tk, items in by_task.items():
        run_cid = running.get(tk)
        chosen, via = None, None
        if run_cid:
            chosen = next((it for it in items if it["conversation_id"] == run_cid), None)
            if chosen is not None:
                via = "running_room"
        if chosen is None:
            chained = [it for it in items if it["conversation_id"][:8] in attempt_chain]
            if chained:
                chosen = max(chained, key=lambda it: attempt_chain[it["conversation_id"][:8]])
                via = "attempt_chain"
        if chosen is None:
            chosen = max(items, key=lambda it: it["goal_mtime"] or 0)
            via = "goal_mtime"
        for it in items:
            rec = {"key": it["key"], "topic_name": it["topic_name"],
                   "conversation_id": it["conversation_id"], "task": "%s :: %s" % tk}
            if it is chosen:
                rec["via"] = via
                keep_topics.append(rec)
            else:
                dup_delete.append(rec)

    via_counts = defaultdict(int)
    for it in keep_topics:
        via_counts[it["via"]] += 1

    return {
        "counts": {
            "total_bindings": len(bindings),
            "root_keep": len(root_keep),
            "no_cid_delete": len(no_cid),
            "no_record_delete": len(no_record),
            "untitled_delete": len(untitled),
            "task_bound_total": len(task_bound),
            "distinct_tasks": len(by_task),
            "keep_task_topics": len(keep_topics),
            "dup_delete": len(dup_delete),
            "keep_via": dict(via_counts),
        },
        "keep": {"root": root_keep, "task_topics": keep_topics},
        "delete": {"no_cid": no_cid, "no_record": no_record, "untitled": untitled, "dup": dup_delete},
        "progress": {"deleted_keys": []},
    }


def cmd_inventory(args):
    state = json.load(open(STATE_FILE, encoding="utf-8"))
    goals = load_goals()
    out = classify(state, goals)
    out["generated_at"] = args.now
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2, ensure_ascii=False)
    for k, v in out["counts"].items():
        print("%s: %s" % (k, v))
    print("wrote", args.out)


def tg_call(token, method, **params):
    url = "https://api.telegram.org/bot%s/%s" % (token, method)
    data = json.dumps(params).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            return json.loads(body)
        except ValueError:
            return {"ok": False, "error_code": exc.code, "description": body}


def cmd_delete(args):
    env = load_env(ENV_FILE)
    token = env.get("TG_BOT_TOKEN")
    if not token:
        print("no TG_BOT_TOKEN in %s" % ENV_FILE, file=sys.stderr)
        sys.exit(1)

    with open(args.out, encoding="utf-8") as fh:
        inv = json.load(fh)

    done = set(inv["progress"]["deleted_keys"])
    todo = []
    for bucket in ("no_cid", "no_record", "untitled", "dup"):
        for it in inv["delete"][bucket]:
            if it["key"] not in done:
                todo.append(it)

    print("to delete: %d (already done: %d)" % (len(todo), len(done)))
    deleted = failed = already_gone = 0
    for it in todo:
        chat_s, _, thread_s = it["key"].partition(":")
        chat_id, thread_id = int(chat_s), int(thread_s)
        while True:
            r = tg_call(token, "deleteForumTopic", chat_id=chat_id, message_thread_id=thread_id)
            if r.get("ok"):
                deleted += 1
                break
            desc = str(r.get("description") or "")
            if r.get("error_code") == 429:
                retry = ((r.get("parameters") or {}).get("retry_after")) or 5
                time.sleep(retry + 1)
                continue
            if "TOPIC_ID_INVALID" in desc or "not found" in desc.lower():
                already_gone += 1
                break
            failed += 1
            print("FAILED %s: %s" % (it["key"], desc[:200]), file=sys.stderr)
            break
        done.add(it["key"])
        inv["progress"]["deleted_keys"] = sorted(done)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(inv, fh, indent=2, ensure_ascii=False)
        time.sleep(args.throttle)

    print("deleted: %d, already_gone: %d, failed: %d" % (deleted, already_gone, failed))


def cmd_prune_bindings(args):
    with open(args.out, encoding="utf-8") as fh:
        inv = json.load(fh)
    done = set(inv["progress"]["deleted_keys"])

    to_drop = set()
    for bucket in ("no_cid", "no_record", "untitled", "dup"):
        for it in inv["delete"][bucket]:
            if it["key"] in done:
                to_drop.add(it["key"])

    backup = STATE_FILE + ".bak-topic-cleanup-20260929"
    with open(STATE_FILE, encoding="utf-8") as fh:
        raw = fh.read()
    with open(backup, "w", encoding="utf-8") as fh:
        fh.write(raw)

    state = json.loads(raw)
    bindings = state.get("bindings", {})
    before = len(bindings)
    dropped = 0
    for key in list(bindings.keys()):
        if key in to_drop:
            del bindings[key]
            dropped += 1

    tmp = STATE_FILE + ".tmp-topic-cleanup"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, ensure_ascii=False)
    # verify round-trip before replacing the live file
    with open(tmp, encoding="utf-8") as fh:
        json.load(fh)
    os.replace(tmp, STATE_FILE)

    print("backup: %s" % backup)
    print("bindings before: %d, dropped: %d, after: %d" % (before, dropped, before - dropped))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=DEFAULT_OUT)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_inv = sub.add_parser("inventory")
    p_inv.add_argument("--now", default="2026-09-29")
    p_inv.set_defaults(func=cmd_inventory)

    p_del = sub.add_parser("delete")
    p_del.add_argument("--throttle", type=float, default=3.0)
    p_del.set_defaults(func=cmd_delete)

    p_prune = sub.add_parser("prune-bindings")
    p_prune.set_defaults(func=cmd_prune_bindings)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
