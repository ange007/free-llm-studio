"""Diagnostic, not a patch: what does the model actually put in the tool call?

`model-context-bench` recorded `openrouter|inclusionai/ling-3.0-flash-sante:free` as
`0/3: missing fields: old_str; missing fields: old_str; forced: missing fields: old_str` (2026-09-09 03:30).
Before changing the fixture we need the raw arguments, because two different bugs produce that line:
the model omits a field it was told to send, or the model puts the value in a field the fixture never
declared. This prints the arguments verbatim for the fixture as it is, and for the same fixture with
`new_str` declared - the field the prompt asks for ("replace 'old value' with 'new value'") and the
schema does not have.

Reads the key from /etc/litellm/.env, prints nothing but the tool call.
"""
import io
import json
import sys
import urllib.error
import urllib.request

ASK = ("In the file /workspace/app/Sample.php replace the line 'old value' with 'new value'. "
       "Use the edit_file tool - as an actual tool call, not as text.")
NUDGE = ("You are an engineering agent. Actions happen only through the tools provided: to change a file, "
         "return a tool call with every required field rather than a description of what you would do.")

CURRENT = {
    "type": "function",
    "function": {
        "name": "edit_file",
        "description": "Replace a line in a file.",
        "parameters": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "enum": ["view", "create", "str_replace"]},
                "path": {"type": "string", "description": "An absolute path"},
                "old_str": {"type": "string", "description": "The line being replaced"},
            },
            "required": ["command", "path", "old_str"],
        },
    },
}

WITH_NEW = json.loads(json.dumps(CURRENT))
WITH_NEW["function"]["parameters"]["properties"]["new_str"] = {
    "type": "string", "description": "The replacement line"}
WITH_NEW["function"]["description"] = "Replace a line in a file with another line."


def env(name):
    for line in io.open("/etc/litellm/.env", encoding="utf-8"):
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip().strip('"')
    return ""


def call(url, keyvar, model, tools, forced=False, direct=True):
    body = {"model": model, "max_tokens": 300, "tools": [tools],
            "messages": [{"role": "system", "content": NUDGE},
                         {"role": "user", "content": ASK}]}
    if forced:
        body["tool_choice"] = "required"
    headers = {"Content-Type": "application/json", "User-Agent": "context-bench/1.0",
               "Authorization": "Bearer " + env(keyvar)}
    rq = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
    try:
        with urllib.request.urlopen(rq, timeout=90) as rs:
            data = json.load(rs)
    except urllib.error.HTTPError as e:
        return "HTTP %s %s" % (e.code, " ".join(e.read().decode("utf-8", "replace")[:160].split()))
    except Exception as e:                                        # noqa: BLE001
        return "ERR %s" % str(e)[:120]
    msg = ((data.get("choices") or [{}])[0].get("message") or {})
    calls = msg.get("tool_calls") or []
    if not calls:
        return "NO CALL, content=%r" % str(msg.get("content") or "")[:200]
    fn = (calls[0] or {}).get("function") or {}
    return "CALL name=%r arguments=%s" % (fn.get("name"), str(fn.get("arguments"))[:400])


def main():
    model = sys.argv[1] if len(sys.argv) > 1 else "inclusionai/ling-3.0-flash-sante:free"
    url = "https://openrouter.ai/api/v1/chat/completions"
    for label, tools in (("as-is (no new_str)", CURRENT), ("with new_str declared", WITH_NEW)):
        for forced in (False, True):
            print("%-24s forced=%-5s %s" % (label, forced, call(url, "OPENROUTER_API_KEY", model, tools, forced)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
