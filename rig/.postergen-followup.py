# -*- coding: utf-8 -*-
"""Send the poster-gen room back to finish what it started: verify the fix and record it.

It made the change (a colour check before `imageColorAllocateAlpha`, and a try/catch around the generation),
then hit `DENIED` from the wrapper on the host, read that as "cannot verify", and stopped. The fix is in the
tree and the task file says nothing - which is the one thing the brief asks for and the one thing missing.

So: one message with the way to verify that works here, and a run. No new room - this one carries the context
of what it already changed.
"""
import json
import urllib.request

BASE = "http://localhost:8000/api/conversations/a2adfd24-f59b-47ff-9517-3e3f8dfde7e6"

TEXT = """Your change is in the tree, but the task is not finished: `poster-gen-01-warnings-in-the-png.md`
has not been written into, and the acceptance is a measurement, not a description.

About the denial you hit: the application host answers through a forced command that refuses shell
metacharacters, so a `|` or `&&` chain comes back as `DENIED`. That is the wrapper, not your code. Verify from
inside the sandbox instead:

1. the demo is already up on port 8401 - `terminal` with
   `curl -s -o /tmp/p.png -w '%{http_code} %{size_download}\\n' 'http://192.168.1.247:8401/ajax.php?action=generate'`
   (a single command, no pipeline);
2. then `terminal` with `head -c 8 /tmp/p.png | xxd` in one call - if it starts `89 50 4e 47` the payload is
   a PNG, and if a `Warning:` line got in front of it, it will not;
3. `terminal` with `grep -c Warning /tmp/p.png` for the same reason from the other side.

Then write into the task file, under a heading of today's date: the command, its printed output, and the two
lines of `Utils.php` you changed with their file:line. That is what closes this task. Do not commit."""


def post(path, body):
    request = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=180) as response:
        return response.status


print("message:", post("/events", {"role": "user", "content": [{"type": "text", "text": TEXT}]}))
print("run:", post("/run", {}))
