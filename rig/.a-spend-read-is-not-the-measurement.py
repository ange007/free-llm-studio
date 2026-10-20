# -*- coding: utf-8 -*-
"""`model-watch` threw away a finished measurement because it could not read a spend ceiling.

Found by running the tool through its own unit on 104 while putting the timer there, 2026-09-13 18:33:

    model-watch[33329]:   File "/usr/local/bin/model-watch", line 128, in budgets
    model-watch[33329]:     for item in (api("/model/info") or {}).get("data") or []:
    ...
    model-watch[33329]: urllib.error.URLError: <urlopen error [Errno 111] Connection refused>
    systemd[1]: model-watch.service: Failed with result 'exit-code'.

Two things are wrong with that, and the second is the one that matters.

`main()` already guards the first `/model/info` read and exits 1 with a sentence - "the proxy did not
answer /model/info: ..." - which is the contract's exit code 4: *1 could not read what it needed*. A
traceback is not that sentence. But `budgets()` asks the proxy for `/model/info` a **second** time,
unguarded, and it does so at the point in `main()` where all seven lanes have already been called and
`write_report()` has not yet run. So a spend read that fails discards a completed sweep - every lane
measured, every verdict, the whole reason the run happened - over the section that lists which paid
alias is near its daily ceiling.

It is not a rare window. `model-repair` restarts the proxy on its own timer and was doing exactly that
in the minute this was seen: `Stopping litellm.service` at 18:33:31, the measurement in flight. Now
that the daily timer is on the gateway host, a `model-repair` cycle overlapping 09:20 means no report
at all that day - and `model-watch-notify` would find yesterday's, say it is 24 hours old and blame
the watcher, which would be the only true thing anybody was told.

So: the spend section is allowed to fail on its own. The lanes are still reported, the run still exits
0 - the contract's *"a tool never exits non-zero because a model failed - that is data"* - and the
missing ceilings are printed as the one line they are.

Deliberately not touched: the guarded read at the top of `main()`, which should and does exit 1, and
anything about what is measured. This is one `try` around one call, in the tool this pass is moving,
because the move is what put it on a timer next to a proxy that restarts itself.

Idempotent, `ast.parse` before install, mode preserved, `.bak-spend-read-is-not-the-measurement`
beside the changed file.

    python rig/.a-spend-read-is-not-the-measurement.py --watch devtools-stacks/litellm/model-watch
"""
import argparse
import ast
import os
import sys


OLD = '''    money = []
    print()
    print("== paid ceilings today")
    for alias, used, cap in budgets():'''

NEW = '''    money = []
    print()
    print("== paid ceilings today")
    try:
        ceilings = budgets()
    except Exception as error:                                    # noqa: BLE001
        # Every lane has already been measured at this point and the report is written below, so a
        # spend read that failed is one missing section rather than a reason to discard the run.
        # It fails routinely: `budgets()` asks the proxy for `/model/info` a second time, and
        # `model-repair` restarts the proxy on its own schedule. Measured on 104, 2026-09-13 18:33 -
        # an uncaught URLError here threw away a completed sweep of all seven lanes.
        print("  the spend ceilings could not be read: %s" % str(error)[:90])
        ceilings = []
    for alias, used, cap in ceilings:'''

SLUG = ".bak-spend-read-is-not-the-measurement"


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def patch(path):
    if not os.path.isfile(path):
        print("  [!!] %s: not here" % path)
        return 0
    text = read(path)
    if "ceilings = budgets()" in text:
        print("  %s: already carries this change - skipped" % os.path.basename(path))
        return 0
    if OLD not in text:
        raise SystemExit("  [!!] %s: anchor not found, refusing to guess" % path)
    text = text.replace(OLD, NEW, 1)
    ast.parse(text)
    mode = os.stat(path).st_mode
    with open(path + SLUG, "w", encoding="utf-8", newline="") as backup:
        backup.write(read(path))
    tmp = path + ".tmp-spend-read"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    print("  %s: a failed spend read no longer discards the measurement (previous text at %s)"
          % (os.path.basename(path), os.path.basename(path) + SLUG))
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--watch", action="append", default=[])
    args = parser.parse_args()
    changed = sum(patch(path) for path in args.watch)
    print("  %d file(s) changed" % changed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
