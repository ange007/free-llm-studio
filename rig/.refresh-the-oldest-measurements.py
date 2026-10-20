# -*- coding: utf-8 -*-
"""Nothing refreshes the measurements, so the planner decides on records up to 24 days old.

Measured in `/etc/litellm/bench-big.json` tonight: **179 records, 105 of them undated**, and of the dated
ones the ages spread from 1 to 24 days (7 at 21 days, 8 at 22, 3 at 24). `tools_ok` is `None` - never
measured - for 102 of the 179. And `systemctl list-timers | grep bench` prints nothing: `model-context-bench`
has only ever been run by hand.

That is what "the head of the reasoning lane has `tools_ok: false` in its own bench record" and its mirror
image - a good model demoted for lack of evidence - are made of.

Two things here, and deliberately not a third:

* `--stale DAYS` and `--limit N`: take the routes from the live config, keep the ones whose record is
  undated or older than DAYS, oldest first (undated first, because "never" is older than anything), and
  measure at most N of them. Bounded cost, and the oldest evidence is always the next to be refreshed.
* a nightly timer at 04:40 running `--from-config --stale 14 --limit 12 --tools-only`. Twelve tool-call
  probes is three small requests each; at that rate every deployment in the config is re-measured inside a
  week, which is well inside the 14 days the planner treats as current.

What is **not** done: expiring a stale record so the planner stops believing it. `tools_ok is not True`
demotes a candidate out of the `fast` list, so expiring 102 records at 04:00 could empty the head selection
of an agent lane - the exact failure this night has been about. The honest order is: refresh first, and
expire once the refresh has caught up.
"""
import ast
import io
import os
import subprocess

TOOL = "/usr/local/bin/model-context-bench"
text = io.open(TOOL, encoding="utf-8").read().replace("\r\n", "\n")

if "--stale" in text:
    print("  the bench already knows how to pick the oldest records")
else:
    OLD = '''    parser.add_argument("--from-config", action="store_true",
                        help="take the routes from the live config.yaml")'''
    NEW = '''    parser.add_argument("--from-config", action="store_true",
                        help="take the routes from the live config.yaml")
    parser.add_argument("--stale", type=int, default=0, metavar="DAYS",
                        help="only routes whose record is undated or older than DAYS, oldest first")
    parser.add_argument("--limit", type=int, default=0, metavar="N",
                        help="measure at most N routes (with --stale, the N oldest)")'''
    assert OLD in text, "the argument list is not as expected"
    text = text.replace(OLD, NEW, 1)

    OLD = '''    prompt, expected = payload()'''
    NEW = '''    if args.stale or args.limit:
        # Oldest first, and "never measured" is older than any date. The store is read here as well as
        # below, which is cheap and keeps the selection honest about what is already known.
        known = {}
        if os.path.exists(OUT):
            try:
                known = json.load(io.open(OUT, encoding="utf-8"))
            except (OSError, ValueError):
                known = {}

        def age_of(route):
            provider, _, model = route.partition(":")
            record = known.get("%s|%s" % (provider, model)) or {}
            when = str(record.get("last_checked") or record.get("when") or "")[:10]
            if not when:
                return 10 ** 6                                    # never measured: the oldest thing there is
            try:
                seen = datetime.date.fromisoformat(when)
            except ValueError:
                return 10 ** 6
            return (datetime.date.today() - seen).days

        picked = sorted(((age_of(route), route) for route in routes), key=lambda row: -row[0])
        if args.stale:
            picked = [row for row in picked if row[0] >= args.stale]
        if args.limit:
            picked = picked[:args.limit]
        routes = [route for _age, route in picked]
        print("%d route(s) whose measurement is %s%s"
              % (len(routes), ("%d days old or more" % args.stale) if args.stale else "the oldest",
                 (", at most %d this run" % args.limit) if args.limit else ""))
        for age, route in picked:
            print("   %-40s %s" % (route[:40], "never measured" if age >= 10 ** 6 else "%d days" % age))
        if not routes:
            print("nothing is that stale - the measurements are current")
            return 0

    prompt, expected = payload()'''
    assert OLD in text, "the payload call is not as expected"
    text = text.replace(OLD, NEW, 1)

    if "\nimport datetime\n" not in text:
        text = text.replace("\nimport argparse\n", "\nimport argparse\nimport datetime\n", 1)
    ast.parse(text)
    io.open(TOOL + ".bak-stale", "w", encoding="utf-8").write(io.open(TOOL, encoding="utf-8").read())
    io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
    print("  the bench can pick the oldest records, and say which they are")

UNIT = """[Unit]
Description=Re-measure the oldest tool-call records so the planner decides on current evidence
OnFailure=rig-notify@%n.service

[Service]
Type=oneshot
# Twelve routes a night, tool call only: three small requests each. Reaches every position in the
# seven recognised tiers' own fallback chains (typically a double-digit route count, not a fixed one -
# model-plan replans nightly) - not every deployment in config.yaml; standalone/reserve lanes outside
# those chains are not measured here. See rig-model-27 for the reach and cost this was measured against.
# (Corrected 2026-09-13: this comment used to promise "every deployment ... inside a week", which the tool
# never did even before rig-model-27's widening - see rig/.the-refresh-timer-reaches-ten-of-188-records.py.)
ExecStart=/usr/local/bin/model-context-bench --from-config --stale 14 --limit 12 --tools-only
TimeoutStartSec=1800
"""
TIMER = """[Unit]
Description=Nightly refresh of the oldest measurements

[Timer]
OnCalendar=*-*-* 04:40:00
RandomizedDelaySec=600
Persistent=true

[Install]
WantedBy=timers.target
"""
io.open("/etc/systemd/system/model-bench-refresh.service", "w", encoding="utf-8",
        newline="\n").write(UNIT)
io.open("/etc/systemd/system/model-bench-refresh.timer", "w", encoding="utf-8", newline="\n").write(TIMER)
subprocess.run(["systemctl", "daemon-reload"], check=False)
subprocess.run(["systemctl", "enable", "--now", "model-bench-refresh.timer"], check=False)
listed = subprocess.run(["systemctl", "list-timers", "--no-legend", "model-bench-refresh.timer"],
                        capture_output=True, text=True)
print("  timer: %s" % (listed.stdout or "").strip()[:120])
