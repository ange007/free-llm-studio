---
id: rig-overseer-2026-09-10-add-work-purpose-lane-to-model-guard-so-63-failure-rate-trig
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "Original (2026-09-10): 'Block A: work 455 rows, ok 167, failed 288, 429 189' and 'work traffic routes
    to VertexAI and has no lane, so the guard never reacts to its degradation.'"
  - "Re-checked live, 2026-09-15. `rig/.requests-by-purpose.py` (installed as part of `model-health`,
    docstring at the top of the file) defines 'purpose' precisely: liveness = the proxy's own health-check
    key, bench = `LITELLM_MASTER_KEY` (every `model-*` tool and `llm-verify`), work = 'everything else:
    the rooms, the bridge, the panel and the MCP, which hold named keys'. This is a classification of
    *who is calling*, orthogonal to `model-guard`'s lanes (`code`/`review`/`reasoning`/`plan`), which
    classify *what kind of task*. 'Work' traffic already flows through all four of those lanes - it has no
    separate identity to give a lane to."
  - "`rig/.rig-overseer-18.py` (the script that generates the daily digest this draft was written from)
    carries its own explicit rule for its LLM pass, unchanged since it was written: 'A high failure or 429
    rate on the `work` purpose is this rig's normal weather - it runs on free tiers with real allowances.
    Flag it only if something in the digest says the guard did NOT react to it.' The 2026-09-10 draft
    violates that rule directly - nothing in its own evidence says the guard failed to react, only that
    'work' (a caller-identity bucket) has no lane (a task-type axis) of its own, which was never a coherent
    ask."
  - "Live check, 2026-09-15 ~19:40 UTC: `grep -in vertex /etc/litellm/config.yaml` (1183 lines) - zero
    matches. `grep -in vertex devtools-stacks/litellm/config.yaml` in this repo - zero matches, and
    `git log -S vertex -- devtools-stacks/litellm/config.yaml` has no hits in this repo's history either.
    `/etc/litellm/providers-state.json`'s `vertex` entry: `key_present: false, needs_key: true, calls: 0,
    failed: 0, in_catalogue: 0, state: \"not_added\"`. There is no VertexAI deployment in the router for
    'work' traffic, or anything else, to route to."
acceptance: "Superseded - see corrected finding below. The original acceptance ('a work lane appears in
  model-guard output with its own deployment and health status') asked for something that conflates two
  unrelated classification axes and cannot be built as specified."
generated_by: rig-overseer
proposed_on: 2026-09-10
closed_on: 2026-09-15
---

# Add work-purpose lane to model-guard so 63% failure rate triggers fallback

**Wrong door, corrected 2026-09-15.** This draft asked `model-guard` to add a "work" lane. `model-guard`'s
four lanes (`code`, `review`, `reasoning`, `plan`) are a routing/task-type axis: each is a `model_name` in
`config.yaml` with its own fallback chain, and the guard probes or reads live traffic for each one. "Work"
is a different axis entirely - `model-health`'s purpose classifier (`rig/.requests-by-purpose.py`, closed
under `rig-model-12`) buckets every request by *who holds the API key that called it*: the proxy's own
liveness check, this rig's own tooling (`bench`, on the master key), or everything else - the rooms, the
bridge, the panel, the MCP - which is `work`. `work` traffic is not routed anywhere special; it is simply
every real request, already spread across `code`/`review`/`reasoning`/`plan` (and the non-agent lanes
`fast`/`bulk`/`plan-paid` `model-guard` does not probe) like any other caller. There is no deployment to
attach a "work lane" to, because `work` was never a routing target.

The overseer's own daily-digest generator already knows this and says so in the one prompt line that
matters: a high failure/429 rate on `work` is this rig's normal weather (free tiers, real allowances), and
is only worth flagging if the digest shows the guard failed to react - which this draft's own evidence
never claimed. The 2026-09-10 LLM pass that wrote this file broke its own instruction.

Separately, the VertexAI premise doesn't hold up today regardless: `config.yaml` (1183 lines, live on the
gateway) has zero mentions of `vertex` anywhere, and `providers-state.json` shows `vertex` as
`state: "not_added"`, `key_present: false`, `calls: 0`, `failed: 0` - it isn't in the router at all, so
nothing (work-purpose or otherwise) is routing to it today. Whatever generated the 157 `VertexAIError 429`
faults on 2026-09-10 is gone from the fleet; see the companion file
`rig-overseer-2026-09-10-verify-fallback-logic-covers-work-traffic-path-to-vertexai-a.md` for the same
check from the fallback-logic side.

No code change made. Closed as a misdiagnosis: the finding conflated a caller-identity classification with
a routing lane, and its supporting evidence (VertexAI receiving traffic) is no longer true of the fleet.
