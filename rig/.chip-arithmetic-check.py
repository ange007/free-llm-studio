#!/usr/bin/env python3
"""Print each live room's three signals and the chip it gets, then check the arithmetic.

The check is the cheapest proof the classification is total, which is what
`rig-panel-11-a-working-room-reads-as-merged` asks for: the four chip counts must sum to `all` and no
room may appear in two chips. The counting expressions here are the page's own, copied verbatim from
`drawTasks()` after the patch:

    const counts = {all: TASKS.length};
    CHIPS.forEach(name => { counts[name] = TASKS.filter(x => x.state === name).length; });

Run on the panel host: `python3 /tmp/chipcheck.py`.
"""
import json
import sys
import urllib.request

CHIPS = ("working", "live", "merged", "gone")
URL = "http://127.0.0.1:8099/api/tasks"


def main():
    with urllib.request.urlopen(URL, timeout=300) as answer:
        tasks = json.load(answer)

    print("room      execution_status  ahead  dirty  merged_into_base  branch?  -> chip")
    for row in sorted(tasks, key=lambda x: x["cid"]):
        print("%-8s  %-16s  %5s  %5s  %-16s  %-7s  -> %s"
              % (row["cid"][:8], row.get("execution_status") or "-", row["ahead"], row["dirty"],
                 row.get("merged_into_base"), "yes" if row.get("branch") else "no", row["state"]))

    counts = {"all": len(tasks)}
    for name in CHIPS:
        counts[name] = len([1 for row in tasks if row["state"] == name])
    print()
    print("chips: " + "  ".join("%s=%d" % (name, counts[name]) for name in CHIPS) +
          "   all=%d" % counts["all"])
    total = sum(counts[name] for name in CHIPS)
    print("sum(four chips) = %d, all = %d" % (total, counts["all"]))

    # Two independent things: the counts add up, and no card can be in two chips because its `state` is
    # a single value out of the four. The second is what makes the first stay true.
    twice = [row["cid"][:8] for row in tasks
             if len([1 for name in CHIPS if row["state"] == name]) != 1]
    print("rooms in two chips or in none: %s" % (twice or "none"))
    merged_but_working = [
        "%s (dirty=%s status=%s)" % (row["cid"][:8], row["dirty"], row.get("execution_status"))
        for row in tasks
        if row["state"] == "merged" and (row["dirty"] or
                                         str(row.get("execution_status") or "").lower() in
                                         ("running", "idle", "paused", "stuck"))]
    print("rooms called `merged` while running or dirty: %s" % (merged_but_working or "none"))

    ok = total == counts["all"] and not twice and not merged_but_working
    print("VERDICT: " + ("the classification is total and nothing dirty is called merged"
                        if ok else "FAILED"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
