"""Which of the 53 tools the agents actually call, across every conversation the server still has.

The tool schemas are resent on every step, so a tool nobody calls is a tax on every request. This counts calls
per tool name and prints what each unused schema costs per step.
"""
import collections
import json
import urllib.request

BASE = "http://localhost:8000/api"


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=180) as response:
        return json.load(response)


def events(cid, pages=12):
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


used = collections.Counter()
schemas = {}
steps = 0
convs = get("/conversations/search?limit=40")["items"]

for conv in convs:
    try:
        rows = events(conv["id"])
    except Exception as exc:                                      # noqa: BLE001
        print("skip %s: %s" % (conv["id"][:8], str(exc)[:60]))
        continue
    for event in rows:
        kind = event.get("kind")
        if kind == "ActionEvent":
            steps += 1
            name = event.get("tool_name") or (event.get("action") or {}).get("kind") or "?"
            used[str(name)] += 1
        elif kind == "SystemPromptEvent" and not schemas:
            for tool in event.get("tools") or []:
                title = tool.get("title") or tool.get("kind") or "?"
                schemas[str(title)] = len(json.dumps(tool, ensure_ascii=False)) // 4

print("conversations: %d | action steps: %d" % (len(convs), steps))
print("\ncalled:")
for name, count in used.most_common():
    print("  %6d  %-28s schema ~%s" % (count, name, schemas.get(name, "?")))

never = [(size, name) for name, size in schemas.items() if not used.get(name)]
never.sort(reverse=True)
print("\nnever called in these conversations: %d tools, ~%d tokens per step"
      % (len(never), sum(size for size, _ in never)))
for size, name in never[:20]:
    print("  %6d  %s" % (size, name))
