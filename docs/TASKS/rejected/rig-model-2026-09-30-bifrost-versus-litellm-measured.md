---
id: rig-model-2026-09-30-bifrost-versus-litellm-measured
project: free-llm
source: owner
severity: minor
evidence:
  - "LiteLLM on LXC 104 leaked ~450MB/h and was oom-killed (2026-09-29); it runs under MemoryMax 4608M with a
    memory watch. Bifrost (Go, open source) claims failover, OpenAI-compatible routing and a smaller footprint."
  - "The rig depends on LiteLLM beyond routing: model-plan writes config.yaml; callbacks rpm_gate.py,
    strip_thinking.py, stream_deadline.py, chain_deadline.py; spend logs read by room-failures and usage;
    a key alias per room."
acceptance: "Analysis on a copy, never on 104: (1) map every LiteLLM feature the rig uses to Bifrost (or
  'none'), including per-key aliases, the spend log, fallbacks, cooldowns, callbacks and the os.environ/ form;
  (2) run both against the same replayed traffic shape (70k-token agent calls with tools, 6k fast calls) and
  measure RSS over 6 hours, p50/p95 overhead and tool-call pass-through; (3) estimate the cost of porting
  model-plan and the callbacks; (4) go/no-go with numbers. No switch without the owner."
generated_by: owner
proposed_on: 2026-09-30
---

# Bifrost versus LiteLLM, measured

Only worth it if the numbers say the memory problem goes away and the port of model-plan is small.

## Closed 2026-10-13 (triage): obsolete

Reason: LiteLLM stays; modelplan, gateway_store.py, chain_deadline built on it; no Bifrost code; the task's own port-is-small condition fails
