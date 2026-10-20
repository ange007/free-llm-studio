"""Why are most canvas conversations standing still?

The owner sees rooms in Telegram that do not move. A status alone does not say why: `finished` can mean "the
work is done and waiting for a person", `error` can mean the model refused once, and `running` can mean a
step has been in flight for an hour. So this prints, per conversation, the status, how long since its last
event, how many steps it took, and the last error the server recorded — which is enough to sort them into
"waiting for a human", "died", and "actually working".
"""
import collections
import json
import time
import urllib.request

BASE = "http://localhost:8000/api"


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=120) as response:
        return json.load(response)


def events(cid, pages=12):
    page, out = None, []
    for _ in range(pages):
        url = "/conversations/%s/events/search?limit=100" % cid
        if page:
            url += "&page_id=" + page
        data = get(url)
        out.extend(data.get("items") or [])
        page = data.get("next_page_id")
        if not page:
            break
    return out


def age(stamp):
    if not stamp:
        return None
    try:
        text = str(stamp).replace("Z", "").split(".")[0]
        seconds = time.mktime(time.strptime(text, "%Y-%m-%dT%H:%M:%S"))
        return time.time() - seconds
    except Exception:                                             # noqa: BLE001
        return None


def human(seconds):
    if seconds is None:
        return "?"
    if seconds < 3600:
        return "%dm" % (seconds / 60)
    if seconds < 86400:
        return "%.1fh" % (seconds / 3600)
    return "%.1fd" % (seconds / 86400)


rows = get("/conversations/search?limit=40")["items"]
print("conversations the server still holds: %d\n" % len(rows))
print("%-9s %-9s %-8s %-6s %-7s %s" % ("id", "status", "last ev", "steps", "tokens", "task / title"))

by_status = collections.Counter()
diagnoses = collections.Counter()

for conv in rows:
    cid = conv["id"]
    status = conv.get("execution_status") or "?"
    by_status[status] += 1
    tag = (conv.get("tags") or {}).get("task") or (conv.get("title") or "")[:40]
    usage = (((conv.get("stats") or {}).get("usage_to_metrics") or {}).get("default") or {}) \
        .get("accumulated_token_usage") or {}
    tokens = usage.get("prompt_tokens") or 0

    try:
        rows_ev = events(cid, pages=3)
    except Exception:                                             # noqa: BLE001
        rows_ev = []

    steps = len([e for e in rows_ev if e.get("kind") == "ActionEvent"])
    last = max([age(e.get("timestamp")) for e in rows_ev if e.get("timestamp")] or [None],
               key=lambda v: -1 if v is None else -v) if rows_ev else None
    errors = [e for e in rows_ev if e.get("kind") in ("AgentErrorEvent", "ConversationErrorEvent")]

    print("%-9s %-9s %-8s %-6d %-7s %s" % (cid[:8], status, human(last), steps,
                                           "%.1fM" % (tokens / 1e6) if tokens else "-", str(tag)[:46]))

    if errors:
        last_error = errors[-1]
        detail = last_error.get("code") or (last_error.get("error") or "")
        print("            last error: %s" % str(detail)[:100])
        diagnoses[str(last_error.get("code") or "tool error")] += 1
    elif status == "finished":
        diagnoses["finished — waiting for a person"] += 1
    elif status == "running":
        diagnoses["running"] += 1
    else:
        diagnoses[status] += 1

print("\nby status: %s" % dict(by_status))
print("why they stand: %s" % dict(diagnoses))
