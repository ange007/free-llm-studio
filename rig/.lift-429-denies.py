# -*- coding: utf-8 -*-
"""Lift the three denies that were written about a spent allowance, and let the chains refill.

State found at 23:00: `code`, `review` and `reasoning` have **no fallbacks at all** - one head each and
nothing behind it, which is why a single 429 kills a room outright (`a4f69e5c` died on
`Invalid model name passed in model=reasoning-fb1`, an alias that stopped existing when the chains emptied).
`model-widen` then probed ten candidates and passed none: 404 for dead NIM functions, 503/404 for gemini,
429 for the OpenRouter free band. So the pool is genuinely empty - but three of the 23 denies are not about
models refusing anything:

    inclusionai/ling-3.0-flash-sante:free   51/51 "failed"   - every one a 429 (confirmed by the fixed sweep)
    inclusionai/ling-3.0-flash-fin:free     48/48 "failed"   - the same
    google/gemma-4-26b-a4b-it:free          "18 of 19 calls refused with 429 at agent context size"

The third says `429` in its own reason. All three were written by the version of `model-refusals` that could
not tell a rate limit from a refusal - fixed tonight - so they are artefacts of the outage, not measurements
of the models.

Lifted here, with the reason, and the plan re-run so the chains refill. If any of them really does refuse our
request size, the fixed sweep will deny it again within ten minutes and this time the note will be true.
"""
import io
import re
import subprocess

POLICY = "/etc/litellm/providers.yaml"
LIFT = ("inclusionai/ling-3.0-flash-sante:free",
        "inclusionai/ling-3.0-flash-fin:free",
        "google/gemma-4-26b-a4b-it:free")

text = io.open(POLICY, encoding="utf-8").read()
io.open(POLICY + ".bak-lift429", "w", encoding="utf-8").write(text)

for key in LIFT:
    block = re.search(r"\n  %s:\n(?:    [^\n]*\n)+" % re.escape(key), text)
    if not block:
        print("  not denied: %s" % key)
        continue
    body = block.group(0)
    if "429" not in body and "refuses our requests" not in body:
        print("  [!!] %s was not written by the sweep - left alone" % key)
        continue
    text = text.replace(body, "\n", 1)
    print("  lifted %s" % key)

io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text)

import yaml                                                        # noqa: E402 - after the edit on purpose
data = yaml.safe_load(io.open(POLICY, encoding="utf-8").read())
print("  the policy parses: %d deny entries left" % len(data.get("deny") or {}))

result = subprocess.run(["bash", "-lc",
                         "set -a; . /etc/litellm/.env; set +a; model-plan --apply --write 2>&1 | "
                         "grep -iE 'Wrote|restart|chain' | tail -4"],
                        capture_output=True, text=True, timeout=1800)
print((result.stdout or result.stderr or "").rstrip()[-500:])

check = subprocess.run(["bash", "-lc", "python3 - <<'PY'\n"
                        "import yaml, io\n"
                        "c = yaml.safe_load(io.open('/etc/litellm/config.yaml', encoding='utf-8').read())\n"
                        "fb = (c.get('router_settings') or {}).get('fallbacks') or []\n"
                        "agent = [f for f in fb if isinstance(f, dict)\n"
                        "         and set(f) & {'code', 'review', 'reasoning'}]\n"
                        "print('  chains for the agent lanes now:', agent)\n"
                        "names = {e['model_name'] for e in c['model_list']}\n"
                        "print('  reasoning-fb1 exists:', 'reasoning-fb1' in names)\n"
                        "PY"], capture_output=True, text=True, timeout=300)
print((check.stdout or check.stderr or "").rstrip()[-600:])
