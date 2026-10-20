# -*- coding: utf-8 -*-
"""Which lane can actually carry an agent step right now, measured at agent size.

With the subscription off, `code`, `review` and `reasoning` all resolve to nemotron-3-nano-omni - the model
the policy's own comments blame for three test files written against invented namespaces. Before pointing the
agents somewhere else, the alternatives get measured the way they will be used: a request the size of a real
step, with tools offered, three times each.

Prints per lane: how many of three answered, how many answered with a tool call, and the latencies.
"""
import io
import json
import time
import urllib.error
import urllib.request

PROXY = "http://127.0.0.1:4000"
LANES = ("plan", "reasoning", "code", "review", "minimax", "smart-reserve")
ATTEMPTS = 3
PROBE_TOKENS = 25000
PATIENCE = 180

TOOLS = [{
    "type": "function",
    "function": {
        "name": "record_finding",
        "description": "Record one finding about the repository under review.",
        "parameters": {
            "type": "object",
            "properties": {
                "file": {"type": "string", "description": "path of the file"},
                "line": {"type": "integer", "description": "line number"},
                "note": {"type": "string", "description": "what is wrong"},
            },
            "required": ["file", "line", "note"],
        },
    },
}]

FILLER = ("The repository under review contains a Laravel application, a Vue 2 front end and a shared "
          "component layer; this paragraph exists only to give the request a realistic size.\n")

key = ""
for line in io.open("/etc/litellm/.env", encoding="utf-8"):
    if line.startswith("LITELLM_MASTER_KEY="):
        key = line.split("=", 1)[1].strip().strip('"')

body_text = FILLER * max(1, (PROBE_TOKENS * 4) // len(FILLER))
ask = (body_text + "\nRecord exactly one finding about app/Http/Controllers/TariffsController.php line 42 "
       "using the tool you have. Answer with the tool call only.")

print("%-14s %-9s %-9s %s" % ("lane", "answered", "tool call", "latencies"))
for lane in LANES:
    ok, calls, times, last = 0, 0, [], ""
    for _ in range(ATTEMPTS):
        payload = json.dumps({"model": lane, "messages": [{"role": "user", "content": ask}],
                              "tools": TOOLS, "tool_choice": "auto", "max_tokens": 200}).encode()
        request = urllib.request.Request(PROXY + "/chat/completions", data=payload, headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + key})
        started = time.time()
        try:
            with urllib.request.urlopen(request, timeout=PATIENCE) as response:
                data = json.load(response)
            ok += 1
            times.append(time.time() - started)
            message = (data.get("choices") or [{}])[0].get("message", {}) or {}
            if message.get("tool_calls"):
                calls += 1
            else:
                last = "prose: " + (message.get("content") or "")[:50].replace("\n", " ")
        except urllib.error.HTTPError as error:
            last = "HTTP %s" % error.code
            times.append(time.time() - started)
        except Exception as error:                                    # noqa: BLE001
            last = str(error)[:50]
            times.append(time.time() - started)
    print("%-14s %-9s %-9s %s  %s" % (lane, "%d/%d" % (ok, ATTEMPTS), "%d/%d" % (calls, ATTEMPTS),
                                      " ".join("%.1fs" % t for t in times), last))
