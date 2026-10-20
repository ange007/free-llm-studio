#!/usr/bin/env python3
"""Install the pre-dispatch check rule (2026-10-04) on the devtools host (LXC 109).

    --host devtools   /usr/local/bin/rig-autodispatch, /usr/local/bin/review-server and the panel's Now page

What changes: both scripts ask `rigcore.onbase.dispatch_verdict` (the one rule, `rigcore.common.measure.unmeasurable`, is also
the scout's, the splitter's and the gate's) before a room is spent on a task. rig-autodispatch holds a task whose `check:`
cannot be measured, or whose existing test is already green on the base, with a Ukrainian reason on the panel (new hold codes
`check_*`), and marks a bare suite or build "regression only"; review-server's dispatch endpoint refuses the same checks. The
Now page draws that note. Both scripts import `rigcore.onbase`, which is NEW, so the rigcore half goes FIRST, by
`devtools-stacks/rig-core/install --ref <sha>` (it also carries `rigcore.gate.base`, the fail-to-pass run after an attempt,
and the panel's hold lines). Both import it behind a try: on an older rigcore they dispatch as they always did. rig-autodispatch
is run by a timer and picks its change up on the next tick; review-server needs `systemctl restart review-server` (the
operator's). The page is read on every request.

The live files are those committed in d45591c (verified with md5sum on 109 on 2026-10-04). A file is replaced only when its live
md5 is exactly that; the md5 of the target means "already installed"; anything else is drift and nothing at all is written. A
change travels as anchored hunks applied to the live text (an anchor found other than once is drift too), and the result must
have the repo's md5. A `.bak-check-measurable-before-dispatch-2026-10-04` copy is kept beside each file it replaces.

    python3 .check-measurable-before-dispatch-2026-10-04.py --host devtools            check, change nothing (exit 1 on drift)
    python3 .check-measurable-before-dispatch-2026-10-04.py --host devtools --apply    write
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

SLUG = "check-measurable-before-dispatch-2026-10-04"

# host -> [(live path, md5 live now = d45591c, md5 after = the repo's file, payload key)]
ENTRIES = {
    'devtools': [
        ('/usr/local/bin/rig-autodispatch', 'f41bdf15adcb24c2a2dc214f999a75ab', '0fc5bf89efdd1e2968b4df0e22a94066', 'host_scripts_rig_autodispatch'),
        ('/usr/local/bin/review-server', '14f305adb2276b7ca98bf8ea2be23b92', '7bbff15f8577e3d499e34a17745abf6b', 'host_scripts_review_server'),
        ('/usr/local/share/review-panel/pages/now.html', 'b47ab467bc8d64fcf196377f1a0a5471', 'e8de7f4d13d18bb687b72670c8368058', 'review_panel_pages_now_html'),
    ],
}

PAYLOADS = {
    'host_scripts_rig_autodispatch': (
        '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'
    ),
    'host_scripts_review_server': (
        'H4sIAJCLwmoC/+1VbW/bNhD+KwcFAWxA0tw06DYD+WC4DtbFiQpbxT5EAU1JJ4u1TBok3dQY9t93pOTXYSuwb8XGADFfjs8999zx9PwcXMFafUEDCzaeTe/ZaDpNfpt+mKeT9+zTUzobjR8m7xcgrM'
        'GmCkFp4GVJ1mvUS4w3qhHFbgFWweKXZJ6y+eh+sogzKdYbpS1osSyUxrhQ67WS8abhBbniBlg7/TtDrdQ632rpTfeLTFZarQ+mamvJGqFD6GUSaCSf0nHyOGGPo9nDZBYe1vN0lE7mx3WaJNPzFXsa'
        'PV5asPnHyThskTt/zCrVsII3TQgaZYma7U8MFlYoSfZBCN+VsFfOLlpyi9HN4OZd9GYQDW4jHhU1FqtImGiN3Gw1zxuMcqwIMCqF2XBb1BGXZVRx0URWRRtuTMQri3oIauPE4A1EwCWohpTasyHhGg'
        'JEqImGVBIzafVu2Op8QVzJ3Fk6vu00k/i1wI2FD95worXS3dXOAu7gyYN+P/XyEsJzABdDKouMe5teFrhswVOSQkniWSyhV++WAiX2Myq3GpuS5bsQjNU9dJr0n4dvbgYv/U7VCrR6jZdoCSpXX6lE'
        'gj4lpnReTo6sKhWddIK6odG6gvk9C9QqC4ZwzxuDIWSB9+J2aPoF9Q4IFoQEW3MLlWhIagNWFCviGlGhwyuXlooUyLgUhQ29aw4usCz4I4Tbwc8Hsi51zBTaldgZGYOWqVXYzZxElO52YblZsVxzWd'
        'S9jVaf0flwm/0jwLmm2XZw+/ZH8D+l+3/71s9zP6+ywOvW+QSkwOGbl9ocufoLnErX5odr0hqu4YLTaQj9tmX8XwBdAVxBWiMYTs9VbwnHdSe+JWpd0wGV485A77xJuNg5+aO20lRDAoc5avL1QK71'
        'lnqQo0aUCKLuD8mxb2+e7t5twaXjlCO0HY+Y0wWN1dbQtG19HWN3YDYorcMVFMyrsDWBue7GDfXag+77tiSMD9j1phN5j51vPzyQULEi9J4vasc4BJQFKSCXd1mwtVX0k0u7z4GhHY2+8/ukGqjqC0'
        'w3DBclPZaqjolh2bsZuNE/t/OSMPJDarbz15qKiq25XtHdLpR4nwjWpfJY28rEjm38WQnZ+zhLfp2M0zmbJUkaQmdEpe+ohF6J8K88/82g/N75wjyJp/tOJPPTb8Q/BkoR0vv275b+DvaUw6P5Bc63'
        'X8eJjFlQ04fwuOnw/vON7+XlT4gpJ+CHCgAA'
    ),
    'review_panel_pages_now_html': (
        'H4sIAJCLwmoC/+1Ty27bMBD8lYUPsYQaVNxDCziS/ANF3znZRsCIK4mxTFokVcNw8u9dUnJiBT300FtzoShyZrmzO7taTcpOFU5qBcLww7cOO4xEfForgEIr66CFDARr/QU8PsLpaQZ7rRs6bVnYhM'
        'ObF4JBLo50HbWs3xJgtYnZju+jyMxAxpDlsJ6kQv6CouHWZnujD3lq91wNB9t83b2fzz8QDN5BJGmZx7QQK/GwHpz7W/8wANoiMoziPGDheiQkkHKoDZbZNHHcbpchmMID3H7/9AO5Keqv3PCdjU4D'
        'cQHPMWbgKf7Af5/6kNM8vQ+PDu/5q3Na93ma8PycXkLiCBmzBy1VtJ7QNpQoSeBnjb5GlkouLWiFcLs1XCpJ6htJv5GRVaENMoqEDat1I2x8A454QlJ4V9RopkQ9KLCoHKoCfaiSgCigUwINSMfgsw'
        '4BF4F6RrJRpyiLLyU1q/I9abiib5aRnm5LMq+uoGIhpWUQ3P8MggU6Lhs7NMzyo6WmdLsdN8eXEjmS3t6RsUj/c/8G0EX/D/XAKUm2rBS9RJwzwZeS1v49j1u8wl2Yr8ZG9N4LuwvrVX/nuutr8TGk'
        'UrFCd8r92XRDOUZ+W0Bvx8kM3obqnw5Vn69hSjv0pnzt06VP7FKp7UYRPW8kNHgoDOVI/tvQ/r9Du9n8Bqm8GE8MBwAA'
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
            drift.append("%s: md5 %s, expected %s (d45591c) or %s (installed)" % (path, have, before, after))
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
