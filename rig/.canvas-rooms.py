# -*- coding: utf-8 -*-
"""What every canvas room is doing right now: execution status, model, cost, last words, errors.

The field is `execution_status` (plus `agent_state`), not `status` - the first version of this printed a
column of question marks because it asked for a name this API does not use. The key comes from the
bridge's own `.env` (0600, not mirrored), never from a literal.
"""
import io
import json
import os
import re
import urllib.error
import urllib.request

ENV = "/opt/stacks/oh-telegram/.env"


def env_value(name):
    try:
        for line in io.open(ENV, encoding="utf-8"):
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        return ""
    return ""


BASE = os.environ.get("CANVAS_BASE", "http://127.0.0.1:8000").rstrip("/")
KEY = env_value("CANVAS_SESSION_KEY") or env_value("LOCAL_BACKEND_API_KEY")


def get(path):
    request = urllib.request.Request(BASE + path)
    if KEY:
        request.add_header("X-Session-API-Key", KEY)
        request.add_header("Authorization", "Bearer " + KEY)
    with urllib.request.urlopen(request, timeout=30) as answer:
        return json.load(answer)


try:
    listing = get("/api/conversations/search?limit=40")
except Exception as error:                                        # noqa: BLE001
    raise SystemExit("  the canvas could not be reached at %s: %s" % (BASE, str(error)[:140]))

rooms = listing.get("items") if isinstance(listing, dict) else listing
print("  %d room(s) at %s\n" % (len(rooms or []), BASE))
print("  %-8s %-10s %-11s %-7s %-7s %s" % ("id", "run", "agent", "events", "cost$", "model"))
for room in rooms or []:
    stats = room.get("stats") or {}
    metrics = room.get("metrics") or {}
    cost = metrics.get("accumulated_cost")
    print("  %-8s %-10s %-11s %-7s %-7s %s" % (
        str(room.get("id") or "")[:8],
        str(room.get("execution_status") or "?")[:10],
        str(room.get("agent_state") or "?")[:11],
        stats.get("event_count") if stats.get("event_count") is not None else "?",
        ("%.2f" % cost) if isinstance(cost, (int, float)) else "-",
        str(room.get("current_model_id") or "")[-30:]))

for room in rooms or []:
    ident = str(room.get("id") or "")
    status = str(room.get("execution_status") or "").lower()
    tags = room.get("tags") or {}
    print("\n  == %s  %s  [%s / %s]" % (ident[:8], str(room.get("title") or "")[:52],
                                        status or "?", room.get("agent_state") or "?"))
    if tags:
        print("     task: %s   project: %s" % (tags.get("task") or "-", tags.get("project") or "-"))
    try:
        final = get("/api/conversations/%s/agent_final_response" % ident)
        text = final.get("content") if isinstance(final, dict) else final
        if isinstance(text, list):
            text = " ".join(str(part.get("text") or "") for part in text if isinstance(part, dict))
        print("     last answer: %s" % (re.sub(r"\s+", " ", str(text))[:500] if text else "(empty)"))
    except urllib.error.HTTPError as error:
        print("     no final response: HTTP %s" % error.code)
    except Exception as error:                                    # noqa: BLE001
        print("     no final response: %s" % str(error)[:90])
    # Errors are what the operator actually wants to see.
    try:
        found = get("/api/conversations/%s/events/search?kind__eq=AgentErrorEvent&limit=2" % ident)
        items = found.get("items") if isinstance(found, dict) else found
        for event in (items or [])[:2]:
            blob = re.sub(r"\s+", " ", json.dumps(event, ensure_ascii=False))
            print("     error: %s" % blob[:300])
    except Exception:                                             # noqa: BLE001
        pass
