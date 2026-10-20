---
id: rig-model-2026-09-24-the-catalogue-does-not-know-about-the-model-that-replaced-qwen3
project: free-llm
source: measurement
severity: minor
depends_on:
  - rig-model-2026-09-23-two-hundred-rated-models-are-lost-to-name-matching
evidence:
  - "2026-09-24: code-local, fast-local and agent were moved from qwen2.5-coder:7b/qwen3:4b/qwen3:8b to
    granite4:tiny-h (measurements/local-model-bench-2026-09-23.md: 5/5 tool calls, 4/5 code, 157 tok/s
    reading ~6k tokens against qwen3:8b's 33, a 119 MiB KV cache at this rig's fixed 8192 tokens against
    qwen3:8b's 1.1 GiB). Done by direct edit of the three hand-written config.yaml rows - see the commit."
  - "The generated fallback rows (bulk-fb5, fast-fb4, plan-paid-fb1 as of this measurement, names change
    on every replan) still carry ollama_chat/qwen3:4b. model-plan generates them from whatever the
    ollama basket in model-catalog.json names, and granite4:tiny-h was never discovered into that
    catalogue - it was pulled by hand for the benchmark, not through model-catalog's Ollama discovery
    (model-catalog:204, GET /api/tags)."
  - "qwen3:4b is kept on LXC 110 for exactly this reason - deleting it would break the fb rows still
    naming it. qwen3:8b and qwen2.5-coder:7b, which no row references any more, were deleted (freed
    8.9 GB; CT 110 disk usage 89% -> 53%)."
acceptance: "model-catalog's Ollama discovery lists granite4:tiny-h, and the next model-plan replan's
  generated local fallback rows carry it instead of qwen3:4b - proven by a live model-plan --apply
  --write and reading the new fb row names' model field."
generated_by: measurement
proposed_on: 2026-09-24
priority: P2
estimate_h: 2
triage: "`grep granite4 model-catalog.json` = 0; config.yaml:512 generated fb row on qwen3:4b; model-catalog:204 (2026-10-13)"
---

# The catalogue does not know about the model that replaced qwen3

The three lanes that matter for an agent room's tool calls are fixed now. The fallback slots
model-plan generates on its own are not, because they are chosen from a catalogue that has never heard
of `granite4:tiny-h`. Feeding it through the normal discovery path - the same `GET /api/tags` /
`GET /api/show` model-catalog already runs against Ollama - is the small, obvious fix; it was left out of
today's change because it touches the catalogue pipeline rather than the three rows the owner asked for.

## Merged from rig-model-2026-09-23-the-local-fallback-is-a-thinking-model-told-not-to-think.md (2026-10-13)

Source closed to `docs/TASKS/rejected/rig-model-2026-09-23-the-local-fallback-is-a-thinking-model-told-not-to-think.md` (full text preserved there).

The same leftover as this task: config.yaml:512 (also 597, 618) still holds the generated fallback rows `ollama_chat/qwen3:4b` with `think:false`, while the lanes already serve granite. Replacing the qwen3 rows with granite closes both this task and the source.

### Acceptance carried from the source

> Either the local fallback is an instruct model (e.g. `qwen3:4b-instruct-2507`, pulled when the benchmark on 110 allows) or strip_thinking handles this variant's untagged reasoning. Proven by the same 12-call probe answering `ready` (or a short answer) within 40 tokens.

### Source text

> # The local fallback is a thinking model told not to think
>
> `think: false` is on every row, and the model behind `qwen3:4b` is the thinking-only 2507 build, so the
> switch does nothing and the reasoning comes back as the answer. With a small max_tokens a caller gets
> reasoning only.
