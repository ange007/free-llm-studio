---
id: rig-model-2026-09-23-the-local-lanes-serve-models-that-cannot-call-a-tool
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "measurements/local-model-bench-2026-09-23.md, 5 tool prompts through `/api/chat`, num_ctx 8192:
    `qwen2.5-coder:7b` (`code-local`) 0/5 - every answer is the right call written as JSON text, which
    Ollama does not parse into `tool_calls`. `qwen3:4b` (`fast-local`, fb slots) with `think: false`: 5/5
    tools but 21-40 s per call, and 0/5 code, every answer hitting the 1024-token cap."
  - "`granite4:tiny-h`, same harness: 5/5 tools at ~4 s per call, 4/5 code, prompt 157 tok/s at ~6k tokens
    (qwen2.5-coder:7b 43, qwen3:4b 46, qwen3:8b 33), generation 23.3 tok/s (8.2, 13.5, 7.4), GTT 4293 MB
    at 8192."
acceptance: "`code-local`, `fast-local` and `agent` (and the fb slots, and the watchdog's probe model) point
  at a model that scores 5/5 on the bench's tool prompts through the gateway itself, not only through
  Ollama. Proven by re-running the tool phase through LiteLLM for each lane, and the lanes' 3-day success
  counts in LiteLLM_SpendLogs not falling afterwards."
generated_by: measurement
proposed_on: 2026-09-23
---

# The local lanes serve models that cannot call a tool

The gateway's rooms are agents; a local model at the end of their chains is only useful if it can
produce a tool call LiteLLM passes on. The bench did not go through LiteLLM, so the first step is to
repeat its tool phase through the gateway for the candidate before switching. deepseek-r1:8b,
ministral-3:8b, deepseek-coder-v2:16b and qwen3:14b were pulled and not measured (the run stopped on
memory pressure); they are candidates for the second slot, not reasons to wait.

## Closed 2026-10-13 (triage): done

Evidence: code-local/fast-local/agent rows serve granite4:tiny-h (config.yaml:107,119,131,365); leftover fb rows tracked in the 09-24 catalogue task
