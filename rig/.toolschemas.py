# -*- coding: utf-8 -*-
"""Print the real parameter names of the tools the rooms keep failing to call.

Seven steps in one room died on `file_editor: text Extra inputs are not permitted`, and earlier ones on
`command Field required` and `thought Field required`. If the always-on skill is going to name the fields,
it has to name the ones the server actually validates against - read here from the SystemPromptEvent the
server itself sent.
"""
import json
import urllib.request

BASE = "http://localhost:8000/api"
WANTED = ("file_editor", "terminal", "think", "task_tracker", "browser_navigate", "browser_get_state")


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=180) as response:
        return json.load(response)


rows = get("/conversations/search?limit=6")["items"]
tools = None
for conv in rows:
    page = None
    for _ in range(20):
        url = "/conversations/%s/events/search?limit=100" % conv["id"]
        if page:
            url += "&page_id=" + page
        data = get(url)
        for event in data.get("items") or []:
            if event.get("kind") == "SystemPromptEvent" and event.get("tools"):
                tools = event["tools"]
        if tools:
            break
        page = data.get("next_page_id")
        if not page:
            break
    if tools:
        print("tools read from conversation %s (%d of them)\n" % (conv["id"][:8], len(tools)))
        break

for tool in tools or []:
    function = tool.get("function") or tool
    name = function.get("name")
    if name not in WANTED:
        continue
    parameters = function.get("parameters") or {}
    properties = parameters.get("properties") or {}
    print("%s" % name)
    print("  accepts:  %s" % ", ".join(sorted(properties)))
    print("  required: %s" % ", ".join(parameters.get("required") or []) or "-")
    for key in ("command", "path", "file_text", "text", "content", "thought", "new_str", "old_str"):
        if key in properties:
            kind = properties[key].get("type") or properties[key].get("anyOf") or "?"
            enum = properties[key].get("enum")
            print("    %-10s %s%s" % (key, kind, (" of %s" % enum) if enum else ""))
    print("")
