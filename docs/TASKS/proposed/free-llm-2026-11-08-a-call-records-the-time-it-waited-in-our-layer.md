---
id: free-llm-2026-11-08-a-call-records-the-time-it-waited-in-our-layer
severity: critical
priority: P0
project: free-llm-studio
status: proposed
source: measurement
estimate_h: 3
files: core/litellm/quota_gate.py, core/litellm/lane_wait.py, tests/test_wait_is_recorded_2026_11_08.py
check: rig/slot-test <slot> tests/test_wait_is_recorded_2026_11_08.py
evidence:
  - "2026-11-08 live test on LXC 104: beam-free through the gateway with the master key, 3 calls each: first token 0.6-0.8 s, total 1.5-3.9 s with a 30k-token prompt; the same model in rooms over 72 h: first token p50 10.2-11.1 s regardless of prompt size (spend log, completionStartTime - startTime)."
  - "quota_gate.meter_gate waits up to key_wait seconds (an agent class 10 s, KEY_WAIT 5 s) for a held counter slot before the router picks a deployment; the wait is not logged anywhere and not stored with the call, so nobody can tell our queueing from the provider's speed."
  - "The spend log stores failed attempts with duration 0 and no model (1,483 rows in 72 h), and stream_deadline cut 281 room calls in 48 h at a median 121 s each: that time is invisible in every latency reader."
acceptance: "tests/test_wait_is_recorded_2026_11_08.py: a call that waited in meter_gate, lane_wait or a quota hold carries `wait_s` (and which gate) in its spend-log metadata and in one log line; a failed attempt is recorded with its real duration and its model; the latency reader (latency_plan / spend_window) reports wait and upstream time separately per model; fails before the change and passes after it."
---

# A call records the time it waited in our layer

Rooms see a ~10 s first token on models that answer in under 1 s when asked directly; the wait in our pacing gates is not recorded, so it cannot be
told from the provider's speed. Record it, and record failed attempts with their real duration.
