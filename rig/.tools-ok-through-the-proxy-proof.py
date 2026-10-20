"""Measure, write nothing: the two verdicts side by side, and the fixture's own contribution.

Answers the two questions the task asks for evidence on:

  1. `nvidia/nemotron-3-super-120b-a12b` - what the gateway path says and what the provider's own endpoint
     says, in one run, with the same fixture and the same judge. On 2026-09-09 these two came out `ok` and
     `0/3: no call, only text` from two different tools, minutes apart.

  2. `inclusionai/ling-3.0-flash-sante:free` - the same model, same prompt, judged once with the fixture as
     it was (`command`, `path`, `old_str`, no `new_str`) and once with the corrected one. Recorded verdict
     before this change: `0/3: missing fields: old_str; missing fields: old_str; forced: missing fields: old_str`.

Touches no file. Reads the keys from /etc/litellm/.env at call time and prints none of them.
"""
import json
import sys

sys.path.insert(0, "/usr/local/lib/free-llm")
import tool_probe as tp                                            # noqa: E402

# The fixture exactly as `model-context-bench` carried it until this change, kept here so the two can be
# run against the same model in the same minute. `new_str` is absent and `old_str` is required anyway.
OLD_SCHEMA = [{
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
}]
OLD_REQUIRED = ("command", "path", "old_str")


def old_judge(message):
    """The acceptance check as it was: a hand-written field list, next to a schema that lacked one of them."""
    calls = (message or {}).get("tool_calls") or []
    if not calls:
        return False, "no call, only text"
    call = (calls[0] or {}).get("function") or {}
    if call.get("name") != "edit_file":
        return False, "a different name: %s" % str(call.get("name"))[:30]
    try:
        args = json.loads(call.get("arguments") or "{}")
    except ValueError:
        return False, "the arguments are not JSON"
    missing = [f for f in OLD_REQUIRED if not args.get(f)]
    if missing:
        return False, "missing fields: %s" % ", ".join(missing)
    if args.get("command") not in ("view", "create", "str_replace"):
        return False, "command outside the enumeration: %s" % str(args.get("command"))[:30]
    return True, ""


def old_direct(url, keyvar, model, forced):
    """The old fixture, the old judge, the old path - so the change has something to be measured against."""
    import urllib.error
    import urllib.request
    body = {"model": model, "max_tokens": 300, "tools": OLD_SCHEMA,
            "messages": [{"role": "system", "content": tp.SYSTEM_NUDGE},
                         {"role": "user", "content": tp.TOOL_ASK}]}
    if forced:
        body["tool_choice"] = "required"
    headers = {"Content-Type": "application/json", "User-Agent": "context-bench/1.0",
               "Authorization": "Bearer " + tp.env_value(keyvar)}
    rq = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
    try:
        with urllib.request.urlopen(rq, timeout=90) as rs:
            data = json.load(rs)
    except urllib.error.HTTPError as e:
        return None, "HTTP %s %s" % (e.code, " ".join(e.read().decode("utf-8", "replace")[:60].split()))
    except Exception as e:                                          # noqa: BLE001
        return None, str(e)[:70]
    return old_judge(((data.get("choices") or [{}])[0].get("message") or {}))


ENDPOINTS = {
    "nim": ("https://integrate.api.nvidia.com/v1/chat/completions", "NVIDIA_NIM_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY"),
}


def run(route, with_old=False):
    provider, _, model = route.partition(":")
    litellm_model, is_deployment = tp.litellm_model_for(provider, model)
    if litellm_model is None:
        print("%s: no gateway address at all" % route)
        return
    address, label, hook_floor = (tp.proxy_address(litellm_model) if is_deployment
                                  else (None, "unrouted: %s is in no deployment" % litellm_model, False))
    print("== %s" % route)
    if address is None:
        print("   gateway address: none - %s" % label)
        print("   %-28s tools_ok        = %-5s  %s" % ("(not measured)", None, label))
    else:
        print("   gateway address: %s   (%s, output floor from %s)"
              % (address, label, "the hook" if hook_floor else "the probe"))
        ok, note = tp.verdict(lambda forced: tp.proxy_attempt(address, forced=forced)[:2])
        print("   %-28s tools_ok        = %-5s  %s" % (label, ok, note))

    url, keyvar = ENDPOINTS.get(provider, (None, None))
    if url:
        dok, dnote = tp.verdict(lambda forced: tp.direct_attempt(url, keyvar, model, forced=forced))
        print("   %-28s tools_ok_direct = %-5s  %s" % ("direct:" + provider, dok, dnote))
        if with_old:
            ook, onote = tp.verdict(lambda forced: old_direct(url, keyvar, model, forced))
            print("   %-28s (the fixture as it was, same path, same minute) = %-5s  %s"
                  % ("direct:" + provider, ook, onote))
    print()


def main():
    routes = sys.argv[1:] or ["nim:nvidia/nemotron-3-super-120b-a12b",
                              "openrouter:inclusionai/ling-3.0-flash-sante:free"]
    for route in routes:
        run(route, with_old="ling" in route)
    return 0


if __name__ == "__main__":
    sys.exit(main())
