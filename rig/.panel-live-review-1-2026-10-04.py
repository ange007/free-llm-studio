#!/usr/bin/env python3
"""Install the live-review-1 fixes of Зараз and Потребує мене on devtools (LXC 109): the panel files, and the theme reset.

docs/research/panel-redesign-2026-10-04/live-review-1.md, the must-fix list: the lane line that pushed Зараз past the
phone's edge, live rooms counted as live, the dispatch message, the queue that says it is not counted, the question card
with its question, the gave-up cards folded, no raw provider error or key fragment on a page, disabled buttons that say why,
and the theme. Order matters: the rigcore half goes first, by `devtools-stacks/rig-core/install --ref <sha>` (it carries
rigcore.panel.scrub, now, inbox and states - the new files read the new `/api/now` and `/api/inbox` answers). This script
writes files only; the restart (`systemctl restart review-server`, which the rigcore install already does when `panel.*`
changed) is the operator's.

Each file is changed only when its live md5 is the one at 42eb31b (the files this script was cut from); the live md5 equal
to the target means "already installed"; anything else is drift and nothing at all is written. The change travels as anchored
hunks applied to the live text (an anchor found other than once is drift too), and the result must have the repo's md5. A
`.bak-panel-live-review-1-2026-10-04` copy is kept beside each file it replaces.

The theme: `/var/lib/review-server/settings.json` may hold `"theme": "dark"`, left there by the settings page of the days
it saved every field (the schema default is `system` since 7bf9e2a), so a fresh phone in light mode came up dark. Once, and
recorded by a marker file next to settings.json (so a dark chosen on purpose later is never reset again), a stored `dark` is
removed and the browser follows the system. Nothing else in the file is touched.

    python3 .panel-live-review-1-2026-10-04.py            check, change nothing (exit 1 on drift)
    python3 .panel-live-review-1-2026-10-04.py --apply    write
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

SLUG = "panel-live-review-1-2026-10-04"
SETTINGS = "/var/lib/review-server/settings.json"

# (live path, md5 before = 42eb31b, md5 after = this change, payload key)
ENTRIES = [
    [
        "/usr/local/share/review-panel/panel.js",
        "d68f00c782383b86b2b8f1980b6cdc0d",
        "5d5c0fef7efd25a0bb7be1d09b320879",
        "panel_js"
    ],
    [
        "/usr/local/share/review-panel/panel.css",
        "43a3261c676823c0b9a0879b8881a59a",
        "6a7c603b10aac76bc900769ec391f9b6",
        "panel_css"
    ],
    [
        "/usr/local/share/review-panel/pages/now.html",
        "eec04bc0d7881e4da21dbf03c1aa7ad8",
        "214005a4206929a3e82834b38b9e6945",
        "now_html"
    ],
    [
        "/usr/local/share/review-panel/pages/inbox.html",
        "59705fedab6079aef33e28a451eeecaa",
        "89762d13b31f7eeaf52037f06d938d34",
        "inbox_html"
    ]
]

PAYLOADS = {
    "panel_js": [
        "H4sIAAAAAAAC/+VVzW4bVRR+lYM3sYWZsE7jVC0sWFQsaHdx5FzPHMdDxjPuvddxrbZS/6AsULtBRWLDKxirhZAS5xVm3ojvnJlM4qaJCkgIiUhJ7pyf73",
        "zn797t7QbhJxsMemnW88btb1C3kR/nb/I/8nnxAxXP8nn+e/62eEr5bzi+hvR58arbaHdT8fRDHvHtmfM8Es/iZX5EsC0e54fF4+KJ4Kh1aXgr3ht6tXuc",
        "L4pX0L/N57X2c2M1fOkGEmeqW6bPyTndXAlA+w/ps7U9M/FDdfsJdi+K5yT+lJ8Uj/JD+B4XLxF0Sc38JF8C9hCcj/I5AW2hbI7x97B4VrwScfEt0vqxFQ",
        "hzAb87ybyp0Bf5sngiTAR6iU+h9jp/gy/ALQDyXD9OoDjOl8EKS2s895J4FGv98p/fhSB8/gJ6b/JfQXFBwJprB6qYkv0JQjwBz0VNz8cjziaXQmoh0Ch8",
        "S/JyWohAsS9y7JuoZ/nuhN2liApWfKNVFJpnvEhnR3t3BNKP5D/oH0sTar5jmx3EEdtelE3TK1jjuJTsi6cAryHOmGaYKlu2BYR01hBrXtJZCEzxnXKUGn",
        "5PK61fFi9qPtZM66k8koCrpof/kT3ZadN7F12qwBQ7SjMSGQ3ihC/jPMiSJJuKlJwKL9JN5HCBZ4T/Fxnq11VrfDW585t7B5T2eUZTI8aeTBjy2HNETbHg",
        "1Meh8XGWilNm37OcAnA6WmuOVC6R3RjOV+3heUdSKaJKhao1IDF/37atOEZxVPJO3RSfcUpieeVurfhb/prDdyOjFiOTDDI74ujy/VnBQcYiv2RVxNRm2Y",
        "g4jRALLE1V0XfXQWiogjzf8//+PFXjvse+2W2sm3G8nmbTbqMVyDA0I4PmdrbIsb9poj12zftJfMAbpJpAUnT04AFt77QCjJxn27Ri/5ENbLzXQ4GQPfQ2",
        "cB7dpU6ng/B75oAnYwmScLrnh1XOH/gTp/3s3gYpAT1LgE8ftloBJjccNpstYXD/Yeva6br8veSmbKSdgg6wQFQaqf3XGGiBwyyVMQtls276lDpYN/1oUy",
        "JNUYduY7M/8R6752dj7lTnMDHOddb68Oo26GNq3rzzZe+zWzdu394uIVDaWcI7wqHbQHKw6TbWlN0nprMmTlJfdmEVM8D+V1YlYiVGsOsKQTIj2DRn+ols",
        "SuwTLoEURYop948KTn0Hg1aNWR62zkeushT55nqZGfRVh9bX6Qadpj40vrzIPEQYKZpxLYiwNOk1ylIu7UKTqh3TxLHcC1MsaJx6RzF+LRsHxD47bCwkbR",
        "xDA0sy3RQxx0MBGupFSMPsAL32GbkhUAztata7QTf9oN6dlaGa8QTjblGB04pKIf5/Db40+KbDhZtUuU8BvvWB0TfX1RPmsl3axxt61eItGpg4meAdREf1",
        "pmQrPXW4g522f/f+fpxGbTw004e7G2gyem29GHhOQ27jki7fBRfaSb+PysBS72WMXDIj3MKRPBAS9CszPXsM1ERmlCWgTinh8dK580MoxJOauBLDzHIwNi",
        "kngQbBu7PPwo6cGTAGFI+QzKrcWY7kVW/VIyjpfeFHCSawfDHkoi1P5ysbxQdVXQdQrtZVHp5SoG+RlKOuK/zqjjZLvaR/XTHZI7ircCHe2nST0cjY2UV8",
        "aNGculuV2WaYRXxmXOOf2qkaJMpAW1UyZZcbOzt/Ah4vHFV9DQAA"
    ],
    "panel_css": [
        "H4sIAAAAAAAC/42R3UoDMRCFXyUUBAUTtlq9SKAvUnuRzU52g/ljkja7Bt/drCjUH1CYu3POfHOYw2FDCAsxJ8L67Ksznk5gxinz3WOcX598m80t+YeLRS",
        "VxIKwErau2MNNeJpP4tuuuhA4+02RegG/v4ixUsAH5WeI1pYNxN2tcA2K98N2zh+Z0EkfjeaOQjnTNN0CWxiaGstQPcfebuE8n1/SlqhOmBovB+Az4A/39",
        "tMtubbEYTIpWLnxtJKQ1o6cmg0tcwbrvK5SoMED9jPQ2qOe/qotwBtQ2FFpQRi79UiZAEGVqGJqiVMAjwru6/uJ4fAMFT5irtAEAAA=="
    ],
    "now_html": [
        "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"
    ],
    "inbox_html": [
        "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"
    ]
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


def theme_step(root, apply):
    """The one-time reset of a stored dark theme. Returns a line to print."""
    path, marker = root + SETTINGS, root + SETTINGS + ".theme-reset-2026-10-04"
    if os.path.exists(marker):
        return "  [ok] theme: already reset once"
    if not os.path.exists(path):
        return "  [ok] theme: no settings.json, the schema default (system) holds"
    try:
        stored = json.loads(read(path))
    except ValueError:
        return "  [!!] theme: settings.json is not JSON, left alone"
    had = isinstance(stored, dict) and stored.get("theme") == "dark"
    if not apply:
        return "  [ ? ] theme: %s" % ("a stored dark would be removed" if had else "nothing stored to remove")
    if had:
        write(path, json.dumps({k: v for k, v in stored.items() if k != "theme"}, ensure_ascii=False, indent=1))
    with open(marker, "w", encoding="utf-8") as handle:
        handle.write("the stored dark theme was reset once by %s\n" % SLUG)
    return "  [->] theme: %s" % ("stored dark removed, the browser follows the system" if had else "nothing stored, marker written")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--root", default="")
    args = parser.parse_args()
    root = args.root.rstrip("/")
    plan, drift = [], []
    for live, before, after, key in ENTRIES:
        path = root + live
        try:
            text = read(path)
        except OSError:
            drift.append("%s: cannot read" % path)
            continue
        have = md5(text)
        if have == after:
            print("  [ok] %s already installed" % path)
            continue
        if have != before:
            drift.append("%s: md5 %s, expected %s (42eb31b) or %s (installed)" % (path, have, before, after))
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
            print("  [ ? ] %s would be replaced" % path)
            continue
        write(path, new)
        print("  [->] %s, md5 %s" % (path, md5(read(path))))
    print(theme_step(root, args.apply))
    if args.apply:
        for live, before, after, key in ENTRIES:
            if md5(read(root + live)) != after:
                sys.exit("%s: not the repo's file after install" % (root + live))
        print("installed: every file has the repo's md5; the rigcore half (rig-core/install) restarts review-server")
    return 0


if __name__ == "__main__":
    sys.exit(main())
