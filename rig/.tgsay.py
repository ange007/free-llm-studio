# -*- coding: utf-8 -*-
"""Send one operator status into the Telegram chat the bridge already uses.

The bridge posts its own room cards; this is for the summaries that are not about a single room - what was
measured, what was fixed, what is now running. The token comes from the bridge's own env file, and the chat
is the one its bindings name, so there is no second place to keep a secret.
"""
import io
import json
import os
import sys
import urllib.request

ENV = "/opt/stacks/oh-telegram/.env"
CHAT = "-1004363991898"

token = ""
for line in io.open(ENV, encoding="utf-8"):
    if line.startswith("TG_BOT_TOKEN="):
        token = line.split("=", 1)[1].strip()
if not token:
    raise SystemExit("  [!!] no TG_BOT_TOKEN in %s" % ENV)

text = io.open(sys.argv[1], encoding="utf-8").read()
payload = json.dumps({"chat_id": CHAT, "text": text, "parse_mode": "HTML",
                      "disable_web_page_preview": True}).encode()
request = urllib.request.Request("https://api.telegram.org/bot%s/sendMessage" % token,
                                 data=payload, headers={"Content-Type": "application/json"},
                                 method="POST")
with urllib.request.urlopen(request, timeout=30) as response:
    answer = json.load(response)
print("  sent: %s" % answer.get("ok"), (answer.get("description") or ""))
