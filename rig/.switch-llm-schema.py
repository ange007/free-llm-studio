# -*- coding: utf-8 -*-
"""What does `switch_llm` actually accept, and does this room support a runtime switch?

It answered 200 twice and changed nothing, so either the payload key is wrong and ignored, or the field I
am reading back is a snapshot from creation rather than the live configuration.
"""
import io
import json
import os
import urllib.request

ENV = "/opt/stacks/oh-telegram/.env"
BASE = os.environ.get("CANVAS_BASE", "http://127.0.0.1:8000").rstrip("/")
ROOM = os.environ.get("ROOM", "")


def env_value(name):
    for line in io.open(ENV, encoding="utf-8"):
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


KEY = env_value("CANVAS_SESSION_KEY")


def get(path):
    request = urllib.request.Request(BASE + path)
    request.add_header("X-Session-API-Key", KEY)
    with urllib.request.urlopen(request, timeout=40) as answer:
        return json.load(answer)


spec = get("/openapi.json")
path = spec["paths"]["/api/conversations/{conversation_id}/switch_llm"]["post"]
schema = ((path.get("requestBody") or {}).get("content") or {}).get("application/json", {}).get("schema", {})
print("  request schema: %s" % json.dumps(schema)[:300])
ref = schema.get("$ref")
if ref:
    name = ref.split("/")[-1]
    body = spec["components"]["schemas"][name]
    print("  %s: required=%s" % (name, body.get("required")))
    for field, detail in (body.get("properties") or {}).items():
        print("    %-24s %s" % (field, json.dumps(detail)[:160]))
print("  responses: %s" % list((path.get("responses") or {}).keys()))

if ROOM:
    info = get("/api/conversations/%s" % ROOM)
    print("  supports_runtime_model_switch: %s" % info.get("supports_runtime_model_switch"))
    print("  current_model_id             : %s" % info.get("current_model_id"))
    print("  available_models             : %s" % (info.get("available_models") or [])[:8])
    llm = (info.get("agent") or {}).get("llm") or {}
    print("  agent.llm.model              : %s" % llm.get("model"))
    print("  agent.llm keys               : %s" % sorted(llm.keys())[:14])
