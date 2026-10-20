#!/usr/bin/env python3
"""Score the condenser's summaries against what the room had on record and did next, per model that wrote them.

rig-canvas-2026-10-04-the-weakest-model-decides-what-the-room-remembers (4). Read-only. Runs on CT 109 with plain python3
(stdlib only) over the canvas conversations' event files; the model behind each summary is the gateway's own record of the call
(`LiteLLM_SpendLogs.request_id` = the condensation's `llm_response_id`), handed in as a TSV:

    ssh root@<hypervisor> "pct exec 104 -- su - postgres -c 'psql -d litellm -At -F ,'" < rig/condense-summary-eval.sql > models.csv
    # (the gateway container prints a banner first: keep the lines that have two commas)
    grep -E '^[^,]+,[^,]+,[^,]+$' models.csv | tr , '\t' > models.tsv
    tar c -C rig condense-summary-eval.py -C ../devtools-stacks/rig-core/rigcore/common summarycheck.py \
        | ssh root@<hypervisor> "pct exec 109 -- tar x -C /tmp"     # models.tsv goes the same way
    ssh root@<hypervisor> "pct exec 109 -- python3 /tmp/condense-summary-eval.py --summarycheck /tmp/summarycheck.py --models /tmp/models.tsv"

(`--models` may be left out: every summary is then "unknown".) For each condensation it scores four things:

* task drift: the task id of the brief is missing from the summary (the same test the bridge runs after a condensation:
  `rigcore.common.summarycheck.lost`, loaded from `--summarycheck`, default the file next to this repo's rigcore);
* lost check / branch: the DONE WHEN anchor (the spec or command) or the task branch is missing;
* lost open items: the share of the items still open at that moment (task-tracker items not done, `- [ ]` lines of the plan file as
  the room last saw it) whose words do not survive;
* lost file names: of the files the room had already touched and touches again in its next `--next` actions, the share whose file
  name is not in the summary (the re-reads it paid for).

Per model it prints the count and the shares, plus a few drift examples. `--json FILE` keeps every row.
"""
import argparse
import collections
import glob
import importlib.util
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SUMMARYCHECK = os.path.join(HERE, "..", "devtools-stacks", "rig-core", "rigcore", "common", "summarycheck.py")
ROOTS = ["/root/.openhands-canvas/agent-canvas/conversations", "/root/.openhands-canvas/agent-canvas/retired"]
BRANCH = re.compile(r"(?:[Tt]ask branch|Branch state):?\s*`([^`]+)`")
CAT_N = re.compile(r"^\s*\d+\t", re.M)


def load_summarycheck(path):
    spec = importlib.util.spec_from_file_location("summarycheck", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_models(path):
    out = {}
    for line in open(path, encoding="utf-8") if path else ():
        parts = line.rstrip("\n").split("\t")
        if len(parts) >= 3:
            out[parts[0]] = (parts[1].split("/", 1)[-1], parts[2])
    return out


def has_condensation(path):
    try:
        with open(path, "rb") as fh:
            fh.seek(-80, 2)
            return b"Condensation" in fh.read()
    except OSError:
        return False


def text_of(event):
    message = event.get("llm_message") or {}
    return " ".join(str(c.get("text") or "") for c in message.get("content") or [] if isinstance(c, dict))


def obs_text(event):
    content = (event.get("observation") or {}).get("content") or []
    return "\n".join(str(c.get("text") or "") for c in content if isinstance(c, dict))


def branches_before(users, stamp):
    """Every task branch the user messages before `stamp` name, newest last. A brief carries the branch of an earlier attempt
    beside the current one, so the summary counts as having the branch when it names any of them."""
    return [b for u in users if u["timestamp"] < stamp for b in BRANCH.findall(text_of(u))]


def plan_state(events, sc):
    """The `- [ ]` lines of the room's plan file as the room last saw or wrote it, from its own file_editor calls."""
    text, views = "", {}
    for e in events:
        kind = e.get("kind")
        if kind == "ActionEvent" and e.get("tool_name") == "file_editor":
            a = e.get("action") or {}
            path = str(a.get("path") or "")
            if not os.path.basename(path).startswith("PLAN-"):
                continue
            cmd = a.get("command")
            if cmd == "create":
                text = str(a.get("file_text") or "")
            elif cmd == "str_replace" and text:
                text = text.replace(str(a.get("old_str") or ""), str(a.get("new_str") or ""), 1)
            elif cmd == "view" and not a.get("view_range"):
                views[e.get("tool_call_id")] = True
        elif kind == "ObservationEvent" and views.pop(e.get("tool_call_id"), False):
            body = obs_text(e)
            if "- [" in body:
                text = CAT_N.sub("", body)
    return sc.open_lines(text)


def touched(events):
    """[(index, path)] of the files the room looked at or changed through file_editor."""
    return [(i, str(e["action"].get("path") or "")) for i, e in enumerate(events)
            if e.get("kind") == "ActionEvent" and e.get("tool_name") == "file_editor" and isinstance(e.get("action"), dict)
            and e["action"].get("path")]


def lost_files(summary, events, at, window):
    """(needed, lost): files touched before `at` and again within the next `window` actions, and those whose name the summary lacks."""
    seen = {p for i, p in touched(events[:at])}
    after, actions = set(), 0
    for e in events[at + 1:]:
        if e.get("kind") != "ActionEvent":
            continue
        actions += 1
        if actions > window:
            break
        a = e.get("action") or {}
        if e.get("tool_name") == "file_editor" and isinstance(a, dict) and a.get("path"):
            after.add(str(a["path"]))
    needed = sorted(p for p in after & seen if "/PLAN-" not in p)
    return needed, [p for p in needed if os.path.basename(p) not in summary]


def score_conversation(folder, models, sc, window):
    files = sorted(glob.glob(os.path.join(folder, "events", "event-*.json")))
    events = []
    for f in files:
        try:
            events.append(json.load(open(f, encoding="utf-8")))
        except (OSError, ValueError):
            continue
    users = [e for e in events if e.get("kind") == "MessageEvent" and e.get("source") == "user"]
    brief = text_of(users[0]) if users else ""
    rows = []
    for i, e in enumerate(events):
        if e.get("kind") != "Condensation" or not e.get("summary"):
            continue
        before = events[:i]
        named = branches_before(users, e["timestamp"])
        items = list(dict.fromkeys(sc.tracker_items(before) + plan_state(before, sc)))
        facts = sc.block_facts(brief, named[-1] if named else "", items)
        gone = sc.lost(e["summary"], facts)
        if any(b in e["summary"] for b in named):
            gone.pop("branch", None)
        needed, missing = lost_files(e["summary"], events, i, window)
        model, group = models.get(e.get("llm_response_id"), ("unknown", "unknown"))
        kept_items = (1 - len(gone.get("items", [])) / len(facts["items"])) if facts["items"] else None
        rows.append({"conversation": os.path.basename(folder)[:8], "at": e["timestamp"], "model": model, "group": group,
                     "chars": len(e["summary"]), "task_id": facts["task"], "branch": facts["branch"], "has_id": bool(facts["task"]), "drift": "task" in gone,
                     "has_check": bool(facts["anchors"]), "check_lost": "check" in gone,
                     "has_branch": bool(facts["branch"]), "branch_lost": "branch" in gone,
                     "items": len(facts["items"]), "items_kept": kept_items,
                     "needed_files": len(needed), "files_lost": len(missing), "lost_names": [os.path.basename(p) for p in missing][:5],
                     "context": " ".join(e["summary"].split())[:170]})
    return rows


def share(rows, flag, of):
    base = [r for r in rows if r[of]]
    return ("%3d%%" % round(100 * sum(1 for r in base if r[flag]) / len(base)) + " of %-3d" % len(base)) if base else "   -       "


def mean(rows, key, of):
    base = [r[key] for r in rows if r[of]]
    return sum(base) / len(base) if base else None


def report(rows):
    by = collections.defaultdict(list)
    for r in rows:
        by[r["model"]].append(r)
    by["ALL"] = rows
    print("%-34s %4s | %-12s | %-12s | %-12s | %-12s | %-13s" % ("summary written by", "n", "task id lost", "check lost", "branch lost",
                                                                  "items lost", "file names lost"))
    for model, group in sorted(by.items(), key=lambda kv: (kv[0] == "ALL", -len(kv[1]))):
        kept = mean(group, "items_kept", "items")
        files = [r for r in group if r["needed_files"]]
        lost_share = sum(r["files_lost"] for r in files) / max(1, sum(r["needed_files"] for r in files))
        print("%-34s %4d | %-12s | %-12s | %-12s | %-12s | %-13s" % (
            model[:34], len(group), share(group, "drift", "has_id"), share(group, "check_lost", "has_check"),
            share(group, "branch_lost", "has_branch"), ("%3d%% of %-3d" % (round(100 * (1 - kept)), sum(1 for r in group if r["items"]))) if kept is not None else "   -       ",
            ("%3d%% of %-3d" % (round(100 * lost_share), sum(r["needed_files"] for r in files))) if files else "   -       "))
    print("\n(shares are of the condensations the fact exists for: 'of N' counts them; file names are counted per file)")
    lanes = collections.Counter((r["group"], r["model"]) for r in rows)
    print("lanes: " + ", ".join("%s/%s %d" % (g, m, n) for (g, m), n in lanes.most_common(8)))
    with_id = collections.Counter(r["conversation"] for r in rows if r["has_id"])
    print("rooms: %d with condensations; the task id exists for %d rooms, the three largest hold %d of its %d rows"
          % (len({r["conversation"] for r in rows}), len(with_id), sum(n for _, n in with_id.most_common(3)), sum(with_id.values())))
    print("drift examples (the opening of a summary without its task id):")
    for r in [r for r in rows if r["drift"]][:5]:
        print("  %s %s %s: %s" % (r["conversation"], r["at"][:16], r["model"], r["context"]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", action="append", help="a conversations directory (default: live and retired)")
    ap.add_argument("--models", help="TSV: request_id, model, model_group")
    ap.add_argument("--summarycheck", default=SUMMARYCHECK)
    ap.add_argument("--next", type=int, default=25, help="actions after a condensation that count as 'what the room did next'")
    ap.add_argument("--since", default="", help="only condensations at or after this timestamp prefix, e.g. 2026-10-08")
    ap.add_argument("--current-since", default="2026-10-08", help="start of the setup as it is now (lane 10-06, digest prompt 10-08)")
    ap.add_argument("--json", help="write every scored condensation here")
    args = ap.parse_args()
    sc = load_summarycheck(args.summarycheck)
    models = read_models(args.models)
    rows = []
    for root in args.root or ROOTS:
        for folder in sorted(glob.glob(os.path.join(root, "*"))):
            if any(has_condensation(f) for f in glob.glob(os.path.join(folder, "events", "event-*.json"))):
                rows += [r for r in score_conversation(folder, models, sc, args.next) if r["at"] >= args.since]
    if not rows:
        print("no condensations found")
        return 1
    print("=== every condensation (%d) ===" % len(rows))
    report(rows)
    today = [r for r in rows if r["at"] >= args.current_since]
    if today and len(today) < len(rows):
        print("\n=== since %s: the condense lane with the FILES_READ/COMMANDS_RUN prompt (%d) ===" % (args.current_since, len(today)))
        report(today)
    if args.json:
        json.dump(rows, open(args.json, "w", encoding="utf-8"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
