---
id: rig-model-2026-09-24-a-chain-has-no-wall-clock
project: free-llm
source: measurement
severity: minor
depends_on: []
evidence:
  - "stream_deadline.py (rig-model-2026-09-23-a-120-second-link-held-a-room-for-eight-minutes) bounds one
    chain link at its row's `timeout`. One streamed hard-reasoning request to `code-fb3`, 2026-09-23
    23:36:40-23:53:00 EEST, took 980 s and ended with no answer: glm-5.3 cut at 120 s (23:38:40),
    laguna-s-2.1 cut at 120 s (23:40:41), then nothing in the log until gpt-oss-20b was cut at 23:51:58
    with 'no answer after 120 s' - so its stream opened ~23:49:58, nine minutes after the previous link was
    cut - and ling-3.0-flash-sante streamed reasoning to the end."
  - "What happened in those nine minutes was not established. A pre-first-byte wait is bounded only by
    httpx per read (120 s) and `router_settings.num_retries: 2` / `TimeoutErrorRetries: 1` multiply it; the
    spend log keeps one row per final attempt, so the retries are not visible there."
  - "A lane head is deliberately not bounded (LINKS_ONLY in stream_deadline.py): measured 2026-09-23 20:46:55
    UTC, cutting room fcb9d475's `code` head and its twin at 120 s each cost 240 s before `code-fb2`
    answered at 261 s."
acceptance: "For one streamed request through a lane, the time from the request to the first answer chunk
  has a stated ceiling that the gateway enforces (a chain budget, or a per-link budget that shrinks as the
  chain is walked), proven by the same hard-reasoning request ending at or under that ceiling; and the
  nine-minute gap above is explained from the proxy's own log (retries, queueing, or a pre-first-byte
  wait)."
generated_by: measurement
proposed_on: 2026-09-24
---

# A chain has no wall clock

Each link now gives up when it has thought past its row's timeout, but a chain of six links can still
spend six timeouts, plus whatever a link waits before its first byte. The room sees one call that takes a
quarter of an hour. The link bound was the part that moved a room off a slow model; this is the part that
tells the room how long a step can take at worst.

## Closed 2026-10-13 (triage): done

Evidence: chain_deadline.py `CHAIN_DEADLINE_SECONDS`, wired in config.yaml + lane_wait.py (30da1f02 (archive: «fix: the hang timeout is per (lane, deployment), never applies to…»))
