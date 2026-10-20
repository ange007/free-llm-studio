#!/usr/bin/env python3
"""Cloudflare Workers AI: put its two policy numbers where the planner reads them as the allowance really is.

Measurement (2026-09-30, live /etc/litellm/providers.yaml on 104): the panel saved the registry's defaults for
cloudflare - `provider_request_cap: 5000` and `capacity: 10000`. The first is read by model-plan as the largest
request in tokens, so at 5000 every tier is over it (the smallest, fast/bulk, sends 6000) and the basket can
lead nothing; the second is requests a day, and 10000 is the neuron allowance, not a request count.

    provider_request_cap.cloudflare  5000  -> 6000   admits fast and bulk (request_tokens 6000), keeps every
                                                     room lane (code/review/plan/reasoning, 70000) out
    capacity.cloudflare              10000 -> 100    ~10,000 neurons / ~65 neurons a small request

This is the existing policy mechanism, not a special case: `over_request_cap()` and the `capacity` booking.

Run on the gateway (LXC 104) as root: python3 this.py [/etc/litellm/providers.yaml]
"""
import hashlib
import os
import sys
import tempfile

import yaml

PATH = sys.argv[1] if len(sys.argv) > 1 else "/etc/litellm/providers.yaml"
BAK = PATH + ".bak-cloudflare-basket-limits"
MARK = "cloudflare-basket-limits"

EDITS = [
    ("  cloudflare: 5000   # via the panel 2026-09-30\n",
     "  cloudflare: 6000   # cloudflare-basket-limits: largest request in tokens - fast/bulk in, room lanes (70000) out\n"),
    ("  cloudflare: 10000   # via the panel 2026-09-30\n",
     "  cloudflare: 100   # cloudflare-basket-limits: requests a day; the allowance is 10,000 neurons, ~65 a small request\n"),
]


def main():
    text = open(PATH, encoding="utf-8").read()
    if MARK in text:
        print("already installed, nothing to do (md5 %s)" % hashlib.md5(text.encode()).hexdigest()[:8])
        return
    for old, new in EDITS:
        if text.count(old) != 1:
            sys.exit("anchor miss (%d matches): %r" % (text.count(old), old[:60]))
        text = text.replace(old, new, 1)
    policy = yaml.safe_load(text)
    if policy["provider_request_cap"]["cloudflare"] != 6000 or policy["capacity"]["cloudflare"] != 100:
        sys.exit("the edited policy does not read back as intended")
    if not os.path.exists(BAK):
        with open(PATH, encoding="utf-8") as src, open(BAK, "w", encoding="utf-8") as out:
            out.write(src.read())
    mode = os.stat(PATH).st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(PATH), prefix=".providers.")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, PATH)
    check = yaml.safe_load(open(PATH, encoding="utf-8").read())
    assert check["provider_request_cap"]["cloudflare"] == 6000 and check["capacity"]["cloudflare"] == 100
    print("installed, md5 %s" % hashlib.md5(open(PATH, "rb").read()).hexdigest()[:8])


if __name__ == "__main__":
    main()
