# -*- coding: utf-8 -*-
"""Put a room back on its lane and let it carry on: pause, switch, verify, resume.

`switch_llm` answered 200 on a *running* room and changed nothing - the agent config it holds is the one
the loop is already using. So the room is paused first, the switch verified against
`ConversationInfo.agent.llm.model`, and only then resumed.

Why it matters: the room was pinned to `litellm_proxy/reasoning-fb1`, a single-deployment alias with no
chain of its own, and spent an hour on "No deployments available ... Try again in 180 seconds", while
`reasoning` - the group that owns the chain - answered in four seconds in the same minute.
"""
import io
import json
import os
import time
import urllib.error
import urllib.request

ENV = "/opt/stacks/oh-telegram/.env"
ROOM = os.environ.get("ROOM", "")
LANE = os.environ.get("LANE", "reasoning")
BASE = os.environ.get("CANVAS_BASE", "http://127.0.0.1:8000").rstrip("/")


def env_value(name):
    for line in io.open(ENV, encoding="utf-8"):
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


KEY = env_value("CANVAS_SESSION_KEY")
GATEWAY = env_value("LITELLM_URL") or "http://192.168.1.162:4000"
GATEWAY_KEY = env_value("LITELLM_KEY")


def call(method, path, payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(BASE + path, data=body, method=method)
    request.add_header("X-Session-API-Key", KEY)
    if body:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=60) as answer:
            raw = answer.read().decode("utf-8")
            return answer.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8")[:200]


def model_now():
    info = call("GET", "/api/conversations/%s" % ROOM)[1]
    return (((info.get("agent") or {}).get("llm") or {}).get("model") or "?",
            str(info.get("execution_status") or "?"))


was, status = model_now()
print("  before: %s  [%s]" % (was, status))

if status.lower() == "running":
    print("  interrupt -> HTTP %s" % call("POST", "/api/conversations/%s/interrupt" % ROOM, {})[0])
    for _ in range(20):
        time.sleep(3)
        _model, status = model_now()
        if status.lower() != "running":
            break
    print("  now %s" % status)

print("  switch_llm -> HTTP %s" % call("POST", "/api/conversations/%s/switch_llm" % ROOM,
                                       {"llm": {"model": "litellm_proxy/" + LANE, "base_url": GATEWAY,
                                                "api_key": GATEWAY_KEY, "usage_id": "agent"}})[0])
model, status = model_now()
print("  after switch: %s  [%s]" % (model, status))
if model.split("/")[-1] != LANE:
    raise SystemExit("  the switch did not take - the room is still on %s, leaving it paused" % model)

code, answer = call("POST", "/api/conversations/%s/goal/resume" % ROOM, {})
if code >= 400:
    code, answer = call("POST", "/api/conversations/%s/run" % ROOM, {})
print("  resume -> HTTP %s %s" % (code, str(answer)[:120]))
time.sleep(6)
model, status = model_now()
print("  final : %s  [%s]" % (model, status))
