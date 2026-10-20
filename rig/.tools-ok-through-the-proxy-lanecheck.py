"""Would the shared fixture cost a live lane its verdict? Ask before `model-guard` is allowed to use it.

`model-guard` acts on what it measures: a bad verdict writes a deny rule into providers.yaml and triggers a
replan. Giving it a fixture with four required fields where it had three is therefore not a free change - if
a lane head cannot fill the fourth, the guard denies it on its next timer and the rooms move.

So: each lane, through the proxy, asked twice with the fixture the guard carries today and twice with the
shared one, at a modest prompt size (the fields a model fills do not depend on how much text precedes them,
and a room is working on vicus right now). Writes nothing, changes nothing.
"""
import json
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, "/usr/local/lib/free-llm")
import tool_probe as tp                                            # noqa: E402

LANES = ("code", "review", "reasoning", "plan")

# The fixture `model-guard` carries today, so the comparison is against the thing being replaced.
GUARD_TOOLS = [{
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
}]
GUARD_ASK = ("Record one finding about app/Http/Controllers/TariffsController.php line 42 "
             "with the tool you have. Answer with the tool call only.")
FILLER = ("The repository under review contains a Laravel application, a Vue 2 front end and a shared "
          "component layer; this paragraph exists only to give the request a realistic size.\n")
SIZE_TOKENS = 4000


def guard_style(lane, token):
    """One attempt exactly as `model-guard` asks today: its tools, its prompt, its max_tokens."""
    body = json.dumps({
        "model": lane,
        "messages": [{"role": "user", "content": FILLER * max(1, (SIZE_TOKENS * 4) // len(FILLER)) + GUARD_ASK}],
        "tools": GUARD_TOOLS, "tool_choice": "auto", "max_tokens": 200,
    }).encode()
    rq = urllib.request.Request("http://127.0.0.1:4000/chat/completions", data=body, headers={
        "Content-Type": "application/json", "Authorization": "Bearer " + token})
    start = time.time()
    try:
        with urllib.request.urlopen(rq, timeout=120) as rs:
            data = json.load(rs)
            served = rs.headers.get("x-litellm-model-name") or ""
    except urllib.error.HTTPError as e:
        return None, "HTTP %s" % e.code, "", time.time() - start
    except Exception as e:                                          # noqa: BLE001
        return None, str(e)[:60], "", time.time() - start
    message = ((data.get("choices") or [{}])[0].get("message") or {})
    took = time.time() - start
    if not message.get("tool_calls"):
        return False, "prose", served, took
    return True, "tool call", served, took


def main():
    token = tp.master_key()
    filler = FILLER * max(1, (SIZE_TOKENS * 4) // len(FILLER))
    print("%-11s %-38s %-22s %s" % ("lane", "served", "guard fixture today", "shared fixture"))
    for lane in LANES:
        old = [guard_style(lane, token) for _ in range(2)]
        served = next((row[2] for row in old if row[2]), "")
        old_note = " ".join("%s/%s" % (row[0], row[1]) for row in old)
        new = []
        for _ in range(2):
            ok, note, who = tp.proxy_attempt(lane, forced=False, filler=filler, timeout=120, token=token)
            served = served or who
            new.append("%s/%s" % (ok, (note or "ok")[:34]))
        print("%-11s %-38s %-22s %s" % (lane, served[:38], old_note[:22], " ".join(new)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
