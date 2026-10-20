# -*- coding: utf-8 -*-
"""The last steps a room actually took: newest events first, one line each.

The filter is `kind__eq` and the order is `sort_order=TIMESTAMP_DESC` - the names the bridge uses and the
API accepts; `kind=` is silently ignored (it answers 0 for everything) and `timestamp_desc` in lower case
is a 422.
"""
import io
import json
import os
import re
import urllib.request

ENV = "/opt/stacks/oh-telegram/.env"
ROOM = os.environ.get("ROOM", "")
HOW_MANY = int(os.environ.get("HOW_MANY", "12"))
BASE = os.environ.get("CANVAS_BASE", "http://127.0.0.1:8000").rstrip("/")


def env_value(name):
    for line in io.open(ENV, encoding="utf-8"):
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


KEY = env_value("CANVAS_SESSION_KEY")


def get(path):
    request = urllib.request.Request(BASE + path)
    request.add_header("X-Session-API-Key", KEY)
    with urllib.request.urlopen(request, timeout=60) as answer:
        return json.load(answer)


def flat(value, width=300):
    return re.sub(r"\s+", " ", value if isinstance(value, str) else json.dumps(value,
                                                                              ensure_ascii=False))[:width]


found = get("/api/conversations/%s/events/search?limit=%d&sort_order=TIMESTAMP_DESC" % (ROOM, HOW_MANY))
items = found.get("items") if isinstance(found, dict) else found
print("  %d event(s), newest first" % len(items or []))
for event in items or []:
    stamp = str(event.get("timestamp") or "")[11:19]
    kind = str(event.get("kind") or "?")
    who = str(event.get("source") or "")
    body = ""
    if event.get("llm_message"):
        content = (event["llm_message"] or {}).get("content")
        if isinstance(content, list):
            body = " ".join(str(part.get("text") or "") for part in content if isinstance(part, dict))
        else:
            body = str(content or "")
        calls = (event["llm_message"] or {}).get("tool_calls") or []
        if calls:
            body += " | tools: " + ", ".join(str((c.get("function") or {}).get("name")) for c in calls)
    elif event.get("action"):
        body = flat(event["action"])
    elif event.get("observation"):
        body = flat(event["observation"])
    elif event.get("error"):
        body = flat(event["error"])
    else:
        body = flat({k: v for k, v in event.items()
                     if k not in ("id", "timestamp", "parent_id", "kind", "source")})
    print("  %s %-22s %-11s %s" % (stamp, kind[:22], who[:11], flat(body, 240)))
