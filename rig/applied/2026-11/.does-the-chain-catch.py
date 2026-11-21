# -*- coding: utf-8 -*-
"""Does the chain catch a request the head's own ceiling refuses? Measured, because it decides the design.

The per-deployment ceilings are only enforced by LiteLLM's pre-call checks, and `RouterRateLimitError` is a
`ValueError` rather than an `openai.APIError` - so whether a filtered head falls through to the fallbacks or
comes back as a 429 is a question about this version's code path, not about the configuration. The room
that burned a day, and `llm-verify`'s `reasoning FAIL HTTP 429`, both look like the answer is "it does not".

So: fire more requests at one lane than its head's ceiling allows, in one minute, and count what happened
and which deployment served each one.
"""
import io
import json
import os
import time
import urllib.error
import urllib.request

LANE = os.environ.get("LANE", "reasoning")
HOW_MANY = int(os.environ.get("HOW_MANY", "14"))
PROXY = "http://127.0.0.1:4000"


def key():
    for line in io.open("/etc/litellm/.env", encoding="utf-8"):
        if line.startswith("LITELLM_MASTER_KEY="):
            return line.split("=", 1)[1].strip().strip('"')
    return ""


import yaml                                                        # noqa: E402 - after the docstring

config = yaml.safe_load(io.open("/etc/litellm/config.yaml", encoding="utf-8").read())
for entry in config.get("model_list") or []:
    name = str(entry.get("model_name"))
    if name == LANE or name.startswith(LANE + "-fb"):
        params = entry.get("litellm_params") or {}
        print("  %-16s %-50s rpm=%s" % (name, str(params.get("model"))[:50], params.get("rpm")))

token = key()
served, failed = {}, {}
for number in range(HOW_MANY):
    body = json.dumps({"model": LANE, "max_tokens": 8,
                       "messages": [{"role": "user", "content": "Say ok. Request %d." % number}]}).encode()
    request = urllib.request.Request(PROXY + "/chat/completions", data=body,
                                     headers={"Content-Type": "application/json",
                                              "Authorization": "Bearer " + token})
    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=90) as answer:
            data = json.load(answer)
            who = answer.headers.get("x-litellm-model-id") or str(data.get("model") or "?")
            served[who] = served.get(who, 0) + 1
    except urllib.error.HTTPError as error:
        detail = ""
        try:
            detail = json.loads(error.read().decode("utf-8"))
            detail = str((detail.get("error") or {}).get("message") or detail)[:90]
        except Exception:                                          # noqa: BLE001
            detail = ""
        label = "HTTP %s %s" % (error.code, detail)
        failed[label] = failed.get(label, 0) + 1
    except Exception as error:                                     # noqa: BLE001
        failed[str(error)[:90]] = failed.get(str(error)[:90], 0) + 1
    if number == 0:
        print("  first request took %.1fs" % (time.time() - started))

print("  %d request(s) to `%s` in %.0fs" % (HOW_MANY, LANE, time.time() - started))
print("  answered: %d" % sum(served.values()))
for who, count in sorted(served.items(), key=lambda kv: -kv[1]):
    print("     %-46s %d" % (who[:46], count))
print("  refused : %d" % sum(failed.values()))
for label, count in sorted(failed.items(), key=lambda kv: -kv[1]):
    print("     %-70s %d" % (label[:70], count))
