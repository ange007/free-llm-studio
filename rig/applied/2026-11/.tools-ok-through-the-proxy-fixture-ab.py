"""Which fixture measures the model rather than the fixture? Three variants, the same lanes, one run.

Measured a minute ago: with the corrected four-field editor tool, three of the four live lanes answered
`missing fields: old_str, new_str` - that is, `{"command": "view", "path": "..."}`. Which is not a broken
call. It is what a competent agent does first when told to change a line in a file it has not read: it
looks. The `command` enum offered `view`, the model took it, and the acceptance check called that a failure.

So the mode switch is the remaining fault. A fixture that measures "can this model emit a well-formed tool
call" must offer exactly one action, with no defensible alternative:

    A  command(enum view|create|str_replace), path, old_str, new_str   - the corrected editor tool
    B  path, old_str, new_str                                          - no mode switch at all
    C  file, line, note                                                - what model-guard asks today

Writes nothing.
"""
import json
import sys

sys.path.insert(0, "/usr/local/lib/free-llm")
import tool_probe as tp                                            # noqa: E402

FILLER = ("The repository under review contains a Laravel application, a Vue 2 front end and a shared "
          "component layer; this paragraph exists only to give the request a realistic size.\n")


def variant(name, schema, ask):
    return {"name": name, "schema": [schema], "ask": ask,
            "required": tuple(schema["function"]["parameters"]["required"])}


A = variant("A editor+command", tp.TOOL_SCHEMA[0], tp.TOOL_ASK)
B = variant("B editor, no mode", {
    "type": "function",
    "function": {
        "name": "edit_file",
        "description": "Replace one line in a file with another line.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "An absolute path"},
                "old_str": {"type": "string", "description": "The line being replaced"},
                "new_str": {"type": "string", "description": "The line to put in its place"},
            },
            "required": ["path", "old_str", "new_str"],
        },
    },
}, ("In the file /workspace/app/Sample.php replace the line 'old value' with 'new value'. "
    "Use the edit_file tool - as an actual tool call, not as text."))
C = variant("C guard's finding", {
    "type": "function",
    "function": {
        "name": "record_finding",
        "description": "Record one finding about the repository under review.",
        "parameters": {
            "type": "object",
            "properties": {"file": {"type": "string"}, "line": {"type": "integer"},
                           "note": {"type": "string"}},
            "required": ["file", "line", "note"],
        },
    },
}, ("Record one finding about app/Http/Controllers/TariffsController.php line 42 "
    "with the tool you have. Answer with the tool call only."))


def ask_once(address, token, spec, filler, forced=False):
    import time
    import urllib.error
    import urllib.request
    body = {"model": address, "tools": spec["schema"], "max_tokens": tp.output_floor(),
            "messages": [{"role": "system", "content": tp.SYSTEM_NUDGE},
                         {"role": "user", "content": filler + spec["ask"]}]}
    if forced:
        body["tool_choice"] = "required"
    rq = urllib.request.Request("http://127.0.0.1:4000/chat/completions",
                                data=json.dumps(body).encode(),
                                headers={"Content-Type": "application/json",
                                         "Authorization": "Bearer " + token})
    del time
    try:
        with urllib.request.urlopen(rq, timeout=120) as rs:
            data = json.load(rs)
    except urllib.error.HTTPError as e:
        return None, "HTTP %s" % e.code
    except Exception as e:                                          # noqa: BLE001
        return None, str(e)[:50]
    message = ((data.get("choices") or [{}])[0].get("message") or {})
    calls = message.get("tool_calls") or []
    if not calls:
        return False, "no call, only text"
    fn = (calls[0] or {}).get("function") or {}
    if fn.get("name") != spec["schema"][0]["function"]["name"]:
        return False, "a different name: %s" % str(fn.get("name"))[:20]
    try:
        args = json.loads(fn.get("arguments") or "{}")
    except ValueError:
        return False, "the arguments are not JSON"
    missing = [f for f in spec["required"] if not args.get(f)]
    if missing:
        return False, "missing: %s" % ",".join(missing)
    return True, ""


def main():
    token = tp.master_key()
    size = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
    filler = FILLER * max(1, (size * 4) // len(FILLER))
    print("prompt filler: ~%d tokens" % size)
    print("%-11s %-20s %-20s %s" % ("lane", A["name"], B["name"], C["name"]))
    for lane in ("code", "review", "reasoning", "plan"):
        cells = []
        for spec in (A, B, C):
            rows = [ask_once(lane, token, spec, filler) for _ in range(2)]
            hits = sum(1 for ok, _ in rows if ok)
            why = next((note for ok, note in rows if not ok and note), "")
            cells.append("%d/2 %s" % (hits, why[:15]))
        print("%-11s %-20s %-20s %s" % (lane, cells[0], cells[1], cells[2]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
