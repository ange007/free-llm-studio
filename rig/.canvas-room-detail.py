# -*- coding: utf-8 -*-
"""The two rooms that are not finished, in detail: how many events, how many errors, and the last words.

The parameters are `kind` and `sort_order` - the first version of this asked for `kind__eq`, which the API
ignores, so it printed the *first* two events of each room and called them errors.
"""
import io
import json
import os
import re
import urllib.request

ENV = "/opt/stacks/oh-telegram/.env"
ROOMS = os.environ.get("ROOMS", "").split(",")


def env_value(name):
    for line in io.open(ENV, encoding="utf-8"):
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


BASE = os.environ.get("CANVAS_BASE", "http://127.0.0.1:8000").rstrip("/")
KEY = env_value("CANVAS_SESSION_KEY") or env_value("LOCAL_BACKEND_API_KEY")


def get(path):
    request = urllib.request.Request(BASE + path)
    request.add_header("X-Session-API-Key", KEY)
    with urllib.request.urlopen(request, timeout=40) as answer:
        return json.load(answer)


def one_line(value, width=260):
    return re.sub(r"\s+", " ", json.dumps(value, ensure_ascii=False) if not isinstance(value, str)
                  else value)[:width]


for ident in [r.strip() for r in ROOMS if r.strip()]:
    info = get("/api/conversations/%s" % ident)
    tags = info.get("tags") or {}
    print("== %s  %s" % (ident[:8], str(info.get("title") or "")[:60]))
    print("   run=%s  agent=%s  iterations_max=%s  updated=%s"
          % (info.get("execution_status"), info.get("agent_state"), info.get("max_iterations"),
             info.get("updated_at")))
    print("   task=%s  project=%s" % (tags.get("task") or "-", tags.get("project") or "-"))
    work = (info.get("workspace") or {})
    print("   working_dir=%s" % (work.get("working_dir") or work.get("host_path") or "-"))
    metrics = info.get("metrics") or {}
    usage = metrics.get("accumulated_token_usage") or {}
    print("   cost=%s  tokens in/out=%s/%s"
          % (metrics.get("accumulated_cost"), usage.get("prompt_tokens"), usage.get("completion_tokens")))

    total = get("/api/conversations/%s/events/count" % ident)
    print("   events: %s" % one_line(total, 120))
    for kind in ("AgentErrorEvent", "ConversationErrorEvent", "PauseEvent", "MessageEvent"):
        try:
            count = get("/api/conversations/%s/events/count?kind=%s" % (ident, kind))
            print("   %-24s %s" % (kind, one_line(count, 80)))
        except Exception as error:                                # noqa: BLE001
            print("   %-24s could not be counted (%s)" % (kind, str(error)[:60]))

    for kind in ("AgentErrorEvent", None):
        query = "/api/conversations/%s/events/search?limit=3&sort_order=timestamp_desc" % ident
        if kind:
            query += "&kind=" + kind
        try:
            found = get(query)
        except Exception as error:                                # noqa: BLE001
            print("   the %s search failed: %s" % (kind or "latest", str(error)[:80]))
            continue
        items = found.get("items") if isinstance(found, dict) else found
        print("   --- %s (%d) ---" % (kind or "the last events", len(items or [])))
        for event in items or []:
            stamp = str(event.get("timestamp") or "")[:19]
            what = event.get("kind") or event.get("type") or "?"
            body = (event.get("error") or event.get("content") or event.get("action")
                    or event.get("observation") or event.get("message") or event)
            print("   %s %-22s %s" % (stamp, str(what)[:22], one_line(body)))
    print()
