# -*- coding: utf-8 -*-
"""Stop the agent choosing its own model, and stop offering it a tool it cannot call.

Two rooms were dispatched two minutes apart with the same profile (revision 29, `llm_profile_ref: plan`).
One ran on `plan`. The other ran on **`bulk`** - a lane measured at 0 tool calls out of 3, i.e. a lane that
cannot do agent work at all. The difference is `enable_switch_llm_tool: true`: the agent may move itself,
and it moved itself somewhere useless. That is one more explanation for rooms that "finish" having done
nothing.

The second change is about `think`. Nineteen of nineteen recorded errors in one room today were
`Error validating tool 'think': thought Field required`, and four more in another - the model keeps calling
it with an empty object. The tool adds nothing here (a model that cannot fill one required field is not
reasoning better for having a scratchpad), so it is filtered out of the tool set: `filter_tools_regex` keeps
everything **except** `think`.

Both are settings-level, and `canvas-agent-profiles` copies settings into the four profiles, so one run
propagates them.
"""
import json
import urllib.request

BASE = "http://localhost:8000/api"
# Everything except `think`. The list is what the profiles actually enable, plus the browser and task sets
# that expand into many names - so the regex excludes rather than enumerates.
KEEP = r"^(?!think$).*"


def req(path, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        raw = response.read().decode()
    return json.loads(raw) if raw.strip() else {}


before = (req("/settings").get("agent_settings") or {})
print("before: switch_llm=%s filter=%s" % (before.get("enable_switch_llm_tool"),
                                           before.get("filter_tools_regex")))

req("/settings", "PATCH", {"agent_settings_diff": {"enable_switch_llm_tool": False,
                                                   "filter_tools_regex": KEEP}})

after = (req("/settings").get("agent_settings") or {})
print("after:  switch_llm=%s filter=%s" % (after.get("enable_switch_llm_tool"),
                                           after.get("filter_tools_regex")))
