---
id: rig-model-2026-09-23-a-120-second-link-held-a-room-for-eight-minutes
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "Pilot room `9d187aa5` (components/pie-js, lane `code`, 2026-09-23), LiteLLM_SpendLogs rows carrying
    its room header: `code-fb2 nvidia_nim/z-ai/glm-5.3` started 16:33:43 and ended 16:41:32 UTC (469 s),
    and again 16:43:09-16:48:25 (316 s). Both are `success`, 36,747 and 47,789 prompt tokens."
  - "The live row for `code-fb2` carries `timeout: 120`. The room sat with no event for the whole of each
    call - 9.5 minutes of the room's 20-minute wall time were these two calls."
  - "It is not new: usage.json's daily rows for 2026-09-23 already showed glm-5.3 at an average of 139.5 s
    on `code-fb3` and 140.8 s on `reasoning-fb4`, above the same 120 s timeout."
acceptance: "Either a `code`/`reasoning` link's call is bounded by its row's `timeout` (a measured call on
  glm-5.3 through a lane ends at or near 120 s with a timeout and the chain moves on), or the reason the
  timeout does not bind is found and written into the row's comment, with the planner's
  `max_step_seconds` evidence for glm-5.3 updated to what it really takes."
generated_by: measurement
proposed_on: 2026-09-23
status: done
closed: 2026-09-23
---

# A 120-second link held a room for eight minutes

The deployment says 120 seconds and the call took 469. Whether the timeout is per attempt and the time is
retries, or is not applied to this route at all, was not established - only that the room waited, and
that nothing in the chain moved on while it did.

## Done (2026-09-23)

Why the timeout did not bind: `timeout` reaches httpx as a per-read timeout and LiteLLM has no wall clock
on a call (no `wait_for` in router.py, main.py, llms/openai/openai.py). Straight against NIM, one streamed
glm-5.3 call: headers at 0.3 s, 915 reads, the longest gap between two reads 1.1 s - it streams
`reasoning_content` the whole time it thinks, so a read never waits 120 s. The 469 s and 316 s calls had
their first chunk at 2.5 s and 14.5 s. Not retries (`attempted_retries` 0 on both rows), not the route.

Bounded by `/etc/litellm/stream_deadline.py` (`stream_deadline.handler`, listed by `model-plan`): on a chain
link (`<lane>-fbN`), a stream open longer than its row's `timeout` with no content or tool call yet ends
with `MidStreamFallbackError(is_pre_first_chunk=True)`, which the router answers by walking the link's
fallbacks. Measured 2026-09-24 00:08 EEST, a streamed hard-reasoning request to `code-fb3` (glm-5.3):
"no answer after 122 s against this deployment's timeout of 120 s", next chunk from `code-fb4`; the first
run (23:36-23:53 EEST) cut glm-5.3 at 120 s and laguna-s-2.1 at 120 s the same way.

Not bounded, on purpose: a lane head. The first version cut every row, and at 20:46:55 UTC it cut room
fcb9d475's `code` head (nemotron-3-super, 44,996 tokens) at 120 s and its standby twin at 120 s; `code-fb2`
answered at 261 s where the head had answered the previous steps in 85 s and 117 s. Links only since the
restart at 21:06 UTC. Also not bounded: a non-streamed call (httpx per read), and a whole chain - five
links can each take their timeout (the first run above: 980 s across five links, no answer), filed as
rig-model-2026-09-24-a-chain-has-no-wall-clock.

Installed 2026-09-23 ~20:34 UTC on LXC 104 by `rig/.provider-limits-policy.py`, `rig/.provider-limits-model-plan.py` and `rig/.provider-limits-stream-deadline.py`, then the normal path: `model-plan --verify` (proposal, exit 0), `model-plan --apply --write` ("Proxy restart: ok"). model-plan md5 9039299e -> 446af247 (repo == host), stream_deadline.py efb44f27 (repo == host). Prisma query-engine RSS after each restart 27-33 MB.
