"""`rigcore.state.compare` - the dry act plans set against what the live path did (owner, 2026-11-20).

The model plans acts (`act.plan_acts`, `act.plan_closes`) and `producer.log_dry_acts` only says them. Whether the plans are right is read from the world:
the live path (the panel's pages, `room-superseded-close`, the owner) does the same things, and the next snapshots show the result. Each dry plan is
therefore followed for WINDOW_S and judged (a `close_room` alone for CLOSE_ROOM_WINDOW_S: the sweep that closes rooms runs hourly, not on a cache -
2026-11-28):

    agree      the live path did the same act - the effect is in a snapshot within the window (the task file closed, the room gone, the old holder's
               card resolved, the regate measured)
    disagree   the window ended and the live path did not do it (the model would have acted alone)
    live_only  the live path did an act the model had not planned: a closable room gone, a task file closed by rule `a`, a superseded holder's card
               resolved. `regate` leaves no trace in a snapshot, so it is judged for agree/disagree only

A verdict is one row of `shadow.jsonl`, `{cmp, kind, key, at, after_s, build}`, and a `close_room` row also carries the plan's `rule` (done/superseded/orphan),
so a day's close_room disagreements can be read per rule. Once a day (`close_days`) the complete UTC days are counted into one row
each of `dry-summary.jsonl` (kept), and rows of `shadow.jsonl` older than KEEP_DAYS are dropped (`rotate`). The rule that switches the act phase on
is in docs/OPERATOR.md section 8. `observe_plans`, `done`, `summarize_days` are pure; the rest reads and writes the state folder.
"""
import json
import os
from datetime import datetime, timezone

import rigcore.common.filestore as _fs

WINDOW_S = 1800.0                   # how long the live path has to do what the model planned (30 min: the pages run on a cache; the hourly room closer waits CLOSE_ROOM_WINDOW_S)
CLOSE_ROOM_WINDOW_S = 4500.0        # close_room alone waits this long (75 min): the worst case between two starts of `room-superseded-close.timer`
                                    # (devtools-stacks/host-scripts, OnUnitActiveSec=1h, AccuracySec=2min) is 62 min, plus the closer's own hard
                                    # cap (TimeoutStartSec=600, the preview gc included) plus 3 min. Measured on the live host 2026-11-28: 120
                                    # sweeps in 7 days, median 26 s, max 414 s. With the shared 30-min window, 465 of 1386 retained close_room
                                    # disagreements had no sweep start in their window - a false disagreement. The other act kinds keep WINDOW_S.
KEEP_DAYS = 14                      # shadow.jsonl keeps this many days
PENDING_FILE = "dry-pending.json"   # the plans still inside their window, so a restart does not lose them
SUMMARY_FILE = "dry-summary.jsonl"  # one row per complete UTC day: {day, agree, disagree, live_only, total, pct}
SHADOW_FILE = "shadow.jsonl"
VERDICTS = ("agree", "disagree", "live_only")
MAX_ROWS = 100000                   # a runaway guard, the age is the rule


def day_of(at):
    return datetime.fromtimestamp(float(at), timezone.utc).strftime("%Y-%m-%d")


def done(plan, snapshot):
    """True when the effect of `plan` is in `snapshot` (tasks and rooms only; a snapshot is one build)."""
    tasks, rooms, kind, key = snapshot.get("tasks") or {}, snapshot.get("rooms") or {}, plan["kind"], plan["key"]
    if kind == "close_task_file":
        return key not in tasks
    if kind == "close_room":
        return key not in rooms
    if kind == "resolve_card":
        room = rooms.get(plan.get("cid"))
        return room is None or not room.get("card")
    if kind == "regate":
        task = tasks.get(key)
        return task is None or (task.get("reason") or {}).get("code") != "regate_on_base"
    return False


def live_events(prev, snapshot):
    """The acts the live path did between two snapshots, `[(kind, key)]`, whoever planned them: what only the model's plan can tell from a deliberate act."""
    if not prev or "tasks" not in prev or "rooms" not in prev:
        return []
    tasks, rooms, before_tasks, before_rooms = snapshot.get("tasks") or {}, snapshot.get("rooms") or {}, prev["tasks"], prev["rooms"]
    out = []
    for cid, room in before_rooms.items():
        if room.get("close") and cid not in rooms:
            out.append(("close_room", cid))
        if room.get("card") and room.get("task") and not (rooms.get(cid) or {}).get("card"):
            key = "%s/%s" % (room.get("project"), room["task"])
            now_task = tasks.get(key)
            if now_task and now_task.get("holder") != cid:
                out.append(("resolve_card", key))
    for key, task in before_tasks.items():
        if task.get("holder_rule") == "a" and key not in tasks:
            out.append(("close_task_file", key))
    return out


def observe_plans(pending, prev, snapshot, fresh, now, window_s=WINDOW_S, close_room_window_s=CLOSE_ROOM_WINDOW_S):
    """`(pending, rows)` after one more build: `fresh` plans join `pending` (one per kind and key), each is judged `agree` when its effect is in `snapshot` and
    `disagree` when its window ended; a live act nobody planned is `live_only`. `rows` are the verdicts of this build. The window is per kind: `close_room`
    alone waits `close_room_window_s` (the hourly sweep), every other kind `window_s`. A `close_room` verdict row carries the plan's `rule`; the others keep their shape."""
    held = {(p["kind"], p["key"]): p for p in pending}
    for plan in fresh:
        held.setdefault((plan["kind"], plan["key"]), dict(plan, planned_at=now))
    planned = set(held)
    keep, rows = [], []
    for (kind, key), plan in held.items():
        waited = now - plan["planned_at"]
        window = close_room_window_s if kind == "close_room" else window_s
        tagged = {"rule": plan.get("rule")} if kind == "close_room" else {}
        if done(plan, snapshot):
            rows.append(dict({"cmp": "agree", "kind": kind, "key": key, "after_s": int(waited)}, **tagged))
        elif waited >= window:
            rows.append(dict({"cmp": "disagree", "kind": kind, "key": key, "after_s": int(waited)}, **tagged))
        else:
            keep.append(plan)
    for kind, key in live_events(prev, snapshot):
        if (kind, key) not in planned:
            rows.append({"cmp": "live_only", "kind": kind, "key": key, "after_s": 0})
    return keep, rows


def summarize_days(rows):
    """`{day: {agree, disagree, live_only, total, pct}}` of the verdict rows; `pct` is agree over all three (None when there is none)."""
    days = {}
    for row in rows:
        if row.get("cmp") not in VERDICTS or row.get("at") is None:
            continue
        found = days.setdefault(day_of(row["at"]), {"agree": 0, "disagree": 0, "live_only": 0})
        found[row["cmp"]] += 1
    for found in days.values():
        found["total"] = found["agree"] + found["disagree"] + found["live_only"]
        found["pct"] = round(100.0 * found["agree"] / found["total"], 1) if found["total"] else None
    return days


def summary_line(day, found):
    return "dry-compare %s: agree %d, disagree %d, live-only %d of %d (%s%% agree)" % (
        day, found["agree"], found["disagree"], found["live_only"], found["total"], "-" if found["pct"] is None else found["pct"])


# ---- the state folder ------------------------------------------------------------------------------------------------------------------------------------


def load_pending(folder):
    got = _fs.read_json(os.path.join(folder, PENDING_FILE), [], list)
    return [p for p in got if isinstance(p, dict) and p.get("kind") and p.get("key") and p.get("planned_at") is not None]


def track_plans(folder, snapshot, prev, fresh, memory, say=print, window_s=WINDOW_S, close_room_window_s=CLOSE_ROOM_WINDOW_S):
    """One build's comparison: judge the pending plans, write the verdict rows to shadow.jsonl and say each; returns the rows."""
    if "dry_pending" not in memory:
        memory["dry_pending"] = load_pending(folder)
    pending, rows = observe_plans(memory["dry_pending"], prev, snapshot, fresh, float(snapshot["at"]), window_s, close_room_window_s)
    changed = len(pending) != len(memory["dry_pending"]) or bool(fresh)
    memory["dry_pending"] = pending
    for row in rows:
        row = dict(row, at=snapshot["at"], build=snapshot.get("build"))
        _fs.append_jsonl(os.path.join(folder, SHADOW_FILE), row, keep=MAX_ROWS)
        say("dry-compare: %s %s %s" % (row["cmp"], row["kind"], row["key"][:80]))
    if changed:
        _fs.write_json(os.path.join(folder, PENDING_FILE), pending)
    return rows


def read_rows(folder, name=SHADOW_FILE):
    return [row for row in _fs.read_jsonl(os.path.join(folder, name)) if isinstance(row, dict)]


def close_days(folder, now, say=print):
    """Count every complete UTC day (before today's) that has verdicts and no row in dry-summary.jsonl yet; returns the days written."""
    counted = {row.get("day") for row in read_rows(folder, SUMMARY_FILE)}
    today, written = day_of(now), []
    for day, found in sorted(summarize_days(read_rows(folder)).items()):
        if day < today and day not in counted:
            _fs.append_jsonl(os.path.join(folder, SUMMARY_FILE), dict(found, day=day), keep=1000)
            say(summary_line(day, found))
            written.append(day)
    return written


def rotate(folder, now, days=KEEP_DAYS):
    """Drop the rows of shadow.jsonl older than `days` (a row with no time is kept); returns how many went."""
    path = os.path.join(folder, SHADOW_FILE)
    rows = _fs.read_jsonl(path) if os.path.exists(path) else []
    cut = float(now) - days * 86400.0
    kept = [row for row in rows if not (isinstance(row, dict) and row.get("at") is not None and float(row["at"]) < cut)]
    if len(kept) != len(rows):
        _fs.atomic_write(path, "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in kept))
    return len(rows) - len(kept)


def daily(folder, now, memory, say=print):
    """Once per UTC day: count the days that ended (before rotation drops their rows), then rotate. Returns the days counted."""
    today = day_of(now)
    if memory.get("compare_day") == today:
        return []
    written = close_days(folder, now, say)
    gone = rotate(folder, now)
    if gone:
        say("dry-compare: %d row(s) older than %d days dropped from %s" % (gone, KEEP_DAYS, SHADOW_FILE))
    memory["compare_day"] = today
    return written


def close_room_rule_split(rows):
    """`{day: {rule: count}}` of the `close_room` disagreements among verdict `rows`, keyed by the day of each row's `at`; a row missing its `rule` or `at` is skipped."""
    out = {}
    for row in rows:
        if row.get("cmp") != "disagree" or row.get("kind") != "close_room" or row.get("rule") is None or row.get("at") is None:
            continue
        day = day_of(row["at"])
        out.setdefault(day, {})
        out[day][row["rule"]] = out[day].get(row["rule"], 0) + 1
    return out


def _rule_split_text(counts):
    """`(close_room by rule: done 12, superseded 1)` for a `{rule: count}` map, most first then by name, so a line stays one parenthetical a grep can read."""
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return "(close_room by rule: " + ", ".join("%s %d" % (rule, n) for rule, n in ordered) + ")"


def report_days(folder, days=7):
    """The last `days` day rows of dry-summary.jsonl and today's running count, as text for `rig-state --summary`. A day with disagreements names how its close_room ones split by rule."""
    rows = read_rows(folder, SUMMARY_FILE)[-days:]
    raw = read_rows(folder)
    splits = close_room_rule_split(raw)

    def line(day, found, tail=""):
        text = summary_line(day, found)
        if found.get("disagree") and splits.get(day):
            text += " " + _rule_split_text(splits[day])
        return text + tail
    lines = [line(row["day"], row) for row in rows]
    today = summarize_days(raw)
    if today:
        day = max(today)
        if day not in {row.get("day") for row in rows}:
            lines.append(line(day, today[day], " (running)"))
    full = [row for row in rows if row.get("total")]
    total = sum(row["total"] for row in full)
    if total:
        lines.append("last %d day(s): %.1f%% agree of %d comparisons" % (len(full), 100.0 * sum(row["agree"] for row in full) / total, total))
    return "\n".join(lines) or "no dry-plan comparison yet"
