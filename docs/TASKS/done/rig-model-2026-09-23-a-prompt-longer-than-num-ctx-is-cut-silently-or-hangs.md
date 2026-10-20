---
id: rig-model-2026-09-23-a-prompt-longer-than-num-ctx-is-cut-silently-or-hangs
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "measurements/local-model-bench-2026-09-23.md, the context test: a ~10k-token prompt with a fact at its
    start, no num_ctx. Ollama 0.21.2 used 4096 (`default_num_ctx=4096`), logged `truncating input prompt
    limit=4096 prompt=10274 keep=4 new=4096`, and answered HTTP 200. All 11 models tested lost the fact;
    several invented one (`Neptune`, `Oslo`, `You have been hacked.`)."
  - "On gemma3:4b, qwen3:4b-instruct-2507 and qwen3:4b (one of two tries) the truncated request did not
    return within 420 s, with the runner idle and the model resident. qwen3:1.7b's runner crashed on it
    once (`model runner has unexpectedly stopped`). ministral-3:3b was left in `Stopping...` for 8 minutes."
  - "Real room requests (LiteLLM_SpendLogs, 3 days, 3700 calls): prompt p50 38,887, p90 66,360; 33.1% are
    8192 tokens or less. The local lanes send 8192 (reported changed to one shared num_ctx during the
    bench); at 2026-09-22 the three `ollama/qwen3:4b` fb slots sent none and declared
    `max_input_tokens: 262144`."
  - "Second pass (measurements/local-model-bench-2026-09-24.md), same test: the runner **crashed** on
    deepseek-r1:8b (12:59:46 UTC) and ministral-3:8b (13:09:00 UTC) after 121-128 s. The journal logged
    `signal arrived during cgo execution` and then `post predict ... EOF`, and the client got `model runner
    has unexpectedly stopped`. The watchdog was paused, so this is not a restart. It is the same signature
    as the unexplained 00:32 UTC crash in the first run. A truncated prompt is now one reproducible way to
    produce it (2 of 4 models)."
acceptance: "A request to a local lane whose prompt exceeds the lane's num_ctx is refused before it reaches
  Ollama (an error LiteLLM falls back from, the way the floor's 503 is), not cut. Proven by sending a
  10k-token prompt to each local lane and seeing the fallback, and a 2k-token prompt still served locally."
generated_by: measurement
proposed_on: 2026-09-23
---

# A prompt longer than num_ctx is cut silently, and sometimes hangs the runner

A cut prompt is worse than a refusal: the answer comes back 200 and looks like one. The floor already
reads every request that would load a model; it could count the prompt (or the gateway's
`max_input_tokens` could be set to the lane's num_ctx so LiteLLM never routes a longer one there). Either
way the local lanes then stop receiving room-sized requests they can only mangle.

## Closed 2026-10-11

Fixed by a7bc333f (archive: «fix: the local model gets one window, and a room-sized prompt skips…»): every local row is ollama_chat/ with num_ctx 8192 and max_input_tokens 6144, and devtools-stacks/litellm/local_window.py registers the window in litellm.model_cost so a room-sized prompt is filtered out of the local group in 0.0 s and falls back, instead of being cut or hanging.
