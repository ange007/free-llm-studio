# -*- coding: utf-8 -*-
"""What request size does LLM7 actually accept? The policy says 200 tokens; the bench passed at 30,000.

`provider_request_cap: llm7: 200` is what kept every tier from considering it - `over_request_cap` compares
our step size (25k) against that number and refuses before anything else is looked at. Meanwhile
`model-context-bench` got one exact answer out of two tries on a **119,323-character** payload at the same
provider. One of those two facts is wrong, and it is cheap to find out which.

Paced two seconds apart, because LLM7 enforces its minute with a per-second limiter and a burst reads as a
refusal - which is how a working provider comes to look broken.
"""
import io
import json
import time
import urllib.error
import urllib.request

BASE = "https://api.llm7.io/v1/chat/completions"
MODEL = "codestral-latest"
UA = "free-llm/1.0 (+https://github.com/free-llm; model routing gateway)"

key = ""
for line in io.open("/etc/litellm/.env", encoding="utf-8"):
    if line.startswith("LLM7_API_KEY="):
        key = line.split("=", 1)[1].strip().strip('"')

SIZES = (200, 1000, 4000, 8000, 16000, 30000, 60000)
FILLER = ("The quick brown fox jumps over the lazy dog. " * 40).strip()

print("  size      verdict")
for tokens in SIZES:
    # ~4 characters a token, which is what the bench assumes too.
    text = (FILLER * (tokens * 4 // len(FILLER) + 1))[:tokens * 4]
    body = json.dumps({"model": MODEL, "max_tokens": 12,
                       "messages": [{"role": "user",
                                     "content": text + "\n\nReply with one word: ready"}]}).encode()
    request = urllib.request.Request(BASE, data=body, headers={
        "Content-Type": "application/json", "Authorization": "Bearer " + key, "User-Agent": UA})
    for attempt in (1, 2, 3):
        try:
            started = time.time()
            with urllib.request.urlopen(request, timeout=120) as response:
                answer = json.load(response)
            content = ((answer.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            print("  %-9s 200 in %4.1fs  %r" % ("%dk" % (tokens // 1000) if tokens >= 1000 else tokens,
                                                time.time() - started, content.strip()[:40]))
            break
        except urllib.error.HTTPError as error:
            detail = ""
            try:
                detail = error.read().decode()[:90]
            except Exception:                                     # noqa: BLE001
                detail = ""
            if error.code == 429 and attempt < 3:
                time.sleep(5)
                continue
            print("  %-9s HTTP %s  %s" % ("%dk" % (tokens // 1000) if tokens >= 1000 else tokens,
                                          error.code, detail))
            break
        except Exception as error:                                # noqa: BLE001
            print("  %-9s %s" % (tokens, str(error)[:70]))
            break
    time.sleep(2)
