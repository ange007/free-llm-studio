# -*- coding: utf-8 -*-
"""Put the idle tasks back to work, now that the lanes answer again.

Measured before this: of six rooms, one had done real work (`vicus-admin-54`, whose task file carries the
green line), one was wedged on a fallback alias for a day (`kontrl-tariff-34`, fixed and now running), and
four had produced nothing at all - their task files are untouched since the day they were written. The
common cause was the gateway: a lane group of one deployment answering "No deployments available".

`dispatch_task` refuses politely when a project already has a live room or when the gateway has no lane, so
this is safe to run against the whole list; the refusals are printed as they come.
"""
import json
import os
import urllib.error
import urllib.request

PANEL = os.environ.get("PANEL", "http://127.0.0.1:8099")
WANTED = [
    ("poster-gen-01-warnings-in-the-png", "components/poster-gen"),
    ("foundation-i18n-15-locales-in-the-boot-bundle", "libs/@foundation"),
]

for task, project in WANTED:
    payload = json.dumps({"action": "dispatch", "task": task, "project": project}).encode()
    request = urllib.request.Request(PANEL + "/api/dash/task", data=payload, method="POST",
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=300) as answer:
            body = json.load(answer)
            print("  %-46s HTTP %s  %s" % (task[:46], answer.status,
                                           json.dumps(body, ensure_ascii=False)[:200]))
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8")[:220]
        print("  %-46s HTTP %s  %s" % (task[:46], error.code, raw))
    except Exception as error:                                     # noqa: BLE001
        print("  %-46s failed: %s" % (task[:46], str(error)[:120]))
