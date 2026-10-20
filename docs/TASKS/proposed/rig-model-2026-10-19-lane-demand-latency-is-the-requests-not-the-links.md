---
severity: low
priority: P2
estimate_h: 2
source: agent (time-box work, owner decision 2026-10-19)
triage: "New (2026-10-19): found while measuring the time-box of a route's tail; the planner reads link seconds, several measuring tools read the request's"
---

# Tail figures are read from the request's duration, which includes every earlier link

`model-reliability` and `latency_plan` read the answering link's own seconds (`endTime` less `spend_logs_metadata.rig_link_start`, `latency_plan.LINK_SECONDS`).
`lane_demand.py` (`request_duration_ms`), `llm-stats`, `model-usage`, `model-usage-json`, `model-repair` and `model-guard` read `endTime - startTime` or
`request_duration_ms`: the request's, which for a fallback's answer includes every link before it.

Measured on 104, 7 days to 2026-10-19, the route rated 77.6 for `code` (5,034 answers): over 60 s in 12.4% of the calls by the request, 9.3% by the link;
under 200 output tokens, p95 127 s by the request, 40 s by the link (over 60 s: 7.7% against 2.6%). The capacity analysis of
`rig-model-2026-09-30-more-capacity-from-the-providers-we-already-have` took "short outputs as slow as long ones - a stall" from the request's figure; by the link
the tail is long generations (calls of 1,500 tokens or more are over 60 s in 61% of the cases) with a stall part of about 2.5% of calls.

What it wants: one SQL fragment for "seconds this link took" shared by every reader (the fragment `latency_plan.LINK_SECONDS` already is), used by the tools above,
and the figure labelled in their output as link seconds. A figure that must stay the request's (what a room waited) says so.

Acceptance: a fixture spend log with one fallback answer (request 130 s, answering link 6 s) reads 6 s in `lane_demand`'s latency columns and in the usage tools;
no tool that names a route's tail reads `endTime - startTime` without the stamp.
