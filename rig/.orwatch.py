"""Teach `openrouter-watch` to watch the free band, not only the money.

It reports dollars, and dollars stayed at zero all day while the free-model band — 1000 requests, shared by
every `:free` route on the key — ran out and took `code`, `review` and `reasoning` with it. The band is not in
the usage endpoint: it arrives in the headers of a real call, and in the body of the 429 when it is spent. One
cheap free-model call per pass is enough to read it, and that call comes out of the same band it measures.
"""
import io
import sys

PATH = sys.argv[1]
text = io.open(PATH, encoding="utf-8").read()

HELPER = '''

def free_band(key):
    """(limit, remaining, reset epoch) of the account's free-model band, or None when it cannot be read.

    A spent band answers 429 with the numbers in `metadata.headers`; a healthy one usually returns them as
    response headers. Either way the answer is the same three numbers, and either way this costs one request.
    """
    body = json.dumps({"model": "nvidia/nemotron-3-super-120b-a12b:free",
                       "messages": [{"role": "user", "content": "ok"}],
                       "max_tokens": 4}).encode()
    request = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", data=body,
                                     headers={"Authorization": "Bearer " + key,
                                              "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            head = response.headers
            response.read()
        limit = head.get("X-RateLimit-Limit")
        left = head.get("X-RateLimit-Remaining")
        reset = head.get("X-RateLimit-Reset")
        if limit is None and left is None:
            return None
        return (int(limit or 0), int(left or 0), int(reset or 0) // 1000)
    except urllib.error.HTTPError as e:
        raw = e.read()[:1200].decode("utf-8", "replace")
        if "free-models-per-day" not in raw and "openrouter_free_tier_daily" not in raw:
            return None
        import re
        nums = dict(re.findall(r'"X-RateLimit-(Limit|Remaining|Reset)":"(\\d+)"', raw))
        return (int(nums.get("Limit", 0)), int(nums.get("Remaining", 0)), int(nums.get("Reset", 0)) // 1000)
    except Exception:                                         # noqa: BLE001 - a failed reading is not a failure
        return None
'''

anchor = "def main():"
assert anchor in text, "main() not found"
text = text.replace(anchor, HELPER.strip("\n") + "\n\n\n" + anchor, 1)

OLD_REPORT = '''    print("OpenRouter: $%.4f today | $%.4f this week | $%.2f left | paid: %s"
          % (data["daily"], data["weekly"], data["left"],
             {True: "enabled", False: "disabled", None: "?"}[paid_state()]))'''

NEW_REPORT = OLD_REPORT + '''

    # The free band, in requests. This is what actually stops the agents: the money can sit at zero all day
    # while every `:free` route answers 429 because the shared daily counter is spent.
    band = free_band(env_value("OPENROUTER_API_KEY"))
    if band:
        limit, left, reset = band
        when = time.strftime("%H:%M", time.localtime(reset)) if reset else "?"
        print("  free band: %d of %d requests left, resets %s" % (left, limit, when))
        data["free_limit"], data["free_left"], data["free_reset"] = limit, left, reset
        if left == 0:
            print("  [!] the free band is spent — every `:free` route answers 429 until %s" % when)
    else:
        print("  free band: could not read it (the numbers come with a real call)")'''

assert OLD_REPORT in text, "the report line is not the one this patch knows"
text = text.replace(OLD_REPORT, NEW_REPORT, 1)

if "import time" not in text:
    text = text.replace("import subprocess", "import subprocess\nimport time", 1)
if "import urllib.error" not in text:
    text = text.replace("import urllib.request", "import urllib.error\nimport urllib.request", 1)

io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("patched: the free band is read and reported")
