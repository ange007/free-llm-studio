"""Which deployments answer right now, with a short patience.

Three tiers hang at 65 s while others answer in under a second, so the question is not "is the gateway up"
but "which link in those chains is swallowing the request". Ten seconds is enough to tell an answer from a
hang; anything slower is useless for an agent step anyway.
"""
import json
import os
import time
import urllib.error
import urllib.request

KEY = None
for line in open("/etc/litellm/.env"):
    if line.startswith("LITELLM_MASTER_KEY"):
        KEY = line.split("=", 1)[1].strip().strip('"')

NAMES = [
    "reasoning", "reasoning-fb-nim", "reasoning-fb1",
    "code", "code-fb-nim", "code-fb1",
    "review", "plan", "fast", "bulk",
    "omni", "nano", "flash-lite", "gemma-or", "super-or", "smart-reserve-or",
]


def probe(name, timeout=10):
    body = json.dumps({"model": name,
                       "messages": [{"role": "user", "content": "say ok"}],
                       "max_tokens": 8}).encode()
    request = urllib.request.Request(
        "http://localhost:4000/v1/chat/completions", data=body,
        headers={"Authorization": "Bearer %s" % KEY, "Content-Type": "application/json"})
    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.load(response)
            served = response.headers.get("x-litellm-model-name") or ""
        took = time.time() - started
        text = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
        return "ok   %5.1fs  %-42s %s" % (took, served, str(text)[:24].replace("\n", " "))
    except urllib.error.HTTPError as e:
        return "HTTP %5.1fs  %s %s" % (time.time() - started, e.code, e.read()[:90])
    except Exception as e:                                        # noqa: BLE001
        return "FAIL %5.1fs  %s" % (time.time() - started, str(e)[:70])


for name in NAMES:
    print("%-18s %s" % (name, probe(name)), flush=True)
