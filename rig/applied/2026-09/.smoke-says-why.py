# -*- coding: utf-8 -*-
"""The smoke test printed `400` and left the reader to guess. Print what the gateway actually said.

On the second run the Anthropic check returned `400`, which looks like a broken install and was not: the
provider's daily allowance was spent, every deployment was in cooldown, and LiteLLM answered
`No deployments available for selected model`. A first-time reader would have concluded the install failed.

So the check keeps the body and prints the message when the code is not 200 - and names the two cases that
are not faults: a spent allowance, and a lane that has no deployment yet.
"""
import io

INSTALL = "/mnt/mega/free-llm/install.sh"
text = io.open(INSTALL, encoding="utf-8").read()

OLD = '''oa="$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:4000/v1/models \\
      -H "Authorization: Bearer $MASTER")"'''
NEW = '''oa="$(curl -s -o /tmp/free-llm-oa.json -w '%{http_code}' http://127.0.0.1:4000/v1/models \\
      -H "Authorization: Bearer $MASTER")"'''
if "/tmp/free-llm-oa.json" not in text:
    assert OLD in text, "the openai check is not as expected"
    text = text.replace(OLD, NEW, 1)

OLD = '''an="$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:4000/v1/messages \\'''
NEW = '''an="$(curl -s -o /tmp/free-llm-an.json -w '%{http_code}' -X POST http://127.0.0.1:4000/v1/messages \\'''
if "/tmp/free-llm-an.json" not in text:
    assert OLD in text, "the anthropic check is not as expected"
    text = text.replace(OLD, NEW, 1)

OLD = '''note "GET  /v1/models    -> $oa"
note "POST /v1/messages  -> $an"'''
NEW = '''note "GET  /v1/models    -> $oa"
note "POST /v1/messages  -> $an"
if [ "$an" != "200" ] || [ "$oa" != "200" ]; then
    # A non-200 here is usually the provider, not the install. Say which, in the gateway's own words.
    why="$(python3 - <<'PY' 2>/dev/null
import json
for path in ("/tmp/free-llm-an.json", "/tmp/free-llm-oa.json"):
    try:
        data = json.load(open(path, encoding="utf-8"))
    except Exception:
        continue
    message = ((data.get("error") or {}).get("message") if isinstance(data, dict) else None)
    if message:
        print(str(message)[:180])
        break
PY
)"
    [ -n "$why" ] && note "the gateway said: $why"
    note "a spent daily allowance and a lane with no deployment both look like this, and neither is a"
    note "broken install: model-guard --dry-run measures the lanes, provider-audit checks the providers."
fi'''
if "the gateway said:" not in text:
    assert OLD in text, "the smoke report is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  the smoke test explains a non-200")

io.open(INSTALL, "w", encoding="utf-8", newline="\n").write(text)
print("  install.sh updated")
