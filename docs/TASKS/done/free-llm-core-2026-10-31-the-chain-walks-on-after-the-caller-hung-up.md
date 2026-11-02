---
id: free-llm-core-2026-10-31-the-chain-walks-on-after-the-caller-hung-up
project: free-llm-core
source: measurement
severity: minor
priority: P2
estimate_h: 3
depends_on: []
evidence:
  - "Gateway spend log, caller `rig-autodispatch-split`, 2026-10-29..30: after a `lead` link hung for its row's 300 s (rig_failed_links: step-5-preview 300.2 s, glm-5.3-flash 300.0-458.7 s, gemini-3.8-flash 301.3 s) the next link answered after the splitter had hung up at its 300 s deadline - rows starting 15:35:57, 18:52:17, 19:37:41, 19:43:10, 01:02:21, 01:49:41, 01:54:47, 04:10:35, 04:45:08, many of them 12000-token answers nobody read."
  - "chain_deadline.budget_for gives `lead` 900 s (LEAD_SECONDS) whatever the caller's own patience; the request's `timeout` caps one link (router `_get_non_stream_timeout`), not the walk."
acceptance: "A request that states how long its caller waits (a header the rig's clients send, e.g. `x-rig-deadline: <epoch>`, read like `spend_logs_metadata`) gets a chain clock no longer than that (`chain_deadline.budget_for` = the smaller of the lane's budget and the caller's); no link is opened after it; a core test shows a lead request with a 300 s caller deadline stopping at 300 s and one without the header keeping 900 s."
generated_by: agent
proposed_on: 2026-10-31
status: done
outcome: "core/litellm/chain_deadline.py reads the caller's x-rig-deadline header (DEADLINE_HEADER, caller_deadline) and bounds the chain clock by it; landed in b7805142 (core: pin e0644a1b). Triage 2026-11-02."
---

# The chain walks on after the caller hung up

A caller that gives up (the dispatcher's split has 300 s inside a tick) leaves the gateway walking the lane for up to 900 s: the answer is
produced, paid in quota and thrown away. The studio now asks for a per-link timeout of half its wait, so a hung link leaves time for the
next one; the walk itself should also end when the caller has said it stops listening.

## Out of scope

The per-link timeouts of the rows (the planner's), the studio's deadlines.
