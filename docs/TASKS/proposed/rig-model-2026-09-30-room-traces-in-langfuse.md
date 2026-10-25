---
id: rig-model-2026-09-30-room-traces-in-langfuse
project: free-llm-studio
source: owner
severity: minor
evidence:
  - "Owner, 2026-09-30, asked whether external orchestrators/gateways are better than ours. Where they are: a
    ready trace UI per agent step. Today a room failure is explained by reading canvas events, goal records,
    bridge logs and spend logs by hand; room-failures classifies by rule but shows no step-by-step trace."
acceptance: "Analysis first, no install on the live gateway: (1) Langfuse self-hosted (or an equal open-source
  tracer) as a LiteLLM callback: resource cost (RAM, disk, Postgres/ClickHouse) and on which host, and whether
  the callback adds latency or memory to the gateway (LiteLLM already leaked ~450MB/h); (2) can a trace be keyed
  by room (key_alias room-<cid8>-...) and by deployment, so that one room's calls are one session; (3) prompt
  content: this gateway stores no messages in spend logs on purpose - state what Langfuse would store and how
  keys and secrets stay out; (4) a written go/no-go with numbers from a trial on a copy, not on 104."
generated_by: owner
proposed_on: 2026-09-30
priority: P2
estimate_h: 4
triage: "Evaluation only; no langfuse in devtools-stacks; low priority (unverified) (2026-10-13)"
---

# Room traces in Langfuse

Evaluate a trace UI for rooms: one room's calls as one session, each step visible, without a new load on a
gateway that already struggles with memory.
