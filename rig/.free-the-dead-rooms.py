# -*- coding: utf-8 -*-
"""A finished room that did nothing holds its task for ever. Free two of them and put the work back.

`dispatch_task` refuses with "room a2adfd24 is already on it (finished)" - the check is on the *existence*
of a room tagged with that task, not on whether it produced anything. Measured for these two:

* `poster-gen-01-warnings-in-the-png` - task file untouched since 2026-09-07 20:34, no execution log;
* `foundation-i18n-15-locales-in-the-boot-bundle` - untouched since 2026-09-08 17:35, no execution log;

and neither room has a worktree under `/mnt/mega/.worktrees`, so there is no branch holding work either.
The two rooms that are *not* touched here: `cc68a54e` (vicus-admin-54, whose task file carries the green
line - it did the work) and `48074102` (pie-js, which two agents on the operator's machine are working on
right now; a room on it would collide with them).

The paused `fcca452d` (foundation-test-11) is resumed rather than deleted: 58 events is not much, but the
lanes now answer, and its project only allows one live room - so it gets the chance before its sibling task.
"""
import json
import os
import time
import urllib.error
import urllib.request

PANEL = os.environ.get("PANEL", "http://127.0.0.1:8099")


def post(path, payload):
    request = urllib.request.Request(PANEL + path, data=json.dumps(payload).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=300) as answer:
            return answer.status, json.load(answer)
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8")[:200]
    except Exception as error:                                     # noqa: BLE001
        return 0, str(error)[:160]


for cid, why in (("a2adfd24-f59b-47ff-9517-3e3f8dfde7e6", "finished having done nothing - poster-gen-01"),
                 ("4e2762ab-37b4-4d90-a370-c974516cfde2", "finished having done nothing - foundation-i18n-15")):
    status, body = post("/api/dash/room", {"action": "delete", "cid": cid})
    print("  delete %s (%s) -> HTTP %s %s" % (cid, why, status, json.dumps(body, ensure_ascii=False)[:120]
                                              if not isinstance(body, str) else body))

status, body = post("/api/dash/room", {"action": "run", "cid": "fcca452d-ac46-4ddd-bc6a-080311c3a8f6"})
print("  resume fcca452d... (foundation-test-11) -> HTTP %s %s"
      % (status, json.dumps(body, ensure_ascii=False)[:160] if not isinstance(body, str) else body))

time.sleep(5)
status, body = post("/api/dash/task", {"action": "dispatch",
                                       "task": "poster-gen-01-warnings-in-the-png",
                                       "project": "components/poster-gen"})
print("  dispatch poster-gen-01 -> HTTP %s %s"
      % (status, json.dumps(body, ensure_ascii=False)[:220] if not isinstance(body, str) else body))
