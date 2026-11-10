"""Retire finished conversations: export the trajectory, then delete - the store is what jammed the canvas today.

Sixteen conversations and seven thousand events took the conversation list from milliseconds to over a hundred seconds, and creation
goes through the same path, so a new task could not start. Restarting cures the symptom; not accumulating cures the cause.

The rules are deliberately timid, because deleting a conversation is not reversible:

  * only `finished` - a paused run may be waiting for a person, and a running one is working;
  * idle for hours, so nothing is retired while its report is still being read;
  * plans named in its goal must have no open items, or the goal must have exhausted its re-drives. A conversation with work left is
    not finished, whatever its status says;
  * the trajectory must save first. No export, no deletion.

Dry by default in the environment: `RETIRE_APPLY=1` is what makes it act.
"""
import importlib.machinery
import importlib.util
import json
import os
import sys
import urllib.request

loader = importlib.machinery.SourceFileLoader("bridge", "/app/bridge.py")
b = importlib.util.module_from_spec(importlib.util.spec_from_loader("bridge", loader))
loader.exec_module(b)
import rigcore.common.mergetruth as _mergetruth  # noqa: E402  - the one reading of "merged" (bridge.py put rigcore on the path)

IDLE_HOURS = float(os.environ.get("RETIRE_IDLE_HOURS", "6"))
APPLY = os.environ.get("RETIRE_APPLY", "0") == "1"
KEEP_LAST = int(os.environ.get("RETIRE_KEEP_LAST", "6"))


def conversations():
    """Ids from the store on disk: the listing endpoint is exactly what we are trying to keep fast."""
    out = b.oh_post("/bash/execute_bash_command",
                    {"command": "ls -t /home/openhands/.openhands/agent-canvas/conversations",
                     "timeout": 40}) or {}
    ids = []
    for raw in str(out.get("stdout") or out.get("output") or "").split():
        flat = raw.strip()
        if len(flat) != 32:
            continue
        ids.append("-".join((flat[:8], flat[8:12], flat[12:16], flat[16:20], flat[20:])))
    return ids


def idle_hours(cid):
    evs = b.fetch_events(cid, limit=1) or []
    if not evs:
        return None
    stamp = str(evs[-1].get("timestamp") or "")[:19]
    try:
        from datetime import datetime, timezone
        when = datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - when).total_seconds() / 3600.0
    except Exception:                                                  # noqa: BLE001
        return None


retired, kept = [], []
ids = conversations()
print("розмов у сховищі: %d, апply=%s" % (len(ids), APPLY))

for position, cid in enumerate(ids):
    try:
        row = b.oh_get("/conversations/" + cid) or {}
    except Exception as e:                                             # noqa: BLE001
        kept.append((cid, "не прочиталась: %s" % str(e)[:50]))
        continue
    status = row.get("execution_status")
    # Впала розмова так само мертва, як завершена, але її варто мати під рукою довше: саме з них я читав,
    # чому падали ланцюги. Тож для `error` і `stuck` тиша мусить бути значно довшою.
    need_idle = IDLE_HOURS
    if status in ("error", "stuck"):
        need_idle = float(os.environ.get("RETIRE_ERROR_HOURS", "24"))
    elif status != "finished":
        kept.append((cid, "статус %s" % status))
        continue
    if position < KEEP_LAST:
        kept.append((cid, "серед %d найновіших" % KEEP_LAST))
        continue
    hours = idle_hours(cid)
    if hours is None or hours < need_idle:
        kept.append((cid, "тиша %s г, треба %.0f" % (
            "?" if hours is None else "%.1f" % hours, need_idle)))
        continue
    goal = b.recall_goal(cid) or {}
    if goal:
        names = b.plan_names(goal.get("objective"))
        left = b.open_plan_items(goal.get("projects"), names)
        spent = int(goal.get("redrives") or 0) >= b.GOAL_REDRIVES
        if left and not spent:
            kept.append((cid, "у плані ще %d пунктів" % left))
            continue
    # Незлита робота не є завершеною, хай статус каже інакше: кнопка злиття живе в розмові й
    # зникає разом із нею. 26.08.2026 так пропала задача vicus - гілка зелена, рев'ю схвалило,
    # злиття не було. Невідомість тут теж вважаємо «несе роботу»: не видалити зайве дешевше.
    if goal and not _mergetruth.is_merged(goal):
        empty = b.branch_is_empty(cid, goal.get("projects"), goal.get("branch"))
        if empty is not True:
            kept.append((cid, "гілка %s не злита" % (goal.get("branch") or "?")))
            continue

    saved = b.save_trajectory(cid)
    if not saved:
        kept.append((cid, "траєкторія не збереглась"))
        continue
    if not APPLY:
        retired.append((cid, "списав би, траєкторія %s" % saved))
        continue
    try:
        request = urllib.request.Request(b.api_base() + "/conversations/" + cid, method="DELETE")
        with urllib.request.urlopen(request, timeout=60) as response:
            retired.append((cid, "видалено %s, траєкторія %s" % (response.status, saved)))
    except Exception as e:                                             # noqa: BLE001
        kept.append((cid, "видалення не вийшло: %s" % str(e)[:50]))

print()
print("списано (%d):" % len(retired))
for cid, why in retired:
    print("  %s %s" % (cid[:8], why))
print("лишено (%d):" % len(kept))
for cid, why in kept[:14]:
    print("  %s %s" % (cid[:8], why))

if retired and APPLY:
    text = ("Прибрав %d завершених розмов, траєкторії збережені в `/data/trajectories`:" % len(retired)
            + chr(10) + chr(10) + chr(10).join("- " + cid[:8] for cid, _ in retired))
    try:
        for chat in list(b.allowed_chats())[:1]:
            b.say(int(chat), text)
    except Exception as e:                                             # noqa: BLE001
        print("повідомлення не пішло:", str(e)[:80])

sys.exit(0)
