---
id: rig-model-2026-09-23-the-local-fallback-is-a-thinking-model-told-not-to-think
project: free-llm
source: measurement
severity: low
depends_on: []
evidence:
  - "Ollama's load log names the blob behind `qwen3:4b` on LXC 110 as `Qwen3 4B Thinking 2507`."
  - "Every gateway row for it carries `think: false`. Twelve calls through `fast-local`, `bulk-fb*` and
    `plan-paid-fb*` with `Reply with one word: ready` and max_tokens 40 (2026-09-22 21:43 - 2026-09-23
    00:17 UTC) all answered with reasoning in `content` - `Hmm, the user just asked me to reply with one
    word: \"ready\".` - and never with the word: the thinking-only variant ignores the switch and its
    reasoning lands in the answer."
acceptance: "Either the local fallback is an instruct model (e.g. `qwen3:4b-instruct-2507`, pulled when the
  benchmark on 110 allows) or strip_thinking handles this variant's untagged reasoning. Proven by the same
  12-call probe answering `ready` (or a short answer) within 40 tokens."
generated_by: measurement
proposed_on: 2026-09-23
---

# The local fallback is a thinking model told not to think

`think: false` is on every row, and the model behind `qwen3:4b` is the thinking-only 2507 build, so the
switch does nothing and the reasoning comes back as the answer. With a small max_tokens a caller gets
reasoning only.

## Closed 2026-10-13 (triage): merged into rig-model-2026-09-24-the-catalogue-does-not-know-about-the-model-that-replaced-qwen3

Every requirement and acceptance item was carried to the target under `## Merged from rig-model-2026-09-23-the-local-fallback-is-a-thinking-model-told-not-to-think.md (2026-10-13)`.
