# -*- coding: utf-8 -*-
"""`model-watch`'s report had a version number that named two different documents. This gives it one.

`rig-repo-05`'s last open item, in its own words: *two tools with one name and one version number*.
Measured again before touching anything, 2026-09-13:

    104 (gateway)  /var/lib/model-watch/report.json  "version": 1
                   keys: always day deep gateway lanes money problems pruned slow throttled version written
    109 (devtools) /var/lib/model-watch/report.json  "version": 1
                   keys: always checked day deep fresh money problems quiet version written

Neither shape is described anywhere. `docs/contract.md` documents `usage.json`, `guard.json` and
`health.json` and says nothing at all about the report - which is the seam the contract was written
for. The single consumer, `model-watch-notify`, checked `version == 1` and accepted either, then read
the four keys the two happen to share. That check could never have failed, so it was never a check.

Three changes, and they are one decision:

* **`docs/contract.md` gains §3c**, describing the measurement report - the core tool's shape, because
  that is the one written by the tool the contract's own §5 describes ("It does not notify"). The
  differences are recorded there rather than summarised: `fresh` is a *repetition* rule and `quiet` is
  a command-line flag, and both are statements about an audience, which §5 assigns to the consumer.

* **`REPORT_VERSION` becomes 2** in the core's `model-watch`. Contract §6: "Change or remove a field,
  or change what a value means: bump `version`". Version 1 meant two things, which is worse than
  either; 2 means the one shape §3c writes down.

* **`model-watch-notify` reads version 2 and checks the shape**, not only the number. It refuses on
  either, in the same words it already used. `lanes` is in the required set although the notifier does
  not read it: it is the field that tells the measurement report apart from the pre-split document,
  and a consumer that validates only the fields it happens to use is exactly how one number came to
  mean two shapes without anybody noticing.

Two smaller things fall out of the same read and are done here because leaving them would be leaving a
known defect beside a fix for its sibling:

* `fresh = report.get("fresh") or []` in the notifier is assigned and never used - a read of a field
  only the pre-split shape has. Removed, with the reason in its place.
* the notifier records the report's `written` stamp once it has acted on it, so one measurement is
  told once. It gains that meaning in this pass because the measurement is moving to the gateway host:
  a rig where gateway and messenger share a host wires this as `ExecStartPost=` on the core's unit,
  and a rig where they do not carries the report and runs this on a timer. A host with both must not
  send the spend line twice; `problems` were already deduplicated by day and `money` never was.

Idempotent: each file is skipped when it already carries the new value. Validated with `ast.parse`
before install, written through a temporary file with the original mode, `.bak-one-report-one-version`
beside each changed file.

    python rig/.one-report-one-version.py \\
        --contract docs/contract.md \\
        --watch devtools-stacks/litellm/model-watch \\
        --notify devtools-stacks/host-scripts/model-watch-notify
"""
import argparse
import ast
import os
import sys


# --------------------------------------------------------------------------- docs/contract.md

CONTRACT_CURRENT_OLD = """Current: **version 1** for `usage.json` and `guard.json`, **version 2** for `health.json` (2026-09-08)."""
CONTRACT_CURRENT_NEW = """Current: **version 1** for `usage.json` and `guard.json`, **version 2** for `health.json` (2026-09-08)
and **version 2** for the `model-watch` report (2026-09-13)."""

CONTRACT_SECTION_OLD = """## 4. Exit codes"""
CONTRACT_SECTION_NEW = """## 3c. `/var/lib/model-watch/report.json`

Written by `model-watch` on the host the gateway runs on, daily in this rig. **What a lane answered
with, as against what it is configured to answer with** - a chain that has silently fallen through to
its second choice is working by every status counter and is not what was asked for.

```
version           2
written           epoch seconds
day               "YYYY-MM-DD", the measurement's own day, so a consumer need not guess a timezone
gateway           the base URL that was measured
problems[]        one sentence each: a lane answered by something other than its primary, an alias
                  that is not in the config, a link that answers nothing, a chain that was pruned
throttled[]       rate-limited right now. Separate from problems on purpose: a spent allowance and a
slow[]            timed out.          dead model both stop work, but only one needs the chain changed
money[]           a paid alias past 80% of its ceiling today
lanes{}           per lane, what was measured:
  ok              true when the lane answered at all
  primary         the model configured first in the chain
  answered        the model that actually answered        (ok only)
  on_primary      answered == primary                     (ok only)
  kind, error     why it did not answer                   (not ok only)
  seconds         how long it took
deep              true when this pass swept every link in every chain, not only the lane heads
pruned[]          {alias, removed} - links dropped from a chain after two silent sweeps
always            true when a person asked for a report whether or not anything is wrong
```

A consumer must check `version` **and** that the fields it needs are there, because version 1 was not
one document. Until 2026-09-13 two tools were called `model-watch` and both wrote `"version": 1`: the
measurement above, and a pre-split copy on this rig's devtools host whose keys were `always checked
day deep fresh money problems quiet version written`. It carried no `lanes`, `gateway`, `throttled`,
`slow` or `pruned`, and it carried two fields the core has no business writing - `fresh`, a "not the
same complaint twice" list, and `quiet`, a command-line flag. Both are statements about an audience,
which §5 gives to the consumer. Version 2 is the shape above and nothing else.

## 4. Exit codes"""


# --------------------------------------------------------------------------- the core's model-watch

WATCH_OLD = """REPORT_VERSION = 1                                       # docs/contract.md, the model-watch report"""
WATCH_NEW = """# 2 rather than 1 because 1 named two documents: this report, and the one a pre-split copy of this
# tool wrote on the rig's devtools host with a different key set and the same number. docs/contract.md
# §3c says which shape 2 is, and what the other one carried.
REPORT_VERSION = 2                                       # docs/contract.md §3c, the model-watch report"""


# --------------------------------------------------------------------------- model-watch-notify

NOTIFY_CONST_OLD = '''REPORT = "/var/lib/model-watch/report.json"
SEEN = "/var/lib/model-watch/notified.json"
STALE_MINUTES = 180
CONTRACT_VERSION = 1'''
NOTIFY_CONST_NEW = '''# Where the measurement leaves its report. The default is the local path the core writes, which is the
# right one for a rig whose gateway and whose messenger are the same host. This rig's gateway is its
# own container, so `litellm-usage-push` carries the file to this same path; the override exists so a
# run can be pointed at a copy without moving anything.
REPORT = os.environ.get("MODEL_WATCH_REPORT", "/var/lib/model-watch/report.json")
SEEN = "/var/lib/model-watch/notified.json"
STALE_MINUTES = 180
CONTRACT_VERSION = 2                                  # docs/contract.md §3c, the model-watch report

# The number alone was not a check, and that is why this file changed. Two different tools called
# `model-watch` each wrote a report saying `"version": 1`, with different key sets, and a test of the
# number accepted both. So the shape is tested too.
#
# `lanes` is in this list although nothing below reads it. It is the field that tells the measurement
# report apart from the pre-split document that also called itself version 1, and a consumer that
# validates only the fields it happens to use is exactly how one number came to mean two shapes.
SHAPE = (("written", (int, float), "a number"),
         ("day", str, "a string"),
         ("problems", list, "a list"),
         ("money", list, "a list"),
         ("lanes", dict, "an object"),
         ("always", bool, "true or false"))'''

NOTIFY_HELPER_OLD = '''def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])'''
NOTIFY_HELPER_NEW = '''def shape_complaint(report):
    """Empty when the report is the document `docs/contract.md` §3c describes, else what is wrong.

    Presence and type only, and only for the fields in SHAPE: the contract says adding a field is not
    a version bump, so a key this tool has never heard of is never an error here.
    """
    for name, kind, expected in SHAPE:
        if name not in report:
            return "it carries no `%s`" % name
        if not isinstance(report[name], kind):
            return "`%s` is %s where the contract says %s" % (
                name, type(report[name]).__name__, expected)
    return ""


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])'''

NOTIFY_CHECK_OLD = '''        say("the report is version %s and this reads version %d - see docs/contract.md"
            % (report.get("version"), CONTRACT_VERSION))
        return 1
'''
NOTIFY_CHECK_NEW = '''        say("the report is version %s and this reads version %d - see docs/contract.md"
            % (report.get("version"), CONTRACT_VERSION))
        return 1

    wrong = shape_complaint(report)
    if wrong:
        # A number that matches and a shape that does not is the worse of the two cases: a document
        # claiming to be something it is not, which is read confidently and describes another rig.
        say("the report says version %d but %s - refusing rather than guessing (docs/contract.md)"
            % (CONTRACT_VERSION, wrong))
        return 1
'''

NOTIFY_FRESH_OLD = '''    problems = report.get("problems") or []
    money = report.get("money") or []
    fresh = report.get("fresh") or []

    if not problems and not money and not (args.always or report.get("always")):
        say("nothing wrong, nothing to send")
        return 0

    try:
        seen = json.load(io.open(SEEN, encoding="utf-8"))
    except Exception:                                             # noqa: BLE001
        seen = {}
    today = report.get("day") or time.strftime("%Y-%m-%d")'''
NOTIFY_FRESH_NEW = '''    problems = report.get("problems") or []
    money = report.get("money") or []
    # There was a `fresh = report.get("fresh")` here that nothing read. `fresh` was the pre-split
    # tool's own "not the same complaint twice" list - the repetition rule, computed inside the
    # measurement, which is the half with no business knowing that somebody already read yesterday's
    # message. That rule is this file's, and it is `seen`, below.

    try:
        seen = json.load(io.open(SEEN, encoding="utf-8"))
    except Exception:                                             # noqa: BLE001
        seen = {}

    # One measurement is told once. Where the gateway and the messenger are the same host this runs as
    # `ExecStartPost=` on the core's own unit; where they are not, the report is carried and this runs
    # on its own timer. A host that ends up with both must not send the spend line twice: `problems`
    # are deduplicated by day below and `money` never was. The key is the report's own `written`
    # stamp, so a new measurement is always considered, and a person asking with `--always` is told.
    if not args.always and str(report.get("written")) == str(seen.get("__written__")):
        say("this measurement has already been acted on (written %s) - nothing to send"
            % report.get("written"))
        return 0

    if not problems and not money and not (args.always or report.get("always")):
        say("nothing wrong, nothing to send")
        return 0

    today = report.get("day") or time.strftime("%Y-%m-%d")'''

NOTIFY_RECORD_OLD = '''        for problem in problems:
            seen[problem] = today
        os.makedirs(os.path.dirname(SEEN), exist_ok=True)'''
NOTIFY_RECORD_NEW = '''        for problem in problems:
            seen[problem] = today
        seen["__written__"] = report.get("written")
        os.makedirs(os.path.dirname(SEEN), exist_ok=True)'''


SLUG = ".bak-one-report-one-version"


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def check_python(text):
    ast.parse(text)


def check_text(text):
    if not text.strip():
        raise SystemExit("  [!!] the result is empty")


def patch(path, guard, edits, validate):
    """Apply every edit or none, keeping the file's mode, with the previous text beside it."""
    if not os.path.isfile(path):
        print("  [!!] %s: not here" % path)
        return 0
    text = read(path)
    if guard in text:
        print("  %s: already carries this change - skipped" % os.path.basename(path))
        return 0
    for old, new in edits:
        if old not in text:
            raise SystemExit("  [!!] %s: anchor not found, refusing to guess:\n      %s"
                             % (path, old.strip().splitlines()[0]))
        text = text.replace(old, new, 1)
    validate(text)
    mode = os.stat(path).st_mode
    with open(path + SLUG, "w", encoding="utf-8", newline="") as backup:
        backup.write(read(path))
    tmp = path + ".tmp-one-report-one-version"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    print("  %s: changed (previous text at %s)"
          % (os.path.basename(path), os.path.basename(path) + SLUG))
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--contract", action="append", default=[])
    parser.add_argument("--watch", action="append", default=[])
    parser.add_argument("--notify", action="append", default=[])
    args = parser.parse_args()

    changed = 0
    for path in args.contract:
        changed += patch(path, "## 3c. `/var/lib/model-watch/report.json`",
                         [(CONTRACT_CURRENT_OLD, CONTRACT_CURRENT_NEW),
                          (CONTRACT_SECTION_OLD, CONTRACT_SECTION_NEW)], check_text)
    for path in args.watch:
        changed += patch(path, "REPORT_VERSION = 2", [(WATCH_OLD, WATCH_NEW)], check_python)
    for path in args.notify:
        changed += patch(path, "CONTRACT_VERSION = 2",
                         [(NOTIFY_CONST_OLD, NOTIFY_CONST_NEW),
                          (NOTIFY_HELPER_OLD, NOTIFY_HELPER_NEW),
                          (NOTIFY_CHECK_OLD, NOTIFY_CHECK_NEW),
                          (NOTIFY_FRESH_OLD, NOTIFY_FRESH_NEW),
                          (NOTIFY_RECORD_OLD, NOTIFY_RECORD_NEW)], check_python)
    print("  %d file(s) changed" % changed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
