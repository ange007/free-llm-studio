"""Measure how the canvas agents actually call their tools: one command per step, or several batched.

The question is whether the `ws-steps` skill changes behaviour, so we count what the agent did rather than what
it was told: how many steps, what each step's tool call was, how many join several commands, and how many are a
bare single read. One command per ActionEvent — the observation carries a copy, and counting it twice would
double every number.
"""
import collections
import json
import re
import urllib.request

BASE = "http://localhost:8000/api"
SINGLE_READ = re.compile(r"^\s*(cat|head|tail|sed -n|less)\b")


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=120) as response:
        return json.load(response)


def events(cid, pages=10):
    page, out = None, []
    for _ in range(pages):
        url = "/conversations/%s/events/search?limit=100" % cid
        if page:
            url += "&page_id=" + page
        data = get(url)
        out.extend(data.get("items") or [])
        page = data.get("next_page_id")
        if not page:
            break
    return out


def call_of(event):
    """(tool, command) of one action, or None."""
    action = event.get("action") or {}
    tool = event.get("tool_name") or action.get("kind") or "?"
    command = action.get("command")
    if not isinstance(command, str):
        arguments = event.get("arguments") or action.get("arguments")
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except Exception:                                     # noqa: BLE001
                arguments = None
        if isinstance(arguments, dict) and isinstance(arguments.get("command"), str):
            command = arguments["command"]
    return tool, (command or "")


for conv in get("/conversations/search?limit=6")["items"][:2]:
    cid = conv["id"]
    usage = conv["stats"]["usage_to_metrics"]["default"]["accumulated_token_usage"]
    rows = [e for e in events(cid) if e.get("kind") == "ActionEvent"]
    tools = collections.Counter()
    shell, batched, reads = [], 0, 0
    for event in rows:
        tool, command = call_of(event)
        tools[tool] += 1
        if not command:
            continue
        shell.append(command)
        if ";" in command or "&&" in command:
            batched += 1
        elif SINGLE_READ.match(command):
            reads += 1

    steps = max(len(rows), 1)
    print("=== %s  %s" % (cid[:8], (conv.get("tags") or {}).get("task")))
    print("    steps: %d | prompt tokens: %s | per step: %.0f"
          % (len(rows), usage.get("prompt_tokens"), (usage.get("prompt_tokens") or 0) / steps))
    print("    tools: %s" % dict(tools.most_common(6)))
    print("    shell calls: %d | batched: %d (%.0f%%) | bare single reads: %d (%.0f%%)"
          % (len(shell), batched, 100.0 * batched / max(len(shell), 1),
             reads, 100.0 * reads / max(len(shell), 1)))
    for command in shell[:8]:
        print("      %s" % command.replace("\n", " / ")[:130])
