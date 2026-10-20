# -*- coding: utf-8 -*-
"""Resume the vicus room and prove its goal now carries a real budget.

The room stopped at 244 events with `"max_iterations": 10` in its goal. `push_goal` now always sends
`GOAL_ITERATIONS` (200), so a resumed goal should show that instead - which is the only way to tell the fix
worked without waiting for the room to finish again.
"""
import io
import json
import os
import time
import urllib.error
import urllib.request

ROOM = os.environ.get("ROOM", "")
PANEL = "http://127.0.0.1:8099"
CANVAS = "http://127.0.0.1:8000"
ENV = "/opt/stacks/oh-telegram/.env"


def env_value(name):
    for line in io.open(ENV, encoding="utf-8"):
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


KEY = env_value("CANVAS_SESSION_KEY")


def canvas(path):
    request = urllib.request.Request(CANVAS + path)
    request.add_header("X-Session-API-Key", KEY)
    with urllib.request.urlopen(request, timeout=60) as answer:
        return json.load(answer)


def goal_budget():
    """The iteration budget of the room's current goal, read from the newest goal state event."""
    found = canvas("/api/conversations/%s/events/search?limit=60&sort_order=TIMESTAMP_DESC"
                   "&kind__eq=ConversationStateUpdateEvent" % ROOM)
    for event in (found.get("items") if isinstance(found, dict) else found) or []:
        if str(event.get("key")) == "goal" and isinstance(event.get("value"), dict):
            row = event["value"]
            return row.get("max_iterations"), row.get("status"), row.get("iteration")
    return None, None, None


before = canvas("/api/conversations/%s/events/count" % ROOM)
print("  events before: %s   goal budget before: %s" % (before, goal_budget()))

payload = json.dumps({"action": "run", "cid": ROOM}).encode()
request = urllib.request.Request(PANEL + "/api/dash/room", data=payload, method="POST",
                                 headers={"Content-Type": "application/json"})
try:
    with urllib.request.urlopen(request, timeout=300) as answer:
        print("  run -> HTTP %s %s" % (answer.status, json.dumps(json.load(answer))[:160]))
except urllib.error.HTTPError as error:
    print("  run -> HTTP %s %s" % (error.code, error.read().decode("utf-8")[:200]))

time.sleep(40)
print("  events after : %s   goal budget after : %s"
      % (canvas("/api/conversations/%s/events/count" % ROOM), goal_budget()))
print("  status: %s" % canvas("/api/conversations/%s" % ROOM).get("execution_status"))
