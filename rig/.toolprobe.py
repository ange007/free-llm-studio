"""Does this deployment emit a real tool call, or does it write one as prose?

The tier that hangs is worse than a slow one, but a tier whose model narrates `bash` blocks instead of calling
the tool is worse still: every such step is lost work that still costs a full context. So before pinning a
model to the tiers the agents live on, ask it for a call and look at what comes back.
"""
import json
import time
import urllib.request

KEY = [l.split("=", 1)[1].strip().strip('"')
       for l in open("/etc/litellm/.env") if l.startswith("LITELLM_MASTER_KEY")][0]

TOOLS = [{
    "type": "function",
    "function": {
        "name": "run_command",
        "description": "Run a shell command in the project directory and return its output.",
        "parameters": {
            "type": "object",
            "properties": {"command": {"type": "string", "description": "the command"}},
            "required": ["command"],
        },
    },
}]

PROMPT = "List the files in the current directory. Use the tool, do not describe the command."


def probe(name, timeout=60):
    body = json.dumps({"model": name,
                       "messages": [{"role": "user", "content": PROMPT}],
                       "tools": TOOLS,
                       "tool_choice": "auto",
                       "max_tokens": 200}).encode()
    request = urllib.request.Request(
        "http://localhost:4000/v1/chat/completions", data=body,
        headers={"Authorization": "Bearer %s" % KEY, "Content-Type": "application/json"})
    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.load(response)
            served = response.headers.get("x-litellm-model-name") or ""
    except Exception as e:                                        # noqa: BLE001
        return "FAIL  %5.1fs  %s" % (time.time() - started, str(e)[:60])

    took = time.time() - started
    message = (data.get("choices") or [{}])[0].get("message", {}) or {}
    calls = message.get("tool_calls") or []
    text = (message.get("content") or "").strip().replace("\n", " ")
    if calls:
        args = calls[0].get("function", {}).get("arguments", "")
        return "CALL  %5.1fs  %-44s %s" % (took, served, str(args)[:60])
    return "prose %5.1fs  %-44s %s" % (took, served, text[:60])


for name in ("code", "reasoning", "review", "codestral", "fast", "plan", "critic"):
    print("%-12s %s" % (name, probe(name)), flush=True)
