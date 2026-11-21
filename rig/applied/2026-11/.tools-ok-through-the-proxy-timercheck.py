"""Would the nightly refresh spread the corrected measurement, or the old one? Computed, not measured.

`model-bench-refresh.service` runs exactly

    /usr/local/bin/model-context-bench --from-config --stale 14 --limit 12 --tools-only

so two things decide the answer, and both can be checked without spending a single request:

  1. is the file that timer executes the patched one - does it import tool_probe and call measure_tools;
  2. for each route that selection would pick tonight, does a gateway address exist? A route with one gets
     a `tools_ok` measured on the rooms' path. A route without one records `unrouted` and only its
     `tools_ok_direct` moves, which is honest but is not the fix arriving.

Prints the twelve routes the timer would take next, oldest first, with the path each would be measured on.
"""
import datetime
import io
import json
import os

import subprocess
import sys

sys.path.insert(0, "/usr/local/lib/free-llm")
import tool_probe as tp                                            # noqa: E402

TOOL = "/usr/local/bin/model-context-bench"
STORE = "/etc/litellm/bench-big.json"
UNIT = "/etc/systemd/system/model-bench-refresh.service"


def main():
    body = io.open(TOOL, encoding="utf-8").read()
    unit = io.open(UNIT, encoding="utf-8").read() if os.path.exists(UNIT) else ""
    exec_line = next((l.strip() for l in unit.splitlines() if l.startswith("ExecStart=")), "")
    print("the timer runs: %s" % exec_line)
    print("that file imports tool_probe : %s" % ("import tool_probe" in body))
    print("that file calls measure_tools: %s" % ("measure_tools(provider, model" in body))
    print("its fixture (from the module): %s" % tp.fixture_id())
    print()

    # The bench's own selection, recomputed here so the answer is about the routes it will really take.
    routes = subprocess.check_output(
        [sys.executable, "-c",
         "import runpy,sys;sys.argv=['x'];"
         "src=open(%r).read();"
         "ns={};exec(compile(src.split('def main()')[0],'bench','exec'),ns);"
         "print('\\n'.join(ns['routes_from_config']()))" % TOOL],
        stderr=subprocess.STDOUT, timeout=120).decode().split()
    known = json.load(io.open(STORE, encoding="utf-8"))

    def age(route):
        provider, _, model = route.partition(":")
        record = known.get("%s|%s" % (provider, model)) or {}
        when = str(record.get("tools_when") or record.get("tools_direct_when")
                   or record.get("last_checked") or record.get("when") or "")[:10]
        if not when:
            return 10 ** 6
        try:
            return (datetime.date.today() - datetime.date.fromisoformat(when)).days
        except ValueError:
            return 10 ** 6

    # Every route in the config, not only the twelve oldest: what matters is that no route the timer can
    # ever pick falls back to the direct call, and the selection rotates through all of them inside a week.
    picked = sorted(((age(r), r) for r in routes), key=lambda row: -row[0])
    print("every route in the live config (the timer takes the 12 oldest of these each night):")
    proxy, unrouted = 0, 0
    for days, route in picked:
        provider, _, model = route.partition(":")
        litellm_model, is_deployment = tp.litellm_model_for(provider, model)
        if is_deployment:
            _address, label, _floor = tp.proxy_address(litellm_model)
        else:
            label = "unrouted"
        if label.startswith("proxy:"):
            proxy += 1
        else:
            unrouted += 1
        print("   %-46s %-14s %s" % (route[:46],
                                     "never" if days >= 10 ** 6 else "%d days" % days, label))
    print()
    print("%d of %d would be measured through the gateway, %d have no gateway address"
          % (proxy, len(picked), unrouted))

    return 0


if __name__ == "__main__":
    sys.exit(main())
