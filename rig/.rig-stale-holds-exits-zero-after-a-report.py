#!/usr/bin/env python3
"""rig-stale-holds exits 0 after a report it made (s2 of rig-host-2026-10-03).

THE MEASUREMENT (2026-10-03)

`rig-stale-holds` returned 1 whenever any hold was `stale-reported` - by design, "exits 1 when it reports
anything" - and its systemd service therefore sat in `failed` on 109 and 104 with a log line like
'4 hold(s) checked: 1 fresh, 3 stale-reported'. A unit that is red whenever it works makes
`systemctl --failed` mean nothing, and OnFailure= (s1) would notify on every run.

WHAT CHANGES

`main()` returns 0 once the report is made. A new `--strict` flag keeps the old exit code (1 when a hold is
stale-reported) for a caller that wants it. A run that cannot check still fails (an exception, as before).

Idempotent (marker `rig-host-2026-10-03`), anchors exact, `ast.parse` before and after, a `.bak-<slug>`
backup, and a drift check against the repo copy when RIG_STALE_HOLDS_REPO is given.

Run as root on 109 and on 104:  python3 rig/.rig-stale-holds-exits-zero-after-a-report.py
Test against a copy:             RIG_STALE_HOLDS=/tmp/copy python3 ...
"""
import ast
import os
import shutil
import sys
from pathlib import Path

SLUG = "rig-stale-holds-exits-zero-after-a-report"
TARGET = Path(os.environ.get("RIG_STALE_HOLDS", "/usr/local/bin/rig-stale-holds"))
MARKER = "rig-host-2026-10-03: a report that was made is a success"

if not TARGET.is_file():
    sys.exit("no rig-stale-holds at %s" % TARGET)

src = original = TARGET.read_text(encoding="utf-8")

EDITS = [
    ('''    parser.add_argument("--quiet", action="store_true", help="only the summary and stale rows")
    args = parser.parse_args(argv)
''',
     '''    parser.add_argument("--quiet", action="store_true", help="only the summary and stale rows")
    parser.add_argument("--strict", action="store_true",
                        help="exit 1 when a hold is stale-reported (default: 0 after a successful report)")
    args = parser.parse_args(argv)
'''),
    ('''    return 1 if counts.get("stale-reported") else 0
''',
     '''    # rig-host-2026-10-03: a report that was made is a success. Exiting 1 here kept rig-stale-holds.service
    # permanently `failed` on every host whenever a hold was stale, so `systemctl --failed` stopped meaning
    # anything. `--strict` keeps the old exit code for a caller that wants it.
    return 1 if (args.strict and counts.get("stale-reported")) else 0
'''),
]

if MARKER not in src:
    for i, (old, _new) in enumerate(EDITS, 1):
        if src.count(old) != 1:
            sys.exit("anchor %d missing or ambiguous (%d hits) - the live file has drifted from the repo copy "
                     "this patch was written against; read it before patching" % (i, src.count(old)))
    for old, new in EDITS:
        src = src.replace(old, new, 1)

repo = os.environ.get("RIG_STALE_HOLDS_REPO")
if repo and MARKER in src and Path(repo).read_text(encoding="utf-8") != src:
    sys.exit("the patched file differs from %s - the live copy carries other changes; reconcile first" % repo)

if src == original:
    print("%s: already installed, nothing to do" % SLUG)
    sys.exit(0)

ast.parse(src)
backup = TARGET.with_name(TARGET.name + ".bak-" + SLUG)
if not backup.exists():
    shutil.copy2(TARGET, backup)
tmp = TARGET.with_name(TARGET.name + ".tmp-" + SLUG)
with open(tmp, "w", encoding="utf-8") as handle:
    handle.write(src)
    handle.flush()
    os.fsync(handle.fileno())
shutil.copystat(TARGET, tmp)
os.replace(tmp, TARGET)

live = TARGET.read_text(encoding="utf-8")
ast.parse(live)
if "--strict" not in live or "args.strict" not in live:
    sys.exit("post-install check failed: the installed file does not carry the change")
print("%s: installed into %s (backup %s)" % (SLUG, TARGET, backup.name))
print("  then clear the red state: systemctl reset-failed rig-stale-holds.service")
