# -*- coding: utf-8 -*-
"""Issue a key for a workstation: the free lanes only, its own ceiling, and not the master key.

The master key opens every route including the paid ones and has no limit - it stays on the gateway host,
which is the rule we already follow for the panel. A workstation gets a virtual key instead:

* **models**: the free lanes and the Anthropic aliases in front of them. The paid lanes (`plan-paid`,
  `review-paid`, anything on the opencode purse) are simply not on the list, so an agent left looping on a
  laptop cannot spend real money.
* **rpm**: 60. A coding agent in a tight loop is the one thing that empties a free daily allowance in an
  hour, and the rig's own rooms share that allowance.
* **budget**: 2 USD a month. Free models bill zero, so this is a tripwire rather than a limit - if it ever
  moves, something is routing to a paid model and the key stops instead of the invoice growing.

Prints the key once. It is not stored here: `/key/info` can always show what a key is allowed to do, and a
lost key is re-issued rather than recovered.
"""
import io
import json
import urllib.request

PROXY = "http://127.0.0.1:4000"

MODELS = ["reasoning", "code", "review", "plan", "fast", "bulk",
          "claude-opus-5", "claude-sonnet-5", "claude-fable-5",
          "claude-opus-4-5", "claude-sonnet-4-5", "claude-haiku-4-5",
          "claude-haiku-4-5-20251001", "claude-3-5-haiku-20241022", "claude-3-5-sonnet-20241022"]


def master():
    for line in io.open("/etc/litellm/.env", encoding="utf-8"):
        if line.startswith("LITELLM_MASTER_KEY="):
            return line.split("=", 1)[1].strip().strip('"')
    raise SystemExit("  [!!] no master key on this host")


def get(path):
    request = urllib.request.Request(PROXY + path,
                                     headers={"Authorization": "Bearer " + master()})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)


def call(path, body):
    request = urllib.request.Request(PROXY + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json",
                                              "Authorization": "Bearer " + master()})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)


existing = get("/key/list?key_alias=workstation")
for row in (existing.get("keys") or []) if isinstance(existing, dict) else []:
    if isinstance(row, dict) and row.get("key_alias") == "workstation":
        print("  a key aliased `workstation` already exists (%s) - showing what it may do"
              % str(row.get("token"))[:12])
        print("  models: %s" % (row.get("models") or "all"))
        print("  rpm: %s | budget: %s | spent: %s"
              % (row.get("rpm_limit"), row.get("max_budget"), row.get("spend")))
        raise SystemExit(0)

made = call("/key/generate", {
    "key_alias": "workstation",
    "models": MODELS,
    "rpm_limit": 60,
    "max_budget": 2.0,
    "budget_duration": "30d",
    "metadata": {"why": "coding agents on a workstation: free lanes only, no paid routes"},
})
print("  key: %s" % made.get("key"))
print("  models: %d free lanes and aliases | rpm 60 | budget 2 USD / 30d" % len(MODELS))
