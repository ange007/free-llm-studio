"""Break the loop the stuck detector caught, with instructions that name the loop.

Both runs were caught repeating one action: tariff-53 clicked the same tab six times, perf-52 kept trying
`str_replace` on vite.config. A nudge that only says "carry on" would put them back in the same loop, so each
message says what the repetition means and what to do instead. Dispatched outside the bridge's pipeline, these
conversations have nobody to nudge them otherwise.
"""
import json
import sys
import urllib.request

BASE = "http://localhost:8000/api"

MESSAGES = {
    "ad35a06b": """Stop clicking. Six identical `browser_click` calls on the same tab is the finding, not a
step towards it: either the element is not in the page, or it is covered, or it is rendered under another label.

Do this once, in one pass, and write the answer into `docs/TASKS/vicus-tariff-53-change-flow-red.md`:

1. `browser_get_state` — and say whether the tab is in the tree at all;
2. `browser_evaluate` on `document.body.innerText` — quote the labels that ARE on the page;
3. `browser_console_messages(level="error")` — the count and the first two errors;
4. `browser_network_requests` — did the tariffs request happen at all, and with what status.

If the tab is not there, that is the defect: name what renders it (the component and the condition) and why the
condition is false. Do not click again before those four readings are in the file.""",
    "3dacba55": """You are looping on `str_replace` in vite.config. Stop editing and answer the first question
of the task, which is still unanswered: which file statically imports the editors into the public tree?

In one call: `grep -rn` for the editor packages under `resources/js/src/views/site`, `views/landing` and
whatever the public router imports. Write the file and the line into
`docs/TASKS/vicus-perf-52-bundle-budget-exceeded.md`.

Then, and only then, one build (`run_npm_script app=vicus script=build`) and the two numbers the budget test
measures, before and after, in the task file. If a `str_replace` fails twice, print the region you are editing
and say what you expected — do not try a third variant.""",
}


def send(short, text):
    with urllib.request.urlopen(BASE + "/conversations/search?limit=6", timeout=60) as response:
        items = json.load(response)["items"]
    found = [c for c in items if c["id"].startswith(short)]
    if not found:
        print("%s: not in the list" % short)
        return
    cid = found[0]["id"]

    payload = {"role": "user", "content": [{"type": "text", "text": text}]}
    request = urllib.request.Request(BASE + "/conversations/%s/events" % cid,
                                     data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            print("%s: message accepted (%s)" % (short, response.status))
    except Exception as e:                                        # noqa: BLE001
        body = getattr(e, "read", lambda: b"")()
        print("%s: message failed: %s %s" % (short, str(e)[:60], body[:160]))
        return

    run = urllib.request.Request(BASE + "/conversations/%s/run" % cid, data=b"{}",
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(run, timeout=60) as response:
            print("%s: running again (%s)" % (short, response.status))
    except Exception as e:                                        # noqa: BLE001
        body = getattr(e, "read", lambda: b"")()
        print("%s: run failed: %s %s" % (short, str(e)[:60], body[:160]))


for short, text in MESSAGES.items():
    send(short, text)
