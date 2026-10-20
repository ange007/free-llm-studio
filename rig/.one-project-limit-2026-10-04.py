#!/usr/bin/env python3
"""Install the project-limit and component-check fixes (2026-10-04) on the two hosts that hold the files.

    --host devtools   LXC 109: /usr/local/bin/rig-autodispatch and /usr/local/bin/review-server
    --host apphost    VM 105:  /usr/local/bin/sk-run (a forced-command script: `unit` is now a verb a component takes,
                      so a stage's `check: npx vitest run <spec>` on pie-js or @foundation can be measured)

What changes on devtools: both import `rigcore.common.places`, the ONE rule that counts a project's places against its
limit (a task's attempts are one place); rig-autodispatch's own copy of the limit reader is gone, and review-server's
dispatch guard asks the same `verdict`. That module is new, so the rigcore half goes FIRST, by
`devtools-stacks/rig-core/install --ref <sha>` (it also carries the fix rounds, the stale-changes sweep and goal-watch
going through the same check). rig-autodispatch is run by a timer and picks its change up on the next tick; review-server
needs `systemctl restart review-server` (the operator's). sk-run is read on every call: nothing to restart.

The live files are those committed in 59bd11e (verified with md5sum on 2026-10-04). A file is replaced only when its live md5 is
exactly that; the md5 of the target means "already installed"; anything else is drift and nothing at all is written. A change
travels as anchored hunks applied to the live text (an anchor found other than once is drift too), and the result must have the
repo's md5. A `.bak-one-project-limit-2026-10-04` copy is kept beside each file it replaces.

    python3 .one-project-limit-2026-10-04.py --host devtools            check, change nothing (exit 1 on drift)
    python3 .one-project-limit-2026-10-04.py --host devtools --apply    write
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

SLUG = "one-project-limit-2026-10-04"

# host -> [(live path, md5 live now = 59bd11e, md5 after = the repo's file, payload key)]
ENTRIES = {
    'devtools': [
        ('/usr/local/bin/rig-autodispatch', '29e5fc36c11d425a1470939bbaf826ed', 'c77a21c54823199d0345914a365c1c14', 'host_scripts_rig_autodispatch'),
        ('/usr/local/bin/review-server', '6241f9f902f52ad665069b05c409273c', '8afcb4e6b20c0b4f3f8ae99e6678eac2', 'host_scripts_review_server'),
    ],
    'apphost': [
        ('/usr/local/bin/sk-run', 'bbd1c9b31586989df2cb93d8af756e5c', 'e38d60454d4ccc70aa2ac9c290b86e64', 'app_host_scripts_sk_run'),
    ],
}

PAYLOADS = {
    'host_scripts_rig_autodispatch': (
        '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'
        'yWf+PzyQxL4QDTwV0rfDC1dX/wE4dmYaIRMAAA=='
    ),
    'host_scripts_review_server': (
        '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'
    ),
    'app_host_scripts_sk_run': (
        'H4sIAG9SwmoC/+2TTY6bQBCFr/LkGcnjCPDeY81qvMgmFzBW6IGy6QDVpLv9MxKLHCInzElSBXbkZTaREikbQHT9fPVe9XY7A7ZI98hnj5X1y8qVDfm0dF3vAmXvXZvPsMMwoCJ+lyh2'
        'uB5ib1t5OI/5o+n7eT7LmdpAOQMPyLLMcIVYkyeJIbCLteUDNASlYfgjj9k2ZticyL/DaTTk8w3EVYBlFBPQrWcBczCWQ4SZ2owMsTYRNmiLqWECs4+SVUiPArUJiN6S0DgUZYWl6+My'
        'RFM2Ybnum8NLgR/fvmuqgLWtJAZznurns9fNp4+b15Uia31iLXxfobeUfgn5LMG5tmUNT0bYW9sQDN68a4hRO0FWbjmD28vB2TsRw9PXI4WYabPSiDBig84volvWnwD33aCZAiZvG9OK'
        'OjdET5T6bjiZ1lYm0tBajsPeXhZY4fl5Sv2wuLk2OaQamUlKljlWIv0ozp2n40wJgpuEvKo6Gjc5rXRzFVLtu5nx9KumKG0aWil1giu2fly5E9yAEyhxIgZenoUjQI/HdnROBRZrNh29'
        'jFkLkWOaiYIpc97bnEXuv2F18VQcZbhCyXV/RASYqrLROh71ldCAk43isgR4dzzUop5rP8tBcjX5YUztRXlzoHmAO/MYU9YirzBzlLdsXSobJptu1KUxsChrKhtV+3LroWjr0FMpS92R'
        'keaO701fZFPH/zfut26cmvvPXjuF/zOXb7f7CU1czfA6BgAA'
    ),
}


def payload(key):
    return json.loads(gzip.decompress(base64.b64decode("".join(PAYLOADS[key]))).decode("utf-8"))


def md5(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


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


def backup(path):
    bak = path + ".bak-" + SLUG
    if os.path.exists(path) and not os.path.exists(bak):
        shutil.copy2(path, bak)


def write(path, text):
    backup(path)
    mode = os.stat(path).st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="." + os.path.basename(path) + ".")
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", required=True, choices=sorted(ENTRIES))
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--root", default="")
    args = parser.parse_args()
    where = lambda live: (args.root.rstrip("/") + live) if args.root else live
    entries = ENTRIES[args.host]
    plan, drift = [], []
    for live, before, after, key in entries:
        path = where(live)
        try:
            text = read(path)
        except OSError:
            drift.append("%s: cannot read" % path)
            continue
        have = md5(text)
        if have == after:
            print("  [ok] %s already installed" % path)
        elif have != before:
            drift.append("%s: md5 %s, expected %s (59bd11e) or %s (installed)" % (path, have, before, after))
        else:
            try:
                plan.append((path, patched(text, payload(key)), after))
            except ValueError as error:
                drift.append("%s: %s" % (path, error))
    for path, new, want in plan:
        if md5(new) != want:
            sys.exit("%s: the payload is not the repo's file (md5 %s, expected %s)" % (path, md5(new), want))
    for line in drift:
        print("  [!!] DRIFT %s" % line)
    if drift:
        print("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1
    if not plan:
        print("already installed: every file has the repo's md5, nothing to do")
        return 0
    for path, new, _want in plan:
        if not args.apply:
            print("  [ ? ] %s would be replaced" % path)
        else:
            write(path, new)
            print("  [->] %s, md5 %s" % (path, md5(read(path))))
    if args.apply:
        for live, _before, after, _key in entries:
            if md5(read(where(live))) != after:
                sys.exit("%s: not the repo's file after install" % where(live))
        print("installed: every file has the repo's md5")
    return 0


if __name__ == "__main__":
    sys.exit(main())
