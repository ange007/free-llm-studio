# -*- coding: utf-8 -*-
"""Press the panel's own "raise the demo" button and print what it answers."""
import json
import os
import urllib.error
import urllib.request

NAME = os.environ.get("NAME", "pie-js-demo")
SUBDIR = os.environ.get("SUBDIR", "components/pie-js/examples")

payload = json.dumps({"action": "up", "name": NAME, "subdir": SUBDIR, "kind": "static"}).encode()
request = urllib.request.Request("http://127.0.0.1:8099/api/dash/demo", data=payload, method="POST",
                                 headers={"Content-Type": "application/json"})
try:
    with urllib.request.urlopen(request, timeout=900) as answer:
        print("HTTP", answer.status)
        print(json.dumps(json.load(answer), ensure_ascii=False)[:900])
except urllib.error.HTTPError as error:
    print("HTTP", error.code, error.read().decode()[:600])
except Exception as error:                                         # noqa: BLE001
    print("failed:", str(error)[:300])
