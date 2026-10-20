# -*- coding: utf-8 -*-
"""Check the rig-model-06 claims against the gateway itself, rather than against the report.

Counts the records by key, confirms the shared probe exists and that both tools import it instead of
keeping a copy, and asks the proxy about the model at the centre of the original disagreement. Prints
numbers only - no key values, and no request bodies.
"""
import io
import json
import os
import subprocess

BENCH = "/etc/litellm/bench-big.json"
PROBE = "/usr/local/lib/free-llm/tool_probe.py"


def sh(*command):
    got = subprocess.run(command, capture_output=True, text=True, timeout=180)
    return ((got.stdout or "") + (got.stderr or "")).strip()


print("=== the shared probe")
print("%s: %s" % (PROBE, "present, %d lines" % len(io.open(PROBE, encoding="utf-8").read().split("\n"))
                  if os.path.exists(PROBE) else "ABSENT"))
for tool in ("/usr/local/bin/model-context-bench", "/usr/local/bin/model-guard"):
    text = io.open(tool, encoding="utf-8").read()
    print("%-34s imports tool_probe: %-5s | lines %d | own fixture left: %s"
          % (os.path.basename(tool), "tool_probe" in text, len(text.split("\n")),
             text.count("old_str")))

print("=== records in bench-big.json, by verdict")
records = json.load(io.open(BENCH, encoding="utf-8"))
rows = records if isinstance(records, list) else list(records.values())


def tally(key):
    out = {"true": 0, "false": 0, "none": 0}
    for row in rows:
        value = row.get(key)
        out["true" if value is True else "false" if value is False else "none"] += 1
    return out


print("total %d | tools_ok %s | tools_ok_direct %s" % (len(rows), tally("tools_ok"),
                                                       tally("tools_ok_direct")))
paths = {}
for row in rows:
    paths[str(row.get("tools_path"))] = paths.get(str(row.get("tools_path")), 0) + 1
print("tools_path: %s" % json.dumps(paths, sort_keys=True))

print("=== the fixture the probe now sends (field names only)")
probe = io.open(PROBE, encoding="utf-8").read()
for name in ("edit_file", "old_str", "new_str", "required"):
    print("  %-10s %d occurrence(s)" % (name, probe.count(name)))

print("=== what --check says about the path")
check = sh("/usr/local/bin/model-plan", "--check")
lines = [l for l in check.split("\n") if "via" in l or "tools" in l][:6]
print("\n".join(lines) or "(nothing mentioning a path)")

print("=== nemotron, the model the disagreement was about")
for row in rows:
    if "nemotron-3-super-120b" in str(row.get("model", "")):
        print("  %s | tools_ok %s | direct %s | path %s | note %s"
              % (row.get("model"), row.get("tools_ok"), row.get("tools_ok_direct"),
                 row.get("tools_path"), str(row.get("tools_note"))[:60]))

print("=== is CLINE_API_KEY really absent")
env = io.open("/etc/litellm/.env", encoding="utf-8").read()
print("  named in .env: %s | cline deployments in config: %d"
      % ("CLINE_API_KEY" in env,
         io.open("/etc/litellm/config.yaml", encoding="utf-8").read().count("CLINE_API_KEY")))

print("=== the refresh timer")
print(sh("systemctl", "list-timers", "model-bench-refresh.timer", "--no-pager").split("\n")[1]
      if len(sh("systemctl", "list-timers", "model-bench-refresh.timer", "--no-pager").split("\n")) > 1
      else "(no timer)")
