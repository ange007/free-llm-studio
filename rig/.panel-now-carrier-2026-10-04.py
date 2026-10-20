#!/usr/bin/env python3
"""Carry the gateway's quota files and failed units to the panel's mirror (the Now page's inputs): litellm-usage-push on the hypervisor.

rig-panel-2026-09-30-one-place-to-see-projects-tasks-and-what-needs-me, 'what is happening now': `/api/now` reads
openrouter-credits.json, cloudflare-credits.json, quota-replan.json and `units-gateway.txt` (the gateway's
`systemctl --failed`) from the litellm mirror on 109. They ride `litellm-usage-push` the way guard.json does, every
quarter of an hour; run `systemctl start litellm-usage-push` once after this to carry them at once. Runs on serv1.

Each file is changed only when its live md5 is the origin/main one this script was cut from (9c47a0f); the live md5
equal to the target means "already installed"; anything else is drift and nothing at all is written. The change
travels as anchored hunks applied to the live text (an anchor found other than once is drift too), and the result
must have the repo's md5. A `.bak-panel-now-2026-10-04` copy is kept beside each file it replaces.

    python3 .panel-now-carrier-2026-10-04.py            check, change nothing (exit 1 on drift)
    python3 .panel-now-carrier-2026-10-04.py --apply    write
    --root DIR                  prefix every live path (tests)
"""
import argparse
import base64
import gzip
import hashlib
import json
import os
import shutil
import sys
import tempfile

SLUG = "panel-now-2026-10-04"

# (live path, md5 before = origin/main, md5 after = this change, payload key, "hunks" | "file")
ENTRIES = [
    [
        "/usr/local/bin/litellm-usage-push",
        "4f603ef709af24a226ff15fa78ae15df",
        "4904589f6132b868018d4f855af1ee0d",
        "devtools-stacks_host-scripts_litellm-usage-push",
        "hunks"
    ]
]

PAYLOADS = {
    "devtools-stacks_host-scripts_litellm-usage-push": (
    "H4sIAAAAAAAC/+1VwW4bNxD9lbGqRhKgXSEBeolbA4HTAj7UAWQVPXiNiCZntay5wy1JZSOk/Z78R76sM1xJdhzDQO49CKLImTdv3puBrq9HAK"
    "GFooZqNF5Vo4qMJ6yooh/gDRlYt96gK3qVdLOeRDDKuh20qOI2YIuU5lAH30JqEBofEx9UOrxHSP7Ri0FtDT/0Db94qZLQuRKM13GhPaWgdCpb"
    "A18+/wSkWsForAB5BypmtGA3zIQjKXY+JKh9AO0DQm0dxjlEP+RIGtfMRY7BQTFEkAcCJXHBAHdcwkqQMcdworr1W6bce7izzt/uEhNRrAc/9c"
    "GmhMRZGhnCqN1pRaM5PKPkn9K6UO8UoWPyl77n8wZhul6ozi7I9+u5NCZ9lDmq5LsZM1LmwObvrU9qoFGzDSLwHLQKwaLJ6JH1knK92uWovfpy"
    "DcYG1MmH3et8VwdEuJUg+eiAxrKV585vTe1UQOaonPO94ibnA/XgP7B1gQVQNlnaZN2V1MvEpFrAtA00H4pzzkYlZDIM5nuCddzFhK1ODopCOk"
    "CzhimLBFuyKbvNejpLeModRx4uGSSKLCj5lKWoRnMpyN5h26VddvxhUJN5ZehqNCvhzRDxgAs0LKHAHWzcYTZcrgQ2BO6KJwTLin6/WC7fLd+/"
    "vVj+Mp6ygJkhu/v21ys2eFaRKFCD5VnokAJ7hKEYtIzlX9ET6KOgX99nxQoeN6co35zyBlQEsOJK7R2r1M3kp62h0wm6rXNS+Gp5/v6cS/N5gU"
    "kvnJXtaRfjOt/J2MHZwuCHBUnGq7MXL0+leRKsB2ixyW1crQ5o4/3XfccD5jNgAKh5iTkIxjWbwxMVGx7E6Xjaayg0/LzHnUFen5msRE5zEb+B"
    "uD45uREcsYFF0ShbCUeKQ3xt5fs+/5g93WdKyqCR2LqvOGQ9tZqsxx+XF6sr1lx0wY+ov1K5KODbkeUDE2TPi4J84XCDZIazLHRgnY6aze71eu"
    "RrFyylGiY/xqqiiRTNRLjmP6D6O5hc/gafchCMX/47gbMj8+90UTYrFvvZL9PH9LypR0UP27LvOcO8hsFad2/twOgJR7KfT4E85/BTTsnd/39G"
    "3/lndHPzH7WIsJjZBwAA"),
}


def payload(key):
    return json.loads(gzip.decompress(base64.b64decode("".join(PAYLOADS[key]))).decode("utf-8"))


def md5(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def write(path, text):
    bak = path + ".bak-" + SLUG
    if os.path.exists(path) and not os.path.exists(bak):
        shutil.copy2(path, bak)
    mode = (os.stat(path).st_mode & 0o777) if os.path.exists(path) else 0o644
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="." + os.path.basename(path) + ".")
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def patched(text, hunks):
    spans = []
    for old, new in hunks:
        if text.count(old) != 1:
            raise ValueError("anchor found %d times: %r" % (text.count(old), old[:70]))
        spans.append((text.index(old), len(old), new))
    spans.sort()
    for (s1, l1, _a), (s2, _b, _c) in zip(spans, spans[1:]):
        if s1 + l1 > s2:
            raise ValueError("two hunks overlap")
    for start, length, new in reversed(spans):
        text = text[:start] + new + text[start + length:]
    return text


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--root", default="")
    args = parser.parse_args()
    plan, drift = [], []
    for live, before, after, key, kind in ENTRIES:
        path = (args.root.rstrip("/") + live) if args.root else live
        try:
            text = read(path)
        except OSError:
            text = None
        if text is None and kind == "file":
            new = payload(key)
            if md5(new) != after:
                sys.exit("%s: the payload is not the repo's file (md5 %s, expected %s)" % (path, md5(new), after))
            plan.append((path, new))
            continue
        if text is None:
            drift.append("%s: cannot read" % path)
            continue
        have = md5(text)
        if have == after:
            print("  [ok] %s already installed" % path)
            continue
        if before is None or have != before:
            drift.append("%s: md5 %s, expected %s (origin/main) or %s (installed)" % (path, have, before, after))
            continue
        try:
            new = patched(text, payload(key))
        except ValueError as error:
            drift.append("%s: %s" % (path, error))
            continue
        if md5(new) != after:
            sys.exit("%s: the new file is not the repo's (md5 %s, expected %s)" % (path, md5(new), after))
        plan.append((path, new))
    for line in drift:
        print("  [!!] DRIFT %s" % line)
    if drift:
        print("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1
    for path, new in plan:
        if not args.apply:
            print("  [ ? ] %s would be %s" % (path, "replaced" if os.path.exists(path) else "created"))
            continue
        write(path, new)
        print("  [->] %s, md5 %s" % (path, md5(read(path))))
    if args.apply:
        for live, before, after, key, kind in ENTRIES:
            path = (args.root.rstrip("/") + live) if args.root else live
            if md5(read(path)) != after:
                sys.exit("%s: not the repo's file after install" % path)
        print("installed: every file has the repo's md5")
    return 0


if __name__ == "__main__":
    sys.exit(main())
