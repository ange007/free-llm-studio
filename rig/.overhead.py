"""Measure what every step of a conversation pays before any work: the system prompt and the tool schemas.

This part is resent on every model call, so it is multiplied by the number of steps. Characters are divided by
4 for a rough token count — enough to decide what is worth trimming, and it does not depend on a tokenizer we
do not have here.
"""
import json
import urllib.request

BASE = "http://localhost:8000/api"


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=120) as response:
        return json.load(response)


def tokens(text):
    return len(text) / 4.0


for conv in get("/conversations/search?limit=6")["items"][:2]:
    cid = conv["id"]
    data = get("/conversations/%s/events/search?limit=100" % cid)
    rows = data.get("items") or []
    items = [e for e in rows if e.get("kind") == "SystemPromptEvent"]
    if not items:
        print("=== %s: no system prompt event" % cid[:8])
        continue

    event = items[0]
    prompt = event.get("system_prompt")
    if isinstance(prompt, dict):
        prompt = prompt.get("text") or json.dumps(prompt)
    prompt = prompt or ""
    tools = event.get("tools") or []

    per_tool = []
    for tool in tools:
        raw = json.dumps(tool, ensure_ascii=False)
        name = tool.get("name") if isinstance(tool, dict) else "?"
        if isinstance(tool, dict) and isinstance(tool.get("function"), dict):
            name = tool["function"].get("name", name)
        per_tool.append((tokens(raw), name))
    per_tool.sort(reverse=True)

    usage = conv["stats"]["usage_to_metrics"]["default"]["accumulated_token_usage"]
    steps = len([e for e in rows if e.get("kind") == "ActionEvent"])

    print("=== %s  %s" % (cid[:8], (conv.get("tags") or {}).get("task")))
    print("    cache_prompt:", (event.get("system_prompt") or {}).get("cache_prompt") if isinstance(event.get("system_prompt"), dict) else "n/a")
    print("    system prompt: ~%.0f tokens | tools: %d, ~%.0f tokens | fixed per step: ~%.0f"
          % (tokens(prompt), len(tools), sum(t for t, _ in per_tool),
             tokens(prompt) + sum(t for t, _ in per_tool)))
    print("    steps seen: %d | total prompt tokens: %s" % (steps, usage.get("prompt_tokens")))
    print("    the ten heaviest tools:")
    for size, name in per_tool[:10]:
        print("      %6.0f  %s" % (size, name))
