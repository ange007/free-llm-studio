# -*- coding: utf-8 -*-
"""Point the canvas agents at the lane that actually answers, measured at the size they work in.

With the subscription off at its purse ceiling, `code`, `review` and `reasoning` all resolve to
nemotron-3-nano-omni - the model our own policy blames for three test files written against invented
namespaces (agentic 55.4, below the tiers' own floor of 70). Before moving anything, all lanes were measured
the way an agent uses them: a 25k-token request with tools offered, three attempts each.

    lane           answered  tool call  latencies
    reasoning      3/3       3/3        62.8s 22.3s 58.4s
    code           3/3       3/3        37.5s 71.4s 38.1s
    plan           3/3       3/3         4.5s  2.4s  2.4s     <- minimax-m3:free
    smart-reserve  3/3       2/3        83.9s 95.5s 53.2s     (one answer was prose)
    agent          1/3       0/3        two timeouts at 180s
    bulk           3/3       0/3        no tool calls at all

`plan` is fifteen to twenty-five times faster per step and calls tools every time, and minimax-m3 rates 63.5
agentic against nano's 55.4. A room that spends 60 s per step does not finish: the last pie-js run burned 679
steps and hit its iteration limit.

So the agent profiles switch from the `reasoning` LLM profile to `plan`. This is temporary by construction -
when the opencode purse resets (2026-09-11) the agent tiers get their proper heads back, and the switch is
one field to change back. `rig-model-02` carries that condition.
"""
import json
import subprocess
import urllib.request

BASE = "http://localhost:8000/api"
WANT = "plan"


def req(url, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        raw = response.read().decode()
    return json.loads(raw) if raw.strip() else {}


profile = req(BASE + "/agent-profiles/default").get("profile") or {}
was = profile.get("llm_profile_ref")
print("default profile: llm_profile_ref = %s" % was)

if was == WANT:
    print("  already on %s" % WANT)
else:
    body = dict(profile)
    for drop in ("id", "revision"):
        body.pop(drop, None)
    body["llm_profile_ref"] = WANT
    req(BASE + "/agent-profiles/default", "POST", body)
    print("  default -> %s" % WANT)

# The rest of the profiles are generated from `default` as a template, so one run propagates the change.
out = subprocess.run(["/usr/local/bin/canvas-agent-profiles"], capture_output=True, text=True, timeout=300)
print((out.stdout or "").strip()[-600:])

for row in (req(BASE + "/agent-profiles").get("profiles") or []):
    print("  %-10s -> %s" % (row.get("name"), row.get("llm_profile_ref")))
