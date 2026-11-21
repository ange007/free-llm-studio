# -*- coding: utf-8 -*-
"""One poisonous request must not stop the one behind it. Measured, with the real inbox.

The poison is a JSON **array** where an object was expected, so `request.get` raises `AttributeError` -
the panel writing a list instead of a dict is exactly the class of mistake that used to wedge every
request behind it for ever, because the loop removed the file only after `handle` returned.
"""
import io
import json
import os
import subprocess
import time

INBOX = "/var/lib/provider-requests"
CORNER = os.path.join(INBOX, "poison")
os.makedirs(INBOX, exist_ok=True)

bad = os.path.join(INBOX, "zz-01-poison.json")
good = os.path.join(INBOX, "zz-02-good.json")
io.open(bad, "w", encoding="utf-8").write(json.dumps([{"provider": "groq", "action": "check"}]))
io.open(good, "w", encoding="utf-8").write(json.dumps(
    {"provider": "groq", "action": "check", "written": int(time.time()),
     "why": "queued behind a poisonous request"}))

run = subprocess.run(["/usr/local/bin/provider-apply"], capture_output=True, text=True)
print("  exit %d" % run.returncode)
for line in (run.stdout or "").strip().split("\n"):
    if line.strip().startswith("zz-"):
        print("  | " + line[:160])

print("  inbox now      : %s" % (", ".join(sorted(n for n in os.listdir(INBOX)
                                                  if n.startswith("zz-"))) or "empty"))
print("  poison corner  : %s" % (", ".join(sorted(os.listdir(CORNER))) if os.path.isdir(CORNER)
                                 else "does not exist"))
if os.path.isdir(CORNER):
    for name in sorted(os.listdir(CORNER)):
        if name.endswith(".result.json"):
            answer = json.load(io.open(os.path.join(CORNER, name), encoding="utf-8"))
            print("  the answer left for it: %s" % str(answer.get("error"))[:120])

for folder in (INBOX, CORNER):
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            if name.startswith("zz-"):
                os.unlink(os.path.join(folder, name))
print("  cleaned up")
