---
id: rig-panel-2026-09-22-a-per-task-lane-cannot-be-expressed-while-one-follower-owns-all-four-profiles
project: free-llm
source: measurement
severity: minor
depends_on:
  - rig-canvas-2026-09-22-a-roomkey-profile-is-made-for-every-room-and-deleted-for-none
evidence:
  - "`canvas-lane-follow`'s `main()` loops over `PROFILES = (\"default\", \"backend\", \"frontend\",
    \"lite\")` and writes `llm_profile_ref = guard['recommended_lane']` into every one of them on every
    pass, then restarts nothing. Measured the same afternoon: all four agent profiles read `review` at
    15:31 UTC and all four read `code` at 15:58, after `model-guard` lifted a pause and recommended
    `code`. So an agent profile cannot carry a lane of its own for longer than one follower pass."
  - "The lanes are not meaningfully different anyway. From `devtools-stacks/litellm/config.yaml`,
    `code`, `plan` and `reasoning` are the *same two deployments* -
    `nvidia_nim/nvidia/nemotron-3-super-120b-a12b` and its `:free` OpenRouter twin - and differ only in
    their fallback chains. `review` shares its head (`openrouter/nex-agi/nex-n2.5-mini:free`) with
    `fast`. Choosing between them per task would be choosing between two models, not seven."
  - "Lane availability flaps inside minutes, which is what the follower exists for. Measured 2026-09-22
    with a freshly minted room key against the gateway: at 15:47 `code` answered in 1.7 s, `fast` in
    1.5 s, `plan` in 3.1 s; at 15:52 all three answered `HTTP 400 Invalid model name passed in
    model=code` and had vanished from that key's `/v1/models` (51 aliases, none of the eight lane
    aliases in it but `review-paid`). `review-paid`, served by `ollama_chat/qwen3:8b`, answered in all
    three rounds at 20-32 s."
  - "`model-guard` measures four lanes only (`code`, `review`, `reasoning`, `plan` in `guard.json`);
    `bulk`, `fast`, `plan-paid` and `review-paid` have `floors` but no verdict, so a dispatcher choosing
    one of those would be choosing a lane nothing is watching."
  - "The second, separate hole: `dispatch_task` drops `agent_profile_id` entirely whenever the operator
    has set a standing instruction, because the canvas refuses `agent_profile_id` together with
    `agent_settings` (\"mutually exclusive with `agent` and `agent_settings`\") and `agent_settings`
    carries `mcp_config`, not `mcp_server_refs` - so the chosen profile's MCP servers have no field to
    travel in. The setting is empty on this host today (`starting_instruction: \"\"`), so nothing takes
    that path; the dispatcher now writes an `agent profile NOT applied` line when it would."
acceptance: "either a room's lane is decided by something about its task and survives a
  `canvas-lane-follow` pass - proven by two rooms dispatched in the same minute landing on different
  `litellm_proxy/*` models and still holding them ten minutes later - or the decision is recorded that
  it should not be, and `canvas-lane-follow`'s docstring says so where the next person will look."
generated_by: rig-scan
proposed_on: 2026-09-22
---

# A per-task lane cannot be expressed while one follower owns all four profiles

The dispatcher now picks an **agent profile** per task, so every project under `components/` and `libs/`
gets `frontend` (context7 + websearch, no serverkit - ServerKit manages no application for any of them)
while `kontrl`, `vicus` and everything unmatched keep `default` - proved live, two rooms on two profiles
in the same minute. What it deliberately does not pick is a **lane**, and this file is why, so that the
absence reads as a decision rather than as something forgotten.

## The mechanism

An agent profile carries exactly one `llm_profile_ref`, so on paper a per-task profile is a per-task
lane. In practice `canvas-lane-follow` runs on a timer, reads `model-guard`'s `guard.json`, and writes
the single `recommended_lane` into all four profiles. Any lane a dispatcher wrote into a profile would
be overwritten within one pass, and the room started in between would be the only one that ever saw it.

That is not a bug. It is the thing that stops rooms being fed to a dead lane: the same file writes
`lane-pause.json` when nothing answers, and the panel's dispatch button refuses while it exists. Between
15:31 and 16:00 UTC on 2026-09-22 this rig went from "every agent lane is out or unfit to carry a room"
to `usable_lanes: ["code"]`. A task-shaped lane preference has nothing to say about that.

## What would have to change

If lanes really should vary per task, the change is not in the dispatcher. It is one of:

* **a per-room switch after create.** `dispatch_task` already calls `POST /conversations/<id>/switch_llm`
  once, to install the room's own key, and that call carries the whole LLM object including `model`. A
  lane chosen there would survive, because `canvas-lane-follow` never touches a running room
  ("a conversation's model cannot be changed from outside" - its own docstring). This is the cheapest
  route and the one to take if the answer is yes. It must still be subordinate to the guard: a
  preference for a lane `usable_lanes` does not name has to fall back, not win.
* **more profiles than followers.** `canvas-lane-follow` could own a subset and leave the rest, which
  means deciding which lane a non-followed profile is pinned to and who repairs it when that lane dies.

Neither is worth doing before someone answers the question this file exists to ask: given that `code`,
`plan` and `reasoning` are the same deployment behind different fallback chains, **what would a per-task
lane actually buy?** The honest measurement today is: two distinguishable heads, one of which is
routinely dead. Answer that with evidence before building either route.

## Closed 2026-10-13 (triage): obsolete

Reason: lane is now chosen by the rejected-task ladder, by role not profile (common/ladder.py, 2026-10-12 decision)
